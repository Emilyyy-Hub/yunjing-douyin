from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable

from app.analysis_tasks.repository import utc_now
from app.analysis_tasks.schemas import (
    AnalysisResultManifest,
    AnalysisTaskError,
    AnalysisTaskRecord,
    ResultArtifact,
    ResultStatus,
    TaskErrorCode,
    TaskProvenance,
    TaskStage,
)
from app.gaussian.public_samples import (
    PublicSampleManifestError,
    PublicSampleManifestStore,
    PublicSampleNotFoundError,
)
from app.gaussian.schemas import GaussianDataMode
from app.practice.coaching import build_motion_coaching
from app.practice.scoring import score_practice
from app.practice.tracking import PRACTICE_FRAME_INTERVAL_SECONDS, track_practice_roi
from app.services.frame_extractor import (
    FFmpegNotInstalledError,
    FrameExtractionError,
    ProcessingOutputError,
    VideoClipError,
    VideoFileMissingError,
    VideoIdNotFoundError,
    VideoProbeError,
    create_cpu_analysis_clip,
    extract_clip_frames,
    extract_cpu_analysis_frames,
    probe_video,
    resolve_video_path,
    validate_clip_range,
)


ProgressCallback = Callable[[TaskStage, int], None]


class TaskExecutionFailure(RuntimeError):
    def __init__(self, error: AnalysisTaskError) -> None:
        super().__init__(error.message)
        self.error = error


class AnalysisExecutor(ABC):
    data_mode: GaussianDataMode

    @abstractmethod
    def execute(self, task: AnalysisTaskRecord, report_progress: ProgressCallback) -> AnalysisResultManifest:
        raise NotImplementedError


class MockAnalysisExecutor(AnalysisExecutor):
    data_mode = GaussianDataMode.MOCK

    def execute(self, task: AnalysisTaskRecord, report_progress: ProgressCallback) -> AnalysisResultManifest:
        report_progress(TaskStage.ANALYZING_CAMERA, 40)
        report_progress(TaskStage.PREPARING_RESULT, 90)
        requested = set(task.requested_outputs)
        available = {"analysis_result", "coaching"}
        result_status = ResultStatus.READY if requested.issubset(available) else ResultStatus.PARTIAL
        warnings = ["Mock 教学结果，不是真实 VGGT 推理或用户视频 3DGS 训练结果。"]
        unavailable = sorted(requested - available)
        if unavailable:
            warnings.append(f"未生成请求输出：{', '.join(unavailable)}")

        analysis_result = {
            "shot_type": "横移跟拍",
            "confidence": 0.82,
            "subject_path": [
                {"t": 0, "x": 0, "y": 0, "z": 0},
                {"t": 1, "x": 1, "y": 0, "z": 0},
                {"t": 2, "x": 2, "y": 0, "z": 0},
                {"t": 3, "x": 3, "y": 0, "z": 0},
                {"t": 4, "x": 4, "y": 0, "z": 0},
            ],
            "camera_path": [
                {"t": 0, "x": 0, "y": 1.4, "z": 3},
                {"t": 1, "x": 1, "y": 1.4, "z": 3},
                {"t": 2, "x": 2, "y": 1.4, "z": 3},
                {"t": 3, "x": 3, "y": 1.4, "z": 3},
                {"t": 4, "x": 4, "y": 1.4, "z": 3},
            ],
            "tips": [
                "与主体保持相对固定距离，平行向右移动。",
                "移动时使用小碎步，手机尽量贴近身体。",
                "让主体保持在画面中心偏右。",
            ],
            "subject_instruction": "人物向右侧匀速行走，步幅稳定。",
            "camera_instruction": "摄影者与人物保持相对固定距离，平行向右移动。",
            "composition": "主体保持在画面中心偏右，背景线条尽量保持平稳。",
            "device_advice": "双手持机，手肘贴近身体，使用 1 倍主摄。",
            "safety_warning": "不要在机动车道、楼梯边缘或拥挤场地倒退拍摄。",
        }
        provenance = TaskProvenance(
            source="built_in_mock_analysis",
            data_mode=GaussianDataMode.MOCK,
            is_real_inference=False,
            is_real_training=False,
            is_user_video=False,
            is_current_upload_result=False,
        )
        return AnalysisResultManifest(
            analysis_id=task.analysis_id,
            result_status=result_status,
            data_mode=GaussianDataMode.MOCK,
            requested_outputs=task.requested_outputs,
            outputs={
                "analysis_result": analysis_result,
                "coaching": build_motion_coaching(analysis_result, task.roi, provenance),
            },
            artifacts=[],
            provenance=provenance,
            warnings=warnings,
            generated_at=utc_now(),
        )


class PublicSampleAnalysisExecutor(AnalysisExecutor):
    data_mode = GaussianDataMode.PUBLIC_SAMPLE

    def __init__(self, sample_store: PublicSampleManifestStore | None = None) -> None:
        self.sample_store = sample_store or PublicSampleManifestStore()

    def execute(self, task: AnalysisTaskRecord, report_progress: ProgressCallback) -> AnalysisResultManifest:
        report_progress(TaskStage.PREPARING_RESULT, 50)
        try:
            sample = self.sample_store.read(task.scene_id or "")
        except (PublicSampleNotFoundError, PublicSampleManifestError) as exc:
            raise TaskExecutionFailure(
                AnalysisTaskError(
                    code=TaskErrorCode.SAMPLE_UNAVAILABLE,
                    message="当前没有可用且许可已确认的公开 Gaussian 样例。",
                    stage=TaskStage.PREPARING_RESULT,
                    retryable=False,
                )
            ) from exc

        if not sample.model_url.startswith("/processed/"):
            raise TaskExecutionFailure(
                AnalysisTaskError(
                    code=TaskErrorCode.SAMPLE_UNAVAILABLE,
                    message="公开样例没有可由结果接口安全返回的本地相对资源 URL。",
                    stage=TaskStage.PREPARING_RESULT,
                    retryable=False,
                )
            )
        raise TaskExecutionFailure(
            AnalysisTaskError(
                code=TaskErrorCode.SAMPLE_UNAVAILABLE,
                message="公开样例资源尚未配置到任务结果存储边界。",
                stage=TaskStage.PREPARING_RESULT,
                retryable=False,
            )
        )


class RealAnalysisExecutor(AnalysisExecutor):
    def __init__(self, data_mode: GaussianDataMode) -> None:
        if data_mode not in (GaussianDataMode.OFFLINE_REAL_SAMPLE, GaussianDataMode.USER_VIDEO_REAL):
            raise ValueError("real executor only accepts real data modes")
        self.data_mode = data_mode

    def execute(self, task: AnalysisTaskRecord, report_progress: ProgressCallback) -> AnalysisResultManifest:
        report_progress(TaskStage.ANALYZING_CAMERA, 20)
        raise TaskExecutionFailure(
            AnalysisTaskError(
                code=TaskErrorCode.RUNTIME_UNAVAILABLE,
                message="真实 VGGT/3DGS 运行环境未在本任务 API 中启用。",
                stage=TaskStage.ANALYZING_CAMERA,
                retryable=False,
            )
        )


class CpuVideoPreprocessingExecutor(AnalysisExecutor):
    data_mode = GaussianDataMode.USER_VIDEO_REAL

    def __init__(self, processed_root) -> None:
        self.processed_root = processed_root

    @staticmethod
    def _failure(
        code: TaskErrorCode,
        message: str,
        stage: TaskStage,
        *,
        retryable: bool,
        details: dict | None = None,
    ) -> TaskExecutionFailure:
        return TaskExecutionFailure(
            AnalysisTaskError(
                code=code,
                message=message,
                stage=stage,
                retryable=retryable,
                details=details or {},
            )
        )

    def execute(self, task: AnalysisTaskRecord, report_progress: ProgressCallback) -> AnalysisResultManifest:
        video_id = task.video_id or ""
        start_time = task.start_time
        end_time = task.end_time
        report_progress(TaskStage.VALIDATING_VIDEO, 15)
        try:
            video_path = resolve_video_path(video_id)
        except (VideoIdNotFoundError, VideoFileMissingError) as exc:
            raise self._failure(
                TaskErrorCode.VIDEO_NOT_FOUND,
                "找不到该 video_id 对应的已上传视频。",
                TaskStage.VALIDATING_VIDEO,
                retryable=False,
                details={"video_id": video_id, "reason": "upload_missing"},
            ) from exc

        report_progress(TaskStage.PROBING_VIDEO, 25)
        try:
            metadata = probe_video(video_path)
        except FFmpegNotInstalledError as exc:
            raise self._failure(
                TaskErrorCode.FFPROBE_UNAVAILABLE,
                "ffprobe 当前不可用，无法读取视频元数据。",
                TaskStage.PROBING_VIDEO,
                retryable=True,
                details={"tool": "ffprobe"},
            ) from exc
        except VideoProbeError as exc:
            raise self._failure(
                TaskErrorCode.VIDEO_INVALID,
                "上传文件不是可处理的视频，或视频文件已经损坏。",
                TaskStage.PROBING_VIDEO,
                retryable=False,
                details={"video_id": video_id, "reason": "probe_failed"},
            ) from exc

        if start_time is None or end_time is None:
            raise self._failure(
                TaskErrorCode.CLIP_INVALID,
                "用户 CPU 分析需要明确的片段开始与结束时间。",
                TaskStage.PROBING_VIDEO,
                retryable=False,
                details={"reason": "clip_range_missing"},
            )
        try:
            validate_clip_range(metadata, start_time, end_time)
        except VideoClipError as exc:
            raise self._failure(
                TaskErrorCode.CLIP_INVALID,
                str(exc),
                TaskStage.PROBING_VIDEO,
                retryable=False,
                details={
                    "start_time": start_time,
                    "end_time": end_time,
                    "video_duration": metadata["duration"],
                },
            ) from exc

        report_progress(TaskStage.CLIPPING_VIDEO, 35)
        try:
            temporary_dir, temporary_clip = create_cpu_analysis_clip(
                video_path,
                task.analysis_id,
                start_time,
                end_time,
                self.processed_root,
            )
        except FFmpegNotInstalledError as exc:
            raise self._failure(
                TaskErrorCode.FFMPEG_UNAVAILABLE,
                "FFmpeg 当前不可用，无法裁剪视频。",
                TaskStage.CLIPPING_VIDEO,
                retryable=True,
                details={"tool": "ffmpeg"},
            ) from exc
        except VideoClipError as exc:
            raise self._failure(
                TaskErrorCode.CLIPPING_FAILED,
                "FFmpeg 未能完成所选视频片段的裁剪。",
                TaskStage.CLIPPING_VIDEO,
                retryable=True,
                details={"reason": "ffmpeg_clip_failed"},
            ) from exc
        except ProcessingOutputError as exc:
            raise self._failure(
                TaskErrorCode.OUTPUT_UNAVAILABLE,
                str(exc),
                TaskStage.CLIPPING_VIDEO,
                retryable=True,
                details={"reason": "output_not_writable"},
            ) from exc

        report_progress(TaskStage.EXTRACTING_FRAMES, 45)
        try:
            clip_path, frame_paths = extract_cpu_analysis_frames(
                temporary_clip,
                temporary_dir,
                task.analysis_id,
                self.processed_root,
            )
        except FFmpegNotInstalledError as exc:
            raise self._failure(
                TaskErrorCode.FFMPEG_UNAVAILABLE,
                "FFmpeg 当前不可用，无法抽取视频帧。",
                TaskStage.EXTRACTING_FRAMES,
                retryable=True,
                details={"tool": "ffmpeg"},
            ) from exc
        except FrameExtractionError as exc:
            raise self._failure(
                TaskErrorCode.FRAME_EXTRACTION_FAILED,
                "FFmpeg 未能从裁剪片段中抽取视频帧。",
                TaskStage.EXTRACTING_FRAMES,
                retryable=True,
                details={"reason": "ffmpeg_frame_extraction_failed"},
            ) from exc
        except ProcessingOutputError as exc:
            raise self._failure(
                TaskErrorCode.OUTPUT_UNAVAILABLE,
                str(exc),
                TaskStage.EXTRACTING_FRAMES,
                retryable=True,
                details={"reason": "output_not_writable"},
            ) from exc

        artifact_base = f"/processed/tasks/{task.analysis_id}/preprocessing"
        clip_url = f"{artifact_base}/{clip_path.name}"
        frame_urls = [f"{artifact_base}/frames/{path.name}" for path in frame_paths]
        warnings = [
            "本结果只完成用户视频的真实 FFmpeg 预处理，尚未初始化或跟踪人物 ROI。",
            "尚未执行 OpenCV 运镜分析，也未执行 VGGT、3DGS、点云或 Gaussian 处理。",
        ]
        requested = set(task.requested_outputs)
        available = {"video_preprocessing"}
        unavailable = sorted(requested - available)
        if unavailable:
            warnings.append(f"本阶段未生成请求输出：{', '.join(unavailable)}")
        result_status = ResultStatus.READY if requested.issubset(available) else ResultStatus.PARTIAL
        provenance = TaskProvenance(
            source="ffmpeg_user_video_preprocessing",
            data_mode=GaussianDataMode.USER_VIDEO_REAL,
            is_real_inference=False,
            is_real_training=False,
            is_user_video=True,
            is_current_upload_result=True,
        )
        artifacts = [ResultArtifact(name="selected_clip", status=ResultStatus.READY, url=clip_url)]
        artifacts.extend(
            ResultArtifact(name=f"frame_{index:04d}", status=ResultStatus.READY, url=url)
            for index, url in enumerate(frame_urls, start=1)
        )
        return AnalysisResultManifest(
            analysis_id=task.analysis_id,
            result_status=result_status,
            data_mode=GaussianDataMode.USER_VIDEO_REAL,
            requested_outputs=task.requested_outputs,
            outputs={
                "video_preprocessing": {
                    "video_id": video_id,
                    "source_video": {"url": f"/uploads/{video_id}.mp4"},
                    "selected_clip": {
                        "start_time": start_time,
                        "end_time": end_time,
                        "duration": round(end_time - start_time, 3),
                        "url": clip_url,
                    },
                    "video_metadata": metadata,
                    "extracted_frames": frame_urls,
                    "first_frame": frame_urls[0],
                    "frame_count": len(frame_urls),
                    "frame_interval": 0.5,
                    "processing_status": "awaiting_roi",
                    "provenance": {
                        "source": "ffmpeg_user_video_preprocessing",
                        "real_video_preprocessing": True,
                        "roi_tracking_performed": False,
                        "opencv_motion_analysis_performed": False,
                        "vggt_performed": False,
                        "three_dgs_performed": False,
                    },
                    "warnings": warnings,
                    "errors": [],
                }
            },
            artifacts=artifacts,
            provenance=provenance,
            warnings=warnings,
            errors=[],
            generated_at=utc_now(),
        )


class PracticeScoringExecutor:
    def __init__(self, result_loader: Callable[[str], AnalysisResultManifest]) -> None:
        self.result_loader = result_loader

    def execute(self, task: AnalysisTaskRecord, report_progress: ProgressCallback) -> AnalysisResultManifest:
        report_progress(TaskStage.EXTRACTING_FRAMES, 25)
        try:
            reference = self.result_loader(task.reference_analysis_id or "")
        except Exception as exc:
            raise TaskExecutionFailure(
                AnalysisTaskError(
                    code=TaskErrorCode.INPUT_UNAVAILABLE,
                    message="参考运镜结果不存在或尚未准备好。",
                    stage=TaskStage.EXTRACTING_FRAMES,
                    retryable=False,
                )
            ) from exc
        if reference.data_mode == GaussianDataMode.USER_VIDEO_REAL:
            raise TaskExecutionFailure(
                AnalysisTaskError(
                    code=TaskErrorCode.INPUT_UNAVAILABLE,
                    message="真实 CPU 参考教学尚未接入练习评分，请等待练习评分阶段批准。",
                    stage=TaskStage.EXTRACTING_FRAMES,
                    retryable=False,
                    details={"reason": "real_cpu_practice_scoring_not_enabled"},
                )
            )
        coaching = reference.outputs.get("coaching")
        if not isinstance(coaching, dict):
            analysis_result = reference.outputs.get("analysis_result")
            if not isinstance(analysis_result, dict):
                raise TaskExecutionFailure(
                    AnalysisTaskError(
                        code=TaskErrorCode.INPUT_UNAVAILABLE,
                        message="参考任务没有可用的 Camera Motion 结果。",
                        stage=TaskStage.EXTRACTING_FRAMES,
                        retryable=False,
                    )
                )
            coaching = build_motion_coaching(analysis_result, None, reference.provenance)
        try:
            frames = extract_clip_frames(
                task.practice_video_id or "",
                task.start_time or 0.0,
                task.end_time or 0.0,
                PRACTICE_FRAME_INTERVAL_SECONDS,
                f"practice-{task.analysis_id.removeprefix('analysis_')}",
            )
        except (FFmpegNotInstalledError, FrameExtractionError, VideoFileMissingError, VideoIdNotFoundError, VideoProbeError) as exc:
            raise TaskExecutionFailure(
                AnalysisTaskError(
                    code=TaskErrorCode.INPUT_UNAVAILABLE,
                    message=str(exc),
                    stage=TaskStage.EXTRACTING_FRAMES,
                    retryable=True,
                )
            ) from exc
        report_progress(TaskStage.ANALYZING_CAMERA, 60)
        track = track_practice_roi(frames, task.roi, task.start_time or 0.0)
        report_progress(TaskStage.PREPARING_RESULT, 90)
        scoring = score_practice(
            task.reference_analysis_id or "",
            task.practice_video_id or "",
            coaching,
            track,
        )
        warnings = list(scoring.get("warnings", []))
        provenance = TaskProvenance(
            source="cpu_rule_based_practice_scoring",
            data_mode=GaussianDataMode.USER_VIDEO_REAL,
            is_real_inference=False,
            is_real_training=False,
            is_user_video=True,
            is_current_upload_result=True,
        )
        return AnalysisResultManifest(
            analysis_id=task.analysis_id,
            result_status=ResultStatus.READY,
            data_mode=GaussianDataMode.USER_VIDEO_REAL,
            requested_outputs=task.requested_outputs,
            outputs={
                "practice_scoring": scoring,
                "reference_analysis_id": task.reference_analysis_id,
                "practice_video_id": task.practice_video_id,
            },
            artifacts=[],
            provenance=provenance,
            warnings=warnings,
            errors=[],
            generated_at=utc_now(),
        )
