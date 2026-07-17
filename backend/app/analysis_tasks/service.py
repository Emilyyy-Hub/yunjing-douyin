from __future__ import annotations

from uuid import uuid4
from pathlib import Path

from app.analysis_tasks.executors import (
    AnalysisExecutor,
    CpuVideoPreprocessingExecutor,
    MockAnalysisExecutor,
    PracticeScoringExecutor,
    PublicSampleAnalysisExecutor,
    RealAnalysisExecutor,
    TaskExecutionFailure,
)
from app.analysis_tasks.repository import (
    AnalysisTaskRepository,
    InvalidTaskTransitionError,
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
    RoiInput,
    TaskErrorCode,
    TaskProvenance,
    TaskStage,
    TaskStatus,
    TaskType,
    SubmitSubjectRoiRequest,
)
from app.gaussian.schemas import GaussianDataMode
from app.practice.coaching import build_real_cpu_motion_coaching
from app.practice.scoring import score_real_cpu_practice
from app.vision.motion_analysis import analyze_cpu_motion
from app.vision.subject_tracking import MIN_ROI_SIDE_PIXELS, SubjectTrackingRuntimeError, TrackerUnavailableError, track_subject_frames


class RoiSubmissionConflictError(RuntimeError):
    pass


class RoiSubmissionValidationError(ValueError):
    pass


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
            GaussianDataMode.USER_VIDEO_REAL: CpuVideoPreprocessingExecutor(self.repository.processed_root),
        }
        self.practice_executor = PracticeScoringExecutor(self.repository.get_result)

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
            task_type=request.task_type,
            video_id=request.practice_video_id if request.task_type == TaskType.PRACTICE_SCORING else request.video_id,
            scene_id=request.scene_id,
            reference_analysis_id=request.reference_analysis_id,
            practice_video_id=request.practice_video_id,
            start_time=request.start_time,
            end_time=request.end_time,
            roi=request.roi,
            requested_outputs=request.requested_outputs,
            result_status=ResultStatus.UNAVAILABLE,
            result_manifest=None,
            provenance=TaskProvenance(
                source="cpu_rule_based_practice_scoring" if request.task_type == TaskType.PRACTICE_SCORING else (
                    "requested_cpu_video_preprocessing" if request.data_mode == GaussianDataMode.USER_VIDEO_REAL else (
                    "requested_real_executor" if is_real_mode else (
                    "configured_public_sample" if request.data_mode == GaussianDataMode.PUBLIC_SAMPLE else "built_in_mock_analysis"
                    )
                    )
                ),
                data_mode=request.data_mode,
                is_real_inference=False,
                is_real_training=False,
                is_user_video=request.task_type == TaskType.PRACTICE_SCORING or request.data_mode == GaussianDataMode.USER_VIDEO_REAL,
                is_current_upload_result=request.task_type == TaskType.PRACTICE_SCORING or request.data_mode == GaussianDataMode.USER_VIDEO_REAL,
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

        executor = (
            self.practice_executor
            if task.task_type == TaskType.PRACTICE_SCORING and task.roi is not None
            else self.executors[task.data_mode]
        )
        try:
            result = executor.execute(task, report_progress)
            if task.task_type == TaskType.PRACTICE_SCORING and task.roi is None:
                result.outputs.update({
                    "reference_analysis_id": task.reference_analysis_id,
                    "practice_video_id": task.practice_video_id,
                })
            manifest_url = self.repository.save_result(result)
            if task.data_mode == GaussianDataMode.USER_VIDEO_REAL and task.roi is None:
                return self.repository.transition(
                    analysis_id,
                    status=TaskStatus.AWAITING_INPUT,
                    stage=TaskStage.AWAITING_ROI,
                    progress=50,
                    result_status=result.result_status,
                    result_manifest=manifest_url,
                    warnings=result.warnings,
                )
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
        if task.status not in (TaskStatus.AWAITING_INPUT, TaskStatus.SUCCEEDED) or task.result_status not in (ResultStatus.READY, ResultStatus.PARTIAL):
            raise ResultResourceMissingError("analysis result is not ready")
        return self.repository.get_result(analysis_id)

    def submit_roi(self, analysis_id: str, request: SubmitSubjectRoiRequest) -> AnalysisTaskRecord:
        task = self.repository.get(analysis_id)
        if task.status != TaskStatus.AWAITING_INPUT or task.stage != TaskStage.AWAITING_ROI:
            raise RoiSubmissionConflictError("任务未在等待 ROI，或跟踪已经启动。")
        if task.task_type not in (TaskType.MOTION_ANALYSIS, TaskType.PRACTICE_SCORING) or task.data_mode != GaussianDataMode.USER_VIDEO_REAL:
            raise RoiSubmissionValidationError("只有用户 CPU 分析或练习评分任务可以提交主体 ROI。")
        if task.video_id != request.video_id:
            raise RoiSubmissionValidationError("ROI 的 video_id 与分析任务不匹配。")
        if request.frame_index != 0:
            raise RoiSubmissionValidationError("主体 ROI 必须绑定当前任务的首帧 frame_index=0。")
        manifest = self.repository.get_result(analysis_id)
        preprocessing = manifest.outputs.get("video_preprocessing")
        if not isinstance(preprocessing, dict) or preprocessing.get("video_id") != task.video_id:
            raise RoiSubmissionValidationError("任务预处理结果与上传视频绑定不一致。")
        frames = preprocessing.get("extracted_frames")
        if not isinstance(frames, list) or not frames or preprocessing.get("first_frame") != frames[0]:
            raise RoiSubmissionValidationError("当前任务没有可验证的真实首帧。")
        metadata = preprocessing.get("video_metadata")
        if not isinstance(metadata, dict):
            raise RoiSubmissionValidationError("当前任务缺少首帧尺寸信息。")
        width = int(metadata.get("width", 0))
        height = int(metadata.get("height", 0))
        if request.width * width < MIN_ROI_SIDE_PIXELS or request.height * height < MIN_ROI_SIDE_PIXELS:
            raise RoiSubmissionValidationError(f"主体 ROI 的像素宽高必须至少为 {MIN_ROI_SIDE_PIXELS}。")
        try:
            normalized_roi = RoiInput.model_validate(request.model_dump(include={"x", "y", "width", "height"}))
            return self.repository.begin_roi_tracking(analysis_id, normalized_roi)
        except Exception as exc:
            if isinstance(exc, RoiSubmissionConflictError):
                raise
            if isinstance(exc, InvalidTaskTransitionError):
                raise RoiSubmissionConflictError("任务未在等待 ROI，或跟踪已经启动。") from exc
            raise

    def _tracking_frame_paths(self, analysis_id: str, manifest: AnalysisResultManifest) -> tuple[list[Path], dict]:
        preprocessing = manifest.outputs.get("video_preprocessing")
        if not isinstance(preprocessing, dict):
            raise SubjectTrackingRuntimeError("当前任务缺少真实视频预处理结果。")
        urls = preprocessing.get("extracted_frames")
        if not isinstance(urls, list) or not urls:
            raise SubjectTrackingRuntimeError("当前任务没有真实抽帧序列。")
        allowed_root = (self.repository.tasks_root / analysis_id / "preprocessing" / "frames").resolve()
        paths: list[Path] = []
        for url in urls:
            if not isinstance(url, str) or not url.startswith("/processed/") or "\\" in url or ".." in url.split("/"):
                raise SubjectTrackingRuntimeError("抽帧资源 URL 无效。")
            path = (self.repository.processed_root / url.removeprefix("/processed/")).resolve()
            if allowed_root not in path.parents or not path.is_file():
                raise SubjectTrackingRuntimeError("抽帧资源不属于当前分析任务。")
            paths.append(path)
        return paths, preprocessing

    def track_subject(self, analysis_id: str) -> AnalysisTaskRecord:
        task = self.repository.get(analysis_id)
        if task.status != TaskStatus.RUNNING or task.stage != TaskStage.VALIDATING_ROI or task.roi is None:
            raise RoiSubmissionConflictError("任务未准备好执行主体跟踪。")
        try:
            manifest = self.repository.get_result(analysis_id)
            frame_paths, preprocessing = self._tracking_frame_paths(analysis_id, manifest)
            task = self.repository.transition(
                analysis_id,
                status=TaskStatus.RUNNING,
                stage=TaskStage.TRACKING_SUBJECT,
                progress=56,
            )

            def report(processed: int, total: int) -> None:
                nonlocal task
                progress = 55 + round(40 * processed / total)
                task = self.repository.transition(
                    analysis_id,
                    status=TaskStatus.RUNNING,
                    stage=TaskStage.TRACKING_SUBJECT,
                    progress=progress,
                )

            selected_clip = preprocessing.get("selected_clip", {})
            result = track_subject_frames(
                frame_paths,
                task.roi,
                float(selected_clip.get("start_time", task.start_time or 0.0)),
                float(preprocessing.get("frame_interval", 0.5)),
                report,
            )
            selected_roi = {
                "analysis_id": analysis_id,
                "video_id": task.video_id,
                "frame_index": 0,
                "coordinate_space": "normalized_top_left",
                **task.roi.model_dump(),
            }
            updated = manifest.model_copy(deep=True)
            preprocessing["processing_status"] = result.status
            preprocessing["provenance"]["roi_tracking_performed"] = True
            preprocessing["warnings"] = result.warnings
            updated.outputs["video_preprocessing"] = preprocessing
            updated.outputs.update({
                "selected_roi": selected_roi,
                "roi_track": result.roi_track,
                "tracking_summary": result.tracking_summary,
                "processing_status": result.status,
                "tracking_provenance": result.provenance,
            })
            updated.warnings = result.warnings
            updated.errors = []
            updated.generated_at = utc_now()
            self.repository.save_result(updated)
            task = self.repository.transition(
                analysis_id,
                status=TaskStatus.RUNNING,
                stage=TaskStage.TRACKING_COMPLETED,
                progress=95,
                warnings=result.warnings,
            )
            if result.status == "tracking_completed":
                task = self.repository.transition(
                    analysis_id,
                    status=TaskStatus.RUNNING,
                    stage=TaskStage.ANALYZING_MOTION,
                    progress=95,
                    warnings=result.warnings,
                )

                def report_motion(processed: int, total: int) -> None:
                    nonlocal task
                    progress = 95 + int(4 * processed / max(total, 1))
                    task = self.repository.transition(
                        analysis_id,
                        status=TaskStatus.RUNNING,
                        stage=TaskStage.ANALYZING_MOTION,
                        progress=progress,
                    )

                motion = analyze_cpu_motion(
                    frame_paths,
                    result.roi_track,
                    result.tracking_summary,
                    report_motion,
                )
                processing_status = "motion_analysis_completed" if motion.status == "ready" else "analysis_unavailable"
                preprocessing["processing_status"] = processing_status
                preprocessing["provenance"]["opencv_motion_analysis_performed"] = True
                preprocessing["warnings"] = motion.warnings
                updated.outputs["video_preprocessing"] = preprocessing
                updated.outputs.update({
                    "motion_analysis": motion.motion_analysis,
                    "subject_path": motion.subject_path,
                    "camera_path": motion.camera_path,
                    "processing_status": processing_status,
                    "motion_analysis_provenance": motion.provenance,
                })
                for output_name in (
                    "composition_target", "subject_scale_change", "movement_direction",
                    "speed_and_rhythm", "motion_signals",
                ):
                    if output_name in motion.motion_analysis:
                        updated.outputs[output_name] = motion.motion_analysis[output_name]
                updated.result_status = ResultStatus.READY if motion.status == "ready" else ResultStatus.PARTIAL
                updated.warnings = motion.warnings
                updated.errors = motion.errors
                updated.generated_at = utc_now()
                self.repository.save_result(updated)
                task = self.repository.transition(
                    analysis_id,
                    status=TaskStatus.RUNNING,
                    stage=TaskStage.MOTION_ANALYSIS_COMPLETED,
                    progress=99,
                    warnings=motion.warnings,
                )
            else:
                motion = analyze_cpu_motion(frame_paths, result.roi_track, result.tracking_summary)
                combined_warnings = list(dict.fromkeys([*result.warnings, *motion.warnings]))
                updated.outputs.update({
                    "motion_analysis": motion.motion_analysis,
                    "subject_path": motion.subject_path,
                    "camera_path": motion.camera_path,
                    "motion_analysis_provenance": motion.provenance,
                })
                updated.result_status = ResultStatus.PARTIAL
                updated.warnings = combined_warnings
                updated.errors = motion.errors
                updated.generated_at = utc_now()
                self.repository.save_result(updated)
                task = self.repository.transition(
                    analysis_id,
                    status=TaskStatus.RUNNING,
                    stage=TaskStage.MOTION_ANALYSIS_COMPLETED,
                    progress=99,
                    warnings=combined_warnings,
                )
            if task.task_type == TaskType.PRACTICE_SCORING:
                task = self.repository.transition(
                    analysis_id,
                    status=TaskStatus.RUNNING,
                    stage=TaskStage.PREPARING_RESULT,
                    progress=99,
                    warnings=updated.warnings,
                )
                try:
                    reference_task = self.repository.get(task.reference_analysis_id or "")
                    reference = (
                        self.repository.get_result(task.reference_analysis_id or "")
                        if reference_task.status == TaskStatus.SUCCEEDED
                        else None
                    )
                except (TaskNotFoundError, ResultResourceMissingError, ValueError, OSError):
                    reference = None
                scoring = score_real_cpu_practice(
                    task.reference_analysis_id or "",
                    task.practice_video_id or "",
                    reference,
                    updated,
                )
                updated.outputs.update({
                    "practice_scoring": scoring,
                    "reference_analysis_id": task.reference_analysis_id,
                    "practice_video_id": task.practice_video_id,
                })
                updated.provenance = TaskProvenance(
                    source="cpu_opencv_rule_based_practice_scoring",
                    data_mode=GaussianDataMode.USER_VIDEO_REAL,
                    is_real_inference=False,
                    is_real_training=False,
                    is_user_video=True,
                    is_current_upload_result=True,
                )
                updated.result_status = ResultStatus.READY if scoring["status"] == "ready" else ResultStatus.PARTIAL
                updated.warnings = list(dict.fromkeys([*updated.warnings, *scoring.get("warnings", [])]))
                updated.errors = [*updated.errors, *scoring.get("errors", [])]
                updated.generated_at = utc_now()
                self.repository.save_result(updated)
                return self.repository.transition(
                    analysis_id,
                    status=TaskStatus.SUCCEEDED,
                    stage=TaskStage.COMPLETED,
                    progress=100,
                    result_status=updated.result_status,
                    result_manifest=f"/processed/tasks/{analysis_id}/result.json",
                    warnings=updated.warnings,
                )

            coaching = build_real_cpu_motion_coaching(
                analysis_id,
                task.video_id,
                task.data_mode.value,
                updated.outputs,
                updated.warnings,
            )
            updated.outputs["coaching"] = coaching
            updated.result_status = (
                ResultStatus.READY
                if motion.status == "ready" and coaching["status"] == "ready"
                else ResultStatus.PARTIAL
            )
            updated.generated_at = utc_now()
            self.repository.save_result(updated)
            return self.repository.transition(
                analysis_id,
                status=TaskStatus.SUCCEEDED,
                stage=TaskStage.COMPLETED,
                progress=100,
                result_status=updated.result_status,
                result_manifest=f"/processed/tasks/{analysis_id}/result.json",
                warnings=updated.warnings,
            )
        except TrackerUnavailableError as exc:
            error = AnalysisTaskError(
                code=TaskErrorCode.TRACKER_UNAVAILABLE,
                message=str(exc),
                stage=task.stage,
                retryable=False,
                details={"reason": "opencv_cpu_tracker_unavailable"},
            )
            return self.repository.transition(
                analysis_id,
                status=TaskStatus.FAILED,
                stage=task.stage,
                progress=task.progress,
                result_status=ResultStatus.INVALID,
                error=error,
            )
        except SubjectTrackingRuntimeError as exc:
            error = AnalysisTaskError(
                code=TaskErrorCode.TRACKING_FAILED,
                message=str(exc),
                stage=task.stage,
                retryable=False,
                details={"reason": "cpu_subject_tracking_failed"},
            )
            return self.repository.transition(
                analysis_id,
                status=TaskStatus.FAILED,
                stage=task.stage,
                progress=task.progress,
                result_status=ResultStatus.INVALID,
                error=error,
            )
        except Exception:
            motion_stage = task.stage in (TaskStage.ANALYZING_MOTION, TaskStage.MOTION_ANALYSIS_COMPLETED)
            error = AnalysisTaskError(
                code=TaskErrorCode.MOTION_ANALYSIS_FAILED if motion_stage else TaskErrorCode.TRACKING_FAILED,
                message="CPU 运镜分析执行失败。" if motion_stage else "CPU 主体跟踪执行失败。",
                stage=task.stage,
                retryable=False,
                details={"reason": "unexpected_motion_analysis_failure" if motion_stage else "unexpected_tracking_failure"},
            )
            return self.repository.transition(
                analysis_id,
                status=TaskStatus.FAILED,
                stage=task.stage,
                progress=task.progress,
                result_status=ResultStatus.INVALID,
                error=error,
            )

    def recover_interrupted(self) -> list[str]:
        return self.repository.recover_interrupted()


def build_default_task_service() -> AnalysisTaskService:
    repository = AnalysisTaskRepository()
    repository.recover_interrupted()
    return AnalysisTaskService(repository)
