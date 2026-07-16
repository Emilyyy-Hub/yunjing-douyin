from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable

from app.analysis_tasks.repository import utc_now
from app.analysis_tasks.schemas import (
    AnalysisResultManifest,
    AnalysisTaskError,
    AnalysisTaskRecord,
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
        available = {"analysis_result"}
        result_status = ResultStatus.READY if requested.issubset(available) else ResultStatus.PARTIAL
        warnings = ["Mock 教学结果，不是真实 VGGT 推理或用户视频 3DGS 训练结果。"]
        unavailable = sorted(requested - available)
        if unavailable:
            warnings.append(f"未生成请求输出：{', '.join(unavailable)}")

        return AnalysisResultManifest(
            analysis_id=task.analysis_id,
            result_status=result_status,
            data_mode=GaussianDataMode.MOCK,
            requested_outputs=task.requested_outputs,
            outputs={
                "analysis_result": {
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
            },
            artifacts=[],
            provenance=TaskProvenance(
                source="built_in_mock_analysis",
                data_mode=GaussianDataMode.MOCK,
                is_real_inference=False,
                is_real_training=False,
                is_user_video=False,
                is_current_upload_result=False,
            ),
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
