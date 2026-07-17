from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from app.analysis_tasks.schemas import (
    ANALYSIS_ID_PATTERN,
    TASK_STAGE_ORDER,
    AnalysisResultManifest,
    AnalysisTaskError,
    AnalysisTaskRecord,
    ResultStatus,
    TaskErrorCode,
    TaskStage,
    TaskStatus,
)
from app.services.frame_extractor import PROCESSED_DIR


class TaskNotFoundError(FileNotFoundError):
    pass


class TaskPathError(ValueError):
    pass


class InvalidTaskTransitionError(ValueError):
    pass


class ResultResourceMissingError(FileNotFoundError):
    pass


TERMINAL_STATUSES = {TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED}
ALLOWED_TRANSITIONS = {
    TaskStatus.PENDING: {TaskStatus.PENDING, TaskStatus.RUNNING, TaskStatus.FAILED, TaskStatus.CANCELLED},
    TaskStatus.RUNNING: {TaskStatus.RUNNING, TaskStatus.AWAITING_INPUT, TaskStatus.SUCCEEDED, TaskStatus.FAILED, TaskStatus.CANCELLED},
    TaskStatus.AWAITING_INPUT: {TaskStatus.RUNNING, TaskStatus.FAILED, TaskStatus.CANCELLED},
    TaskStatus.SUCCEEDED: {TaskStatus.SUCCEEDED},
    TaskStatus.FAILED: {TaskStatus.FAILED},
    TaskStatus.CANCELLED: {TaskStatus.CANCELLED},
}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AnalysisTaskRepository:
    def __init__(self, processed_root: Path = PROCESSED_DIR) -> None:
        self.processed_root = processed_root.resolve()
        self.tasks_root = (self.processed_root / "tasks").resolve()
        if self.processed_root not in self.tasks_root.parents:
            raise TaskPathError("task root must stay inside processed root")
        self.tasks_root.mkdir(parents=True, exist_ok=True)
        self._continuation_lock = threading.Lock()

    def _task_directory(self, analysis_id: str) -> Path:
        if not ANALYSIS_ID_PATTERN.fullmatch(analysis_id):
            raise TaskPathError("analysis_id is invalid")
        directory = (self.tasks_root / analysis_id).resolve()
        if self.tasks_root not in directory.parents:
            raise TaskPathError("task path escapes processed/tasks")
        return directory

    def task_path(self, analysis_id: str) -> Path:
        return self._task_directory(analysis_id) / "task.json"

    def result_path(self, analysis_id: str) -> Path:
        return self._task_directory(analysis_id) / "result.json"

    @staticmethod
    def _atomic_write(path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            temporary.write_text(
                json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2),
                encoding="utf-8",
            )
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)

    def create(self, record: AnalysisTaskRecord) -> AnalysisTaskRecord:
        path = self.task_path(record.analysis_id)
        if path.exists():
            raise FileExistsError("analysis task already exists")
        self._atomic_write(path, record.model_dump(mode="json"))
        return record

    def get(self, analysis_id: str) -> AnalysisTaskRecord:
        path = self.task_path(analysis_id)
        if not path.is_file():
            raise TaskNotFoundError("analysis task was not found")
        return AnalysisTaskRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def transition(
        self,
        analysis_id: str,
        *,
        status: TaskStatus,
        stage: TaskStage,
        progress: int,
        result_status: ResultStatus | None = None,
        result_manifest: str | None = None,
        warnings: list[str] | None = None,
        error: AnalysisTaskError | None = None,
        roi=None,
        now: datetime | None = None,
    ) -> AnalysisTaskRecord:
        current = self.get(analysis_id)
        if status not in ALLOWED_TRANSITIONS[current.status]:
            raise InvalidTaskTransitionError(f"illegal status transition: {current.status.value} -> {status.value}")
        if progress < current.progress:
            raise InvalidTaskTransitionError("task progress cannot decrease")
        if status not in (TaskStatus.FAILED, TaskStatus.CANCELLED) and TASK_STAGE_ORDER[stage] < TASK_STAGE_ORDER[current.stage]:
            raise InvalidTaskTransitionError("task stage cannot move backwards")
        if current.status in TERMINAL_STATUSES and (
            status != current.status or stage != current.stage or progress != current.progress
        ):
            raise InvalidTaskTransitionError("terminal task state cannot change")

        timestamp = now or utc_now()
        payload = current.model_dump(mode="python")
        payload.update(
            status=status,
            stage=stage,
            progress=progress,
            result_status=result_status if result_status is not None else current.result_status,
            result_manifest=result_manifest if result_manifest is not None else current.result_manifest,
            warnings=warnings if warnings is not None else current.warnings,
            error=error,
            roi=roi if roi is not None else current.roi,
            updated_at=timestamp,
        )
        if status == TaskStatus.RUNNING and current.started_at is None:
            payload["started_at"] = timestamp
        if status in TERMINAL_STATUSES:
            payload["finished_at"] = timestamp

        updated = AnalysisTaskRecord.model_validate(payload)
        self._atomic_write(self.task_path(analysis_id), updated.model_dump(mode="json"))
        return updated

    def begin_roi_tracking(self, analysis_id: str, roi) -> AnalysisTaskRecord:
        """Atomically claim the single allowed ROI continuation for a task."""
        with self._continuation_lock:
            current = self.get(analysis_id)
            if current.status != TaskStatus.AWAITING_INPUT or current.stage != TaskStage.AWAITING_ROI:
                raise InvalidTaskTransitionError("task is not awaiting an ROI or tracking already started")
            return self.transition(
                analysis_id,
                status=TaskStatus.RUNNING,
                stage=TaskStage.VALIDATING_ROI,
                progress=55,
                roi=roi,
            )

    def save_result(self, manifest: AnalysisResultManifest) -> str:
        task = self.get(manifest.analysis_id)
        if task.status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            raise InvalidTaskTransitionError("failed or cancelled task cannot persist a ready result")
        for artifact in manifest.artifacts:
            relative = artifact.url.removeprefix("/processed/")
            resource = (self.processed_root / relative).resolve()
            if self.processed_root not in resource.parents or not resource.is_file():
                raise ResultResourceMissingError(f"result artifact is missing: {artifact.name}")
        self._atomic_write(self.result_path(manifest.analysis_id), manifest.model_dump(mode="json"))
        return f"/processed/tasks/{manifest.analysis_id}/result.json"

    def get_result(self, analysis_id: str) -> AnalysisResultManifest:
        self.get(analysis_id)
        path = self.result_path(analysis_id)
        if not path.is_file():
            raise ResultResourceMissingError("analysis result is not ready")
        return AnalysisResultManifest.model_validate_json(path.read_text(encoding="utf-8"))

    def recover_interrupted(self, now: datetime | None = None) -> list[str]:
        recovered: list[str] = []
        timestamp = now or utc_now()
        for task_path in self.tasks_root.glob("analysis_*/task.json"):
            try:
                record = AnalysisTaskRecord.model_validate_json(task_path.read_text(encoding="utf-8"))
                if record.status != TaskStatus.RUNNING:
                    continue
                error = AnalysisTaskError(
                    code=TaskErrorCode.TASK_INTERRUPTED,
                    message="任务因后端进程重启而中断，请重新创建任务。",
                    stage=record.stage,
                    retryable=True,
                )
                self.transition(
                    record.analysis_id,
                    status=TaskStatus.FAILED,
                    stage=record.stage,
                    progress=record.progress,
                    result_status=ResultStatus.INVALID,
                    error=error,
                    now=timestamp,
                )
                recovered.append(record.analysis_id)
            except (ValueError, OSError):
                continue
        return recovered
