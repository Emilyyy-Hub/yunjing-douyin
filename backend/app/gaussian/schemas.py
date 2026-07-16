from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, model_validator


class GaussianStatus(str, Enum):
    INPUT_UNAVAILABLE = "input_unavailable"
    ENVIRONMENT_UNAVAILABLE = "environment_unavailable"
    READY = "ready"
    TRAINING = "training"
    COMPLETED = "completed"
    FAILED = "failed"


class GaussianDataMode(str, Enum):
    MOCK = "mock"
    PUBLIC_SAMPLE = "public_sample"
    OFFLINE_REAL_SAMPLE = "offline_real_sample"
    USER_VIDEO_REAL = "user_video_real"


class GaussianAssetFormat(str, Enum):
    PLY = "ply"
    SPLAT = "splat"
    KSPLAT = "ksplat"


class GaussianInputSpec(BaseModel):
    video_id: str = Field(min_length=1)
    images_directory: str = Field(min_length=1)
    camera_analysis_file: str = Field(min_length=1)
    camera_intrinsics_source: str = Field(min_length=1)
    camera_extrinsics_source: str = Field(min_length=1)
    initial_point_cloud: str = Field(min_length=1)
    colmap_directory: str = Field(min_length=1)
    image_count: int = Field(gt=0)
    camera_count: int = Field(gt=0)
    source: str = Field(min_length=1)
    data_mode: GaussianDataMode
    is_real_inference: bool
    is_user_video: bool


class InputValidationResult(BaseModel):
    valid: bool
    status: GaussianStatus
    source: str = Field(min_length=1)
    data_mode: GaussianDataMode
    is_real_inference: bool = False
    is_user_video: bool = False
    image_count: int = 0
    camera_count: int = 0
    input_spec: GaussianInputSpec | None = None
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class GaussianEnvironment(BaseModel):
    available: bool
    provider: str = Field(min_length=1)
    implementation: str = Field(min_length=1)
    cuda_required: bool = True
    cuda_available: bool | None = None
    details: list[str] = Field(default_factory=list)


class GaussianTrainingConfig(BaseModel):
    enabled: bool = False
    implementation: str = "not_configured"
    options: dict[str, Any] = Field(default_factory=dict)


class GaussianOutputs(BaseModel):
    model: str | None = None
    checkpoint: str | None = None
    point_cloud: str | None = None


class GaussianOperationResult(BaseModel):
    succeeded: bool
    status: GaussianStatus
    message: str = Field(min_length=1)
    outputs: dict[str, str] = Field(default_factory=dict)


class GaussianManifest(BaseModel):
    schema_version: str = Field(min_length=1)
    video_id: str = Field(min_length=1)
    status: GaussianStatus
    provider: str = Field(min_length=1)
    data_mode: GaussianDataMode
    source: str = Field(min_length=1)
    is_real_training: bool
    is_user_video: bool
    input_validation: InputValidationResult
    environment: GaussianEnvironment
    training_config: GaussianTrainingConfig
    outputs: GaussianOutputs
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)


class PublicGaussianSampleManifest(BaseModel):
    schema_version: str = Field(min_length=1)
    scene_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")
    status: GaussianStatus
    provider: str = Field(min_length=1)
    data_mode: GaussianDataMode
    source: str = Field(min_length=1)
    source_url: str = Field(min_length=1)
    asset_license: str = Field(min_length=1)
    redistribution_allowed: bool
    data_nature: str = Field(min_length=1)
    format: GaussianAssetFormat
    file_size_bytes: int = Field(gt=0)
    model_url: str = Field(min_length=1)
    is_real_training: bool
    is_user_video: bool
    is_current_upload_result: bool
    vggt_real_inference_enabled: bool
    user_video_3dgs_training_enabled: bool

    @model_validator(mode="after")
    def validate_public_sample_truthfulness(self) -> "PublicGaussianSampleManifest":
        if self.status != GaussianStatus.COMPLETED:
            raise ValueError("公开样例 manifest 的 status 必须为 completed。")
        if self.data_mode != GaussianDataMode.PUBLIC_SAMPLE:
            raise ValueError("公开样例 manifest 的 data_mode 必须为 public_sample。")
        if self.data_nature != "external_pre_generated_gaussian":
            raise ValueError("公开样例必须标记为外部预生成 Gaussian 资源。")
        if any(
            (
                self.is_real_training,
                self.is_user_video,
                self.is_current_upload_result,
                self.vggt_real_inference_enabled,
                self.user_video_3dgs_training_enabled,
            )
        ):
            raise ValueError("公开样例不得标记为用户视频或当前系统真实推理结果。")
        if not self._is_safe_url(self.source_url):
            raise ValueError("source_url 必须是安全的 HTTPS URL。")
        if not self._is_safe_url(self.model_url, allow_relative=True):
            raise ValueError("model_url 必须是安全相对 URL 或 HTTPS URL。")
        return self

    @staticmethod
    def _is_safe_url(value: str, allow_relative: bool = False) -> bool:
        candidate = value.strip()
        if allow_relative and candidate.startswith("/") and not candidate.startswith("//"):
            return "\\" not in candidate and ".." not in candidate.split("/")
        return candidate.startswith("https://") and "@" not in candidate.partition("//")[2].partition("/")[0]
