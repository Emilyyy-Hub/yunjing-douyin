from __future__ import annotations

from uuid import uuid4

from app.analysis_tasks.executors import (
    AnalysisExecutor,
    MockAnalysisExecutor,
    PublicSampleAnalysisExecutor,
    RealAnalysisExecutor,
    TaskExecutionFailure,
)
from app.analysis_tasks.repository import (
    AnalysisTaskRepository,
    ResultResourceMissingError,
    TaskNotFoundError,
    utc_now,
)
from app.analysis_tasks.schemas import (
    AnalysisResultManifest,
    AnalysisTaskError,
    AnalysisTaskRecord,
    CreateAnalysisTaskRequest,
    ResultStatus,
    TaskErrorCode,
    TaskProvenance,
    TaskStage,
    TaskStatus,
)
from app.gaussian.schemas import GaussianDataMode


class AnalysisTaskService:
    def __init__(
        self,
        repository: AnalysisTaskRepository,
        executors: dict[GaussianDataMode, AnalysisExecutor] | None = None,
    ) -> None:
        self.repository = repository
        self.executors = executors or {
            GaussianDataMode.MOCK: MockAnalysisExecutor(),
            GaussianDataMode.PUBLIC_SAMPLE: PublicSampleAnalysisExecutor(),
            GaussianDataMode.OFFLINE_REAL_SAMPLE: RealAnalysisExecutor(GaussianDataMode.OFFLINE_REAL_SAMPLE),
            GaussianDataMode.USER_VIDEO_REAL: RealAnalysisExecutor(GaussianDataMode.USER_VIDEO_REAL),
        }

    def create(self, request: CreateAnalysisTaskRequest) -> AnalysisTaskRecord:
        timestamp = utc_now()
        analysis_id = f"analysis_{uuid4().hex[:24]}"
        is_real_mode = request.data_mode in (
            GaussianDataMode.OFFLINE_REAL_SAMPLE,
            GaussianDataMode.USER_VIDEO_REAL,
        )
        record = AnalysisTaskRecord(
            analysis_id=analysis_id,
            status=TaskStatus.PENDING,
            stage=TaskStage.CREATED,
            progress=0,
            data_mode=request.data_mode,
            video_id=request.video_id,
            scene_id=request.scene_id,
            requested_outputs=request.requested_outputs,
            result_status=ResultStatus.UNAVAILABLE,
            result_manifest=None,
            provenance=TaskProvenance(
                source="requested_real_executor" if is_real_mode else (
                    "configured_public_sample" if request.data_mode == GaussianDataMode.PUBLIC_SAMPLE else "built_in_mock_analysis"
                ),
                data_mode=request.data_mode,
                is_real_inference=False,
                is_real_training=False,
                is_user_video=request.data_mode == GaussianDataMode.USER_VIDEO_REAL,
                is_current_upload_result=False,
            ),
            warnings=[],
            error=None,
            created_at=timestamp,
            started_at=None,
            updated_at=timestamp,
            finished_at=None,
        )
        return self.repository.create(record)

    def execute(self, analysis_id: str) -> AnalysisTaskRecord:
        task = self.repository.transition(
            analysis_id,
            status=TaskStatus.PENDING,
            stage=TaskStage.QUEUED,
            progress=5,
        )
        task = self.repository.transition(
            analysis_id,
            status=TaskStatus.RUNNING,
            stage=TaskStage.QUEUED,
            progress=10,
        )

        def report_progress(stage: TaskStage, progress: int) -> None:
            nonlocal task
            task = self.repository.transition(
                analysis_id,
                status=TaskStatus.RUNNING,
                stage=stage,
                progress=progress,
            )

        executor = self.executors[task.data_mode]
        try:
            result = executor.execute(task, report_progress)
            manifest_url = self.repository.save_result(result)
            return self.repository.transition(
                analysis_id,
                status=TaskStatus.SUCCEEDED,
                stage=TaskStage.COMPLETED,
                progress=100,
                result_status=result.result_status,
                result_manifest=manifest_url,
                warnings=result.warnings,
            )
        except TaskExecutionFailure as exc:
            return self.repository.transition(
                analysis_id,
                status=TaskStatus.FAILED,
                stage=exc.error.stage,
                progress=task.progress,
                result_status=ResultStatus.INVALID,
                error=exc.error,
            )
        except Exception:
            error = AnalysisTaskError(
                code=TaskErrorCode.INTERNAL_ERROR,
                message="任务执行失败，请稍后重试。",
                stage=task.stage,
                retryable=True,
            )
            return self.repository.transition(
                analysis_id,
                status=TaskStatus.FAILED,
                stage=task.stage,
                progress=task.progress,
                result_status=ResultStatus.INVALID,
                error=error,
            )

    def get(self, analysis_id: str) -> AnalysisTaskRecord:
        return self.repository.get(analysis_id)

    def get_result(self, analysis_id: str) -> AnalysisResultManifest:
        task = self.repository.get(analysis_id)
        if task.status != TaskStatus.SUCCEEDED or task.result_status not in (ResultStatus.READY, ResultStatus.PARTIAL):
            raise ResultResourceMissingError("analysis result is not ready")
        return self.repository.get_result(analysis_id)

    def recover_interrupted(self) -> list[str]:
        return self.repository.recover_interrupted()


def build_default_task_service() -> AnalysisTaskService:
    repository = AnalysisTaskRepository()
    repository.recover_interrupted()
    return AnalysisTaskService(repository)
