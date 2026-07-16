from __future__ import annotations

import math
import re
from datetime import datetime
from enum import Enum
from pathlib import PurePosixPath
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

from app.gaussian.schemas import GaussianDataMode


SCHEMA_VERSION = "1.0.0-rc1"
SCHEMA_STATUS = "release_candidate"
MATRIX_TOLERANCE = 1e-5


class SceneValidationStatus(str, Enum):
    SCHEMA_VALID = "schema_valid"
    SCHEMA_INVALID = "schema_invalid"
    ADAPTER_READY = "adapter_ready"
    ADAPTER_INCOMPLETE = "adapter_incomplete"
    COLMAP_INCOMPLETE = "colmap_incomplete"
    TRAINING_READY = "training_ready"
    TRAINING_BLOCKED = "training_blocked"
    PROVENANCE_UNVERIFIED = "provenance_unverified"
    PROVENANCE_INVALID = "provenance_invalid"
    CONVENTION_UNVERIFIED = "convention_unverified"


class ProvenanceStatus(str, Enum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"
    INVALID = "invalid"
    NOT_APPLICABLE = "not_applicable"


class ConventionStatus(str, Enum):
    VERIFIED = "verified"
    CONVENTION_UNVERIFIED = "convention_unverified"


class ScaleType(str, Enum):
    RELATIVE = "relative"
    METRIC = "metric"
    NORMALIZED = "normalized"
    UNKNOWN = "unknown"


def safe_relative_path(value: str) -> str:
    if not value or "\\" in value:
        raise ValueError("paths must be non-empty POSIX relative paths")
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or ":" in path.parts[0]:
        raise ValueError("paths must stay inside the processed video root")
    return value


def _finite(values: list[float]) -> bool:
    return all(math.isfinite(value) for value in values)


def finite_json(value: Any) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(finite_json(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return all(finite_json(item) for item in value)
    return True


def _flatten(matrix: list[list[float]]) -> list[float]:
    return [value for row in matrix for value in row]


def _matmul4(left: list[list[float]], right: list[list[float]]) -> list[list[float]]:
    return [[sum(left[row][k] * right[k][column] for k in range(4)) for column in range(4)] for row in range(4)]


def _det3(matrix: list[list[float]]) -> float:
    return (
        matrix[0][0] * (matrix[1][1] * matrix[2][2] - matrix[1][2] * matrix[2][1])
        - matrix[0][1] * (matrix[1][0] * matrix[2][2] - matrix[1][2] * matrix[2][0])
        + matrix[0][2] * (matrix[1][0] * matrix[2][1] - matrix[1][1] * matrix[2][0])
    )


def _quat_to_matrix(quaternion: list[float]) -> list[list[float]]:
    x, y, z, w = quaternion
    scale = 2.0 / sum(value * value for value in quaternion)
    return [
        [1 - scale * (y * y + z * z), scale * (x * y - z * w), scale * (x * z + y * w)],
        [scale * (x * y + z * w), 1 - scale * (x * x + z * z), scale * (y * z - x * w)],
        [scale * (x * z - y * w), scale * (y * z + x * w), 1 - scale * (x * x + y * y)],
    ]


class ContractModel(BaseModel):
    model_config = {"extra": "forbid"}


class ModelRecord(ContractModel):
    model_id: str = Field(min_length=1)
    model_version: str | None = None
    checkpoint_source: str | None = None
    official_repo_commit: str | None = None
    weights_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")

    @model_validator(mode="after")
    def reject_local_checkpoint_path(self) -> "ModelRecord":
        if self.checkpoint_source and re.match(r"^(?:[A-Za-z]:[\\/]|/|file:)", self.checkpoint_source):
            raise ValueError("checkpoint_source cannot expose a local absolute path")
        return self


class RuntimeRecord(ContractModel):
    runtime_name: str = Field(min_length=1)
    python_version: str | None = None
    torch_version: str | None = None
    cuda_version: str | None = None
    gpu_name: str | None = None
    command: list[str] | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @model_validator(mode="after")
    def reject_absolute_command_paths(self) -> "RuntimeRecord":
        if self.command and any(re.match(r"^(?:[A-Za-z]:[\\/]|/|file:)", argument) for argument in self.command):
            raise ValueError("runtime command cannot expose local absolute paths")
        return self


class InputBinding(ContractModel):
    task_id: str | None = None
    upload_id: str | None = None
    video_id: str | None = None
    input_artifact_ids: list[str] = Field(default_factory=list)
    input_frame_sha256: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_hashes(self) -> "InputBinding":
        if any(len(value) != 64 or any(char not in "0123456789abcdef" for char in value) for value in self.input_frame_sha256):
            raise ValueError("input frame hashes must be lowercase SHA-256")
        return self


class ProvenanceRecord(ContractModel):
    provenance_status: ProvenanceStatus
    source: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    data_mode: GaussianDataMode
    is_real_inference: bool
    is_real_training: None = None
    is_user_video: bool
    generated_by_current_system: bool
    generated_from_current_upload: bool
    model: ModelRecord | None = None
    input_binding: InputBinding
    run_report_artifact_id: str | None = None

    @model_validator(mode="after")
    def validate_truthfulness(self) -> "ProvenanceRecord":
        if self.data_mode == GaussianDataMode.PUBLIC_SAMPLE and (
            self.is_user_video or self.generated_from_current_upload or self.input_binding.video_id
        ):
            raise ValueError("public_sample cannot be marked as a user upload result")
        if self.data_mode == GaussianDataMode.MOCK and self.is_real_inference:
            raise ValueError("mock data cannot be marked as real inference")
        if self.data_mode == GaussianDataMode.USER_VIDEO_REAL:
            if not all((self.is_real_inference, self.is_user_video, self.generated_by_current_system, self.generated_from_current_upload)):
                raise ValueError("user_video_real requires real inference and current-system upload binding")
            evidence = (
                self.input_binding.task_id, self.input_binding.upload_id, self.input_binding.video_id,
                self.input_binding.input_artifact_ids, self.input_binding.input_frame_sha256,
                self.model, self.run_report_artifact_id,
            )
            if self.provenance_status == ProvenanceStatus.VERIFIED:
                if not all(evidence):
                    raise ValueError("verified user_video_real requires immutable task, input, model, weights, and run evidence")
                if not all((self.model.model_version, self.model.checkpoint_source, self.model.weights_sha256)):
                    raise ValueError("verified real VGGT inference requires model version, checkpoint source, and weights hash")
        return self


class CoordinateSystemSpec(ContractModel):
    name: Literal["opencv_camera_from_world"]
    handedness: Literal["right_handed"]
    x_axis_direction: Literal["right"]
    y_axis_direction: Literal["down"]
    z_axis_direction: Literal["forward"]
    camera_forward_axis: Literal["+z"]
    camera_up_axis: Literal["-y"]
    pose_direction: Literal["world_to_camera"]
    matrix_layout: Literal["row_major"]
    vector_convention: Literal["column_vector"]
    quaternion_order: Literal["xyzw_scalar_last"]
    quaternion_semantics: Literal["world_to_camera_rotation"]
    canonical_pose_field: Literal["world_to_camera_4x4"]
    numeric_tolerance: float = Field(default=MATRIX_TOLERANCE, gt=0, le=1e-3)
    status: ConventionStatus
    source_reference: str = Field(min_length=1)


class SourcePoseConvention(ContractModel):
    status: ConventionStatus
    source_pose_semantics: str | None = None
    source_transform_direction: str | None = None
    source_coordinate_system: str | None = None
    source_handedness: str | None = None
    source_x_axis_direction: str | None = None
    source_y_axis_direction: str | None = None
    source_z_axis_direction: str | None = None
    source_camera_forward_axis: str | None = None
    source_camera_up_axis: str | None = None
    source_matrix_layout: str | None = None
    source_vector_convention: str | None = None
    source_translation_semantics: str | None = None
    source_translation_scale: ScaleType
    source_translation_unit: str | None = None
    verification_sources: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_verified_source(self) -> "SourcePoseConvention":
        if self.status == ConventionStatus.VERIFIED:
            required = (
                self.source_pose_semantics, self.source_transform_direction, self.source_coordinate_system,
                self.source_handedness, self.source_x_axis_direction, self.source_y_axis_direction,
                self.source_z_axis_direction, self.source_camera_forward_axis, self.source_camera_up_axis,
                self.source_matrix_layout, self.source_vector_convention, self.source_translation_semantics,
                self.verification_sources,
            )
            if not all(required):
                raise ValueError("verified source convention requires complete semantics and sources")
        return self


class ScaleSpec(ContractModel):
    scale_type: ScaleType
    unit: str | None = None
    scale_factor: float | None = Field(default=None, gt=0)
    scale_reference: str | None = None
    normalization_method: str | None = None
    metric_verified: bool = False
    metric_calibration_artifact_id: str | None = None
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_scale(self) -> "ScaleSpec":
        if self.scale_type == ScaleType.METRIC:
            if self.unit != "meter" or self.scale_factor is None or not self.metric_calibration_artifact_id or not self.metric_verified:
                raise ValueError("metric scale requires meter units and calibration evidence")
        elif self.metric_verified or self.metric_calibration_artifact_id:
            raise ValueError("non-metric scale cannot claim metric calibration")
        if self.scale_type in (ScaleType.RELATIVE, ScaleType.UNKNOWN) and self.unit is not None:
            raise ValueError("relative or unknown scale cannot claim physical units")
        if self.scale_type == ScaleType.NORMALIZED and not self.normalization_method:
            raise ValueError("normalized scale requires a normalization method")
        return self


class ArtifactRecord(ContractModel):
    artifact_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    artifact_type: str = Field(min_length=1)
    relative_path: str = Field(min_length=1)
    media_type: str = Field(min_length=1)
    format: str = Field(min_length=1)
    shape: list[int] | None = None
    dtype: str | None = None
    size_bytes: int = Field(ge=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    required: bool
    generated_by: str = Field(min_length=1)
    source_stage: str = Field(min_length=1)
    source_provider: str = Field(min_length=1)
    provenance_status: ProvenanceStatus
    created_at: datetime
    source_artifact_ids: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_artifact(self) -> "ArtifactRecord":
        safe_relative_path(self.relative_path)
        if self.shape is not None and any(dimension <= 0 for dimension in self.shape):
            raise ValueError("artifact shape dimensions must be positive")
        if not finite_json(self.metadata):
            raise ValueError("artifact metadata cannot contain NaN or Infinity")
        return self


class InputFrameRecord(ContractModel):
    frame_index: int = Field(ge=1)
    frame_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    frame_filename: str = Field(min_length=1)
    relative_path: str = Field(min_length=1)
    timestamp_seconds: float = Field(ge=0)
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    source_stage: str = Field(min_length=1)
    selected_for_inference: bool
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_frame_path(self) -> "InputFrameRecord":
        safe_relative_path(self.relative_path)
        if PurePosixPath(self.frame_filename).name != self.frame_filename or "\\" in self.frame_filename:
            raise ValueError("frame filename must not contain a path")
        if PurePosixPath(self.relative_path).name != self.frame_filename:
            raise ValueError("frame filename must match relative_path")
        return self


class IntrinsicsRecord(ContractModel):
    matrix_3x3: list[list[float]]
    fx: float = Field(gt=0)
    fy: float = Field(gt=0)
    cx: float
    cy: float
    skew: float = 0.0
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    calibration_source: str = Field(min_length=1)
    resized_from: list[int] | None = None
    scaling_applied: list[float] | None = None
    authoritative_field: Literal["matrix_3x3"] = "matrix_3x3"

    @model_validator(mode="after")
    def validate_intrinsics(self) -> "IntrinsicsRecord":
        matrix = self.matrix_3x3
        if len(matrix) != 3 or any(len(row) != 3 for row in matrix) or not _finite(_flatten(matrix)):
            raise ValueError("intrinsics must be a finite 3x3 matrix")
        expected = [[self.fx, self.skew, self.cx], [0.0, self.fy, self.cy], [0.0, 0.0, 1.0]]
        if any(abs(matrix[row][column] - expected[row][column]) > MATRIX_TOLERANCE for row in range(3) for column in range(3)):
            raise ValueError("derived intrinsics do not match authoritative matrix_3x3")
        if self.resized_from is not None and (len(self.resized_from) != 2 or any(value <= 0 for value in self.resized_from)):
            raise ValueError("resized_from must be [width,height]")
        if self.scaling_applied is not None and (len(self.scaling_applied) != 2 or any(value <= 0 or not math.isfinite(value) for value in self.scaling_applied)):
            raise ValueError("scaling_applied must contain finite positive x/y scales")
        return self


class CanonicalPose(ContractModel):
    world_to_camera_4x4: list[list[float]]
    authoritative: Literal[True] = True


class DerivedPose(ContractModel):
    camera_to_world_4x4: list[list[float]]
    position_world: list[float]
    quaternion_xyzw: list[float]
    derived_from: Literal["world_to_camera_4x4"] = "world_to_camera_4x4"


class CameraRecord(ContractModel):
    frame_index: int = Field(ge=1)
    camera_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    frame_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    frame_filename: str = Field(min_length=1)
    timestamp_seconds: float = Field(ge=0)
    image_width: int = Field(gt=0)
    image_height: int = Field(gt=0)
    intrinsics: IntrinsicsRecord
    canonical_pose: CanonicalPose
    derived_pose: DerivedPose
    confidence: float | None = Field(default=None, ge=0, le=1)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_pose(self) -> "CameraRecord":
        world_to_camera = self.canonical_pose.world_to_camera_4x4
        camera_to_world = self.derived_pose.camera_to_world_4x4
        matrices = (world_to_camera, camera_to_world)
        if any(len(matrix) != 4 or any(len(row) != 4 for row in matrix) for matrix in matrices):
            raise ValueError("camera poses must be 4x4 matrices")
        if not all(_finite(_flatten(matrix)) for matrix in matrices):
            raise ValueError("camera poses must contain finite values")
        for matrix in matrices:
            if any(abs(matrix[3][column] - target) > MATRIX_TOLERANCE for column, target in enumerate((0, 0, 0, 1))):
                raise ValueError("homogeneous camera pose bottom row must be [0,0,0,1]")
        rotation = [row[:3] for row in world_to_camera[:3]]
        product = [[sum(rotation[row][k] * rotation[column][k] for k in range(3)) for column in range(3)] for row in range(3)]
        if any(abs(product[row][column] - (1.0 if row == column else 0.0)) > MATRIX_TOLERANCE for row in range(3) for column in range(3)):
            raise ValueError("world_to_camera rotation must be orthonormal")
        if abs(_det3(rotation) - 1.0) > MATRIX_TOLERANCE:
            raise ValueError("world_to_camera rotation determinant must be +1")
        inverse_product = _matmul4(world_to_camera, camera_to_world)
        if any(abs(inverse_product[row][column] - (1.0 if row == column else 0.0)) > MATRIX_TOLERANCE for row in range(4) for column in range(4)):
            raise ValueError("camera_to_world must be the inverse of world_to_camera")
        position = self.derived_pose.position_world
        if len(position) != 3 or not _finite(position) or any(abs(position[index] - camera_to_world[index][3]) > MATRIX_TOLERANCE for index in range(3)):
            raise ValueError("position_world must be derived from camera_to_world translation")
        quaternion = self.derived_pose.quaternion_xyzw
        if len(quaternion) != 4 or not _finite(quaternion) or abs(sum(value * value for value in quaternion) - 1.0) > MATRIX_TOLERANCE:
            raise ValueError("quaternion_xyzw must be finite and normalized")
        quaternion_rotation = _quat_to_matrix(quaternion)
        if any(abs(quaternion_rotation[row][column] - rotation[row][column]) > MATRIX_TOLERANCE for row in range(3) for column in range(3)):
            raise ValueError("quaternion must represent the authoritative world_to_camera rotation")
        if self.intrinsics.image_width != self.image_width or self.intrinsics.image_height != self.image_height:
            raise ValueError("camera and intrinsics image dimensions must match")
        return self


class TrajectoryPosition(ContractModel):
    camera_id: str
    timestamp_seconds: float = Field(ge=0)
    position_world: list[float]

    @model_validator(mode="after")
    def validate_position(self) -> "TrajectoryPosition":
        if len(self.position_world) != 3 or not _finite(self.position_world):
            raise ValueError("trajectory positions must contain three finite values")
        return self


class TrajectoryRecord(ContractModel):
    derived_from: Literal["cameras"] = "cameras"
    derivation_version: str = Field(min_length=1)
    coordinate_system: str = Field(min_length=1)
    scale_type: ScaleType
    sample_count: int = Field(gt=0)
    positions: list[TrajectoryPosition] = Field(min_length=1)
    orientation_summary: dict[str, Any] | None = None
    sampling_method: str | None = None
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_count(self) -> "TrajectoryRecord":
        if self.sample_count != len(self.positions):
            raise ValueError("trajectory sample_count does not match positions")
        if not finite_json(self.orientation_summary):
            raise ValueError("trajectory summary cannot contain NaN or Infinity")
        return self


class CameraAnalysis(ContractModel):
    schema_version: Literal[SCHEMA_VERSION]
    schema_status: Literal[SCHEMA_STATUS]
    analysis_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    package_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    scene_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    video_id: str | None = Field(default=None, pattern=r"^video_[0-9a-f]{12}$")
    status: SceneValidationStatus
    provider: str = Field(min_length=1)
    model: ModelRecord | None = None
    data_mode: GaussianDataMode
    provenance: ProvenanceRecord
    is_real_inference: bool
    is_user_video: bool
    generated_by_current_system: bool
    generated_from_current_upload: bool
    input_frame_count: int = Field(gt=0)
    input_frames: list[InputFrameRecord] = Field(min_length=1)
    reference_frame_id: str
    source_coordinate_system: SourcePoseConvention
    canonical_coordinate_system: CoordinateSystemSpec
    canonical_pose_field: Literal["world_to_camera_4x4"]
    scale: ScaleSpec
    cameras: list[CameraRecord] = Field(min_length=1)
    trajectory: TrajectoryRecord
    depth_metadata: list[str] | None = None
    point_map_metadata: list[str] | None = None
    confidence: dict[str, float | None] | None = None
    artifacts: list[str] = Field(default_factory=list)
    runtime: RuntimeRecord | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_analysis(self) -> "CameraAnalysis":
        if self.status not in (SceneValidationStatus.SCHEMA_VALID, SceneValidationStatus.CONVENTION_UNVERIFIED):
            raise ValueError("camera-analysis status must describe schema/convention readiness")
        flags = (self.is_real_inference, self.is_user_video, self.generated_by_current_system, self.generated_from_current_upload)
        provenance_flags = (self.provenance.is_real_inference, self.provenance.is_user_video, self.provenance.generated_by_current_system, self.provenance.generated_from_current_upload)
        if flags != provenance_flags or self.data_mode != self.provenance.data_mode or self.provider != self.provenance.provider or self.model != self.provenance.model:
            raise ValueError("camera-analysis truth fields must match provenance")
        if self.video_id != self.provenance.input_binding.video_id:
            raise ValueError("camera-analysis video_id must match input binding")
        if self.input_frame_count != len(self.input_frames) or len(self.cameras) != len(self.input_frames):
            raise ValueError("input frame and camera counts must match")
        frame_ids = [frame.frame_id for frame in self.input_frames]
        frame_indexes = [frame.frame_index for frame in self.input_frames]
        camera_frame_ids = [camera.frame_id for camera in self.cameras]
        camera_indexes = [camera.frame_index for camera in self.cameras]
        if len(set(frame_ids)) != len(frame_ids) or len(set(frame_indexes)) != len(frame_indexes):
            raise ValueError("frame ids and indexes must be unique")
        if frame_ids != camera_frame_ids or frame_indexes != camera_indexes:
            raise ValueError("frames and cameras must have a one-to-one ordered binding")
        timestamps = [frame.timestamp_seconds for frame in self.input_frames]
        if timestamps != sorted(timestamps) or timestamps != [camera.timestamp_seconds for camera in self.cameras]:
            raise ValueError("frame and camera timestamps must match in ascending order")
        if self.reference_frame_id not in frame_ids:
            raise ValueError("reference_frame_id must identify an input frame")
        if self.canonical_pose_field != self.canonical_coordinate_system.canonical_pose_field:
            raise ValueError("canonical pose declarations must match")
        trajectory_ids = [position.camera_id for position in self.trajectory.positions]
        camera_ids = [camera.camera_id for camera in self.cameras]
        if self.trajectory.scale_type != self.scale.scale_type or not set(trajectory_ids).issubset(set(camera_ids)):
            raise ValueError("trajectory must be a derived summary of cameras and scale")
        if trajectory_ids != camera_ids and not self.trajectory.sampling_method:
            raise ValueError("sampled trajectory must record its sampling_method")
        if not finite_json(self.confidence):
            raise ValueError("confidence summary cannot contain NaN or Infinity")
        return self


class AdapterReference(ContractModel):
    adapter_name: str = Field(min_length=1)
    manifest_relative_path: str
    status: SceneValidationStatus

    @model_validator(mode="after")
    def validate_path(self) -> "AdapterReference":
        safe_relative_path(self.manifest_relative_path)
        return self


class ScenePackageManifest(ContractModel):
    schema_version: Literal[SCHEMA_VERSION]
    schema_status: Literal[SCHEMA_STATUS]
    package_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    analysis_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    scene_id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,127}$")
    video_id: str | None = Field(default=None, pattern=r"^video_[0-9a-f]{12}$")
    status: SceneValidationStatus
    data_mode: GaussianDataMode
    provider: str = Field(min_length=1)
    model: ModelRecord | None = None
    provenance: ProvenanceRecord
    coordinate_system: CoordinateSystemSpec
    scale: ScaleSpec
    frames: list[InputFrameRecord] = Field(min_length=1)
    camera_analysis: str
    initial_geometry_artifact_id: str | None = None
    artifacts: list[ArtifactRecord] = Field(min_length=1)
    adapter_outputs: list[AdapterReference] = Field(default_factory=list)
    runtime: RuntimeRecord | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def validate_manifest(self) -> "ScenePackageManifest":
        if self.status not in (SceneValidationStatus.SCHEMA_VALID, SceneValidationStatus.CONVENTION_UNVERIFIED):
            raise ValueError("scene package status must describe schema/convention readiness")
        if self.data_mode != self.provenance.data_mode or self.provider != self.provenance.provider or self.model != self.provenance.model:
            raise ValueError("scene package source fields must match provenance")
        if self.data_mode == GaussianDataMode.USER_VIDEO_REAL and self.video_id is None:
            raise ValueError("user_video_real scene packages require video_id")
        if self.data_mode == GaussianDataMode.PUBLIC_SAMPLE and self.video_id is not None:
            raise ValueError("public samples cannot occupy a user video_id")
        if self.video_id != self.provenance.input_binding.video_id:
            raise ValueError("scene package video_id must match input binding")
        artifact_ids = [artifact.artifact_id for artifact in self.artifacts]
        if len(set(artifact_ids)) != len(artifact_ids):
            raise ValueError("artifact_id values must be unique")
        if self.camera_analysis not in artifact_ids:
            raise ValueError("camera_analysis must reference a declared artifact")
        if self.initial_geometry_artifact_id and self.initial_geometry_artifact_id not in artifact_ids:
            raise ValueError("initial geometry must reference a declared artifact")
        for frame in self.frames:
            matching = [artifact for artifact in self.artifacts if artifact.relative_path == frame.relative_path and artifact.sha256 == frame.sha256]
            if len(matching) != 1:
                raise ValueError("each frame must map to exactly one artifact with the same path and hash")
        if len({frame.frame_id for frame in self.frames}) != len(self.frames) or len({frame.frame_index for frame in self.frames}) != len(self.frames):
            raise ValueError("frame ids and indexes must be unique")
        timestamps = [frame.timestamp_seconds for frame in self.frames]
        if timestamps != sorted(timestamps):
            raise ValueError("frames must be sorted by timestamp_seconds")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at cannot precede created_at")
        return self


class ValidationLayer(ContractModel):
    status: SceneValidationStatus
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SceneValidationReport(ContractModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    scene_id: str | None = None
    data_mode: GaussianDataMode | None = None
    schema_validation: ValidationLayer
    adapter: ValidationLayer
    training: ValidationLayer
