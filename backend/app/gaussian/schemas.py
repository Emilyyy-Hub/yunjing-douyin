from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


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
