from pathlib import Path

from app.gaussian.base import GaussianProvider
from app.gaussian.input_validator import GaussianInputValidator
from app.gaussian.schemas import (
    GaussianDataMode,
    GaussianEnvironment,
    GaussianManifest,
    GaussianOperationResult,
    GaussianStatus,
    InputValidationResult,
)


class UnavailableGaussianProvider(GaussianProvider):
    def __init__(self, validator: GaussianInputValidator | None = None) -> None:
        self.validator = validator or GaussianInputValidator()

    @property
    def provider_name(self) -> str:
        return "unavailable"

    def is_available(self) -> bool:
        return False

    def check_environment(self) -> GaussianEnvironment:
        return GaussianEnvironment(
            available=False,
            provider=self.provider_name,
            implementation="not_installed",
            cuda_required=True,
            cuda_available=None,
            details=[
                "未安装 gsplat 或其他 3DGS Provider。",
                "unavailable provider 不探测 CUDA，当前项目审计结果为本机 CUDA 不可用。",
                "当前骨架不会启动 CUDA 编译或训练。",
            ],
        )

    def validate_input(
        self, video_id: str, data_mode: GaussianDataMode
    ) -> InputValidationResult:
        return self.validator.validate(video_id, data_mode)

    def prepare_dataset(
        self, validation: InputValidationResult
    ) -> GaussianOperationResult:
        status = (
            GaussianStatus.INPUT_UNAVAILABLE
            if not validation.valid
            else GaussianStatus.ENVIRONMENT_UNAVAILABLE
        )
        return self._unavailable(status, "3DGS 数据集准备未执行。")

    def train(self, manifest: GaussianManifest) -> GaussianOperationResult:
        return self._unavailable(
            GaussianStatus.ENVIRONMENT_UNAVAILABLE,
            "3DGS Provider 不可用，训练未执行。",
        )

    def get_status(self, video_id: str) -> GaussianOperationResult:
        return self._unavailable(
            GaussianStatus.ENVIRONMENT_UNAVAILABLE,
            "当前不存在真实 3DGS 训练任务。",
        )

    def export_model(
        self, video_id: str, output_directory: Path
    ) -> GaussianOperationResult:
        return self._unavailable(
            GaussianStatus.ENVIRONMENT_UNAVAILABLE,
            "没有可导出的真实 Gaussian 模型。",
        )

    def cleanup(self, video_id: str) -> GaussianOperationResult:
        return self._unavailable(
            GaussianStatus.ENVIRONMENT_UNAVAILABLE,
            "没有 3DGS Provider 任务可清理。",
        )

    @staticmethod
    def _unavailable(status: GaussianStatus, message: str) -> GaussianOperationResult:
        return GaussianOperationResult(
            succeeded=False,
            status=status,
            message=message,
        )
