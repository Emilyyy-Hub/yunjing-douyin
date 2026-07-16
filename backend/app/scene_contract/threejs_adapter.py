"""OpenCV canonical camera to Three.js display-world conversion.

The adapter consumes validated RC1 ``CameraAnalysis`` data. It never mutates
the canonical package and never infers or repairs an unverified convention.
"""

from __future__ import annotations

import math
from typing import Any, Literal

from pydantic import Field, model_validator

from app.scene_contract.schemas import (
    MATRIX_TOLERANCE,
    SCHEMA_VERSION,
    CameraAnalysis,
    ContractModel,
    ConventionStatus,
    ScaleType,
    SceneValidationStatus,
)


CONVERSION_VERSION = "opencv-to-threejs-1.0.0"
SOURCE_COORDINATE_SYSTEM = "opencv_camera_from_world"
TARGET_COORDINATE_SYSTEM = "threejs_display_world_y_up_camera_forward_minus_z"

IDENTITY_4X4 = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]

BASIS_CHANGE_4X4 = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, -1.0, 0.0, 0.0],
    [0.0, 0.0, -1.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]


class CoordinateConversionError(ValueError):
    """Raised when canonical camera input is unsafe to convert."""


class VisualizationNormalizationConfig(ContractModel):
    enabled: bool = False
    center_mode: Literal["bounding_box"] = "bounding_box"
    target_max_extent: float = Field(default=4.0, gt=0)


class NormalizationTransform(ContractModel):
    method: Literal["bounding_box_center_uniform_scale"]
    matrix_4x4: list[list[float]]
    center_xyz: list[float]
    uniform_scale: float = Field(gt=0)
    target_max_extent: float = Field(gt=0)


class ThreeJsCameraPose(ContractModel):
    camera_id: str
    source_frame_id: str
    timestamp_seconds: float = Field(ge=0)
    source_coordinate_system: Literal[SOURCE_COORDINATE_SYSTEM] = SOURCE_COORDINATE_SYSTEM
    target_coordinate_system: Literal[TARGET_COORDINATE_SYSTEM] = TARGET_COORDINATE_SYSTEM
    camera_to_world_threejs_4x4: list[list[float]]
    position_xyz: list[float]
    quaternion_xyzw: list[float]
    forward_xyz: list[float]
    up_xyz: list[float]
    scale_type: ScaleType
    conversion_version: Literal[CONVERSION_VERSION] = CONVERSION_VERSION
    warnings: list[str] = Field(default_factory=list)


class ThreeJsTrajectoryPoint(ContractModel):
    camera_id: str
    source_frame_id: str
    timestamp_seconds: float = Field(ge=0)
    position_xyz: list[float]


class ThreeJsCameraAdapterResult(ContractModel):
    schema_version: Literal[SCHEMA_VERSION] = SCHEMA_VERSION
    conversion_version: Literal[CONVERSION_VERSION] = CONVERSION_VERSION
    source_coordinate_system: Literal[SOURCE_COORDINATE_SYSTEM] = SOURCE_COORDINATE_SYSTEM
    target_coordinate_system: Literal[TARGET_COORDINATE_SYSTEM] = TARGET_COORDINATE_SYSTEM
    scale_type: ScaleType
    cameras: list[ThreeJsCameraPose] = Field(min_length=1)
    trajectory: list[ThreeJsTrajectoryPoint] = Field(min_length=1)
    visualization_trajectory: list[ThreeJsTrajectoryPoint] | None = None
    normalization_transform: NormalizationTransform | None = None
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_counts(self) -> "ThreeJsCameraAdapterResult":
        if len(self.cameras) != len(self.trajectory):
            raise ValueError("camera and trajectory counts must match")
        if self.visualization_trajectory is not None and len(self.visualization_trajectory) != len(self.trajectory):
            raise ValueError("visualization trajectory count must match canonical converted trajectory")
        return self


def _matmul4(left: list[list[float]], right: list[list[float]]) -> list[list[float]]:
    return [
        [sum(left[row][index] * right[index][column] for index in range(4)) for column in range(4)]
        for row in range(4)
    ]


def _invert_rigid(matrix: list[list[float]]) -> list[list[float]]:
    rotation = [row[:3] for row in matrix[:3]]
    translation = [matrix[row][3] for row in range(3)]
    rotation_transpose = [[rotation[column][row] for column in range(3)] for row in range(3)]
    position = [
        -sum(rotation_transpose[row][column] * translation[column] for column in range(3))
        for row in range(3)
    ]
    return [
        [*rotation_transpose[row], position[row]] for row in range(3)
    ] + [[0.0, 0.0, 0.0, 1.0]]


def _rotation_to_quaternion_xyzw(rotation: list[list[float]]) -> list[float]:
    trace = rotation[0][0] + rotation[1][1] + rotation[2][2]
    if trace > 0.0:
        root = math.sqrt(trace + 1.0) * 2.0
        x = (rotation[2][1] - rotation[1][2]) / root
        y = (rotation[0][2] - rotation[2][0]) / root
        z = (rotation[1][0] - rotation[0][1]) / root
        w = 0.25 * root
    elif rotation[0][0] > rotation[1][1] and rotation[0][0] > rotation[2][2]:
        root = math.sqrt(1.0 + rotation[0][0] - rotation[1][1] - rotation[2][2]) * 2.0
        x = 0.25 * root
        y = (rotation[0][1] + rotation[1][0]) / root
        z = (rotation[0][2] + rotation[2][0]) / root
        w = (rotation[2][1] - rotation[1][2]) / root
    elif rotation[1][1] > rotation[2][2]:
        root = math.sqrt(1.0 + rotation[1][1] - rotation[0][0] - rotation[2][2]) * 2.0
        x = (rotation[0][1] + rotation[1][0]) / root
        y = 0.25 * root
        z = (rotation[1][2] + rotation[2][1]) / root
        w = (rotation[0][2] - rotation[2][0]) / root
    else:
        root = math.sqrt(1.0 + rotation[2][2] - rotation[0][0] - rotation[1][1]) * 2.0
        x = (rotation[0][2] + rotation[2][0]) / root
        y = (rotation[1][2] + rotation[2][1]) / root
        z = 0.25 * root
        w = (rotation[1][0] - rotation[0][1]) / root
    quaternion = [x, y, z, w]
    norm = math.sqrt(sum(value * value for value in quaternion))
    quaternion = [value / norm for value in quaternion]
    if quaternion[3] < 0:
        quaternion = [-value for value in quaternion]
    return quaternion


def _transform_direction(rotation: list[list[float]], direction: list[float]) -> list[float]:
    return [sum(rotation[row][column] * direction[column] for column in range(3)) for row in range(3)]


def _validate_analysis(value: CameraAnalysis | dict[str, Any]) -> CameraAnalysis:
    try:
        payload = value.model_dump(mode="python") if isinstance(value, CameraAnalysis) else value
        analysis = CameraAnalysis.model_validate(payload)
    except Exception as error:
        raise CoordinateConversionError(f"schema_invalid: {error}") from error

    if analysis.schema_version != SCHEMA_VERSION:
        raise CoordinateConversionError(f"unsupported_schema_version: {analysis.schema_version}")
    if analysis.status != SceneValidationStatus.SCHEMA_VALID:
        raise CoordinateConversionError(f"schema_not_valid: status={analysis.status.value}")
    convention = analysis.canonical_coordinate_system
    if convention.status != ConventionStatus.VERIFIED:
        raise CoordinateConversionError("convention_unverified: canonical coordinate convention must be verified")
    if analysis.canonical_pose_field != "world_to_camera_4x4" or convention.canonical_pose_field != "world_to_camera_4x4":
        raise CoordinateConversionError("canonical_pose_field_invalid: world_to_camera_4x4 is required")
    return analysis


def _normalization(
    trajectory: list[ThreeJsTrajectoryPoint], config: VisualizationNormalizationConfig
) -> tuple[list[ThreeJsTrajectoryPoint] | None, NormalizationTransform | None]:
    if not config.enabled:
        return None, None

    positions = [point.position_xyz for point in trajectory]
    minimum = [min(position[axis] for position in positions) for axis in range(3)]
    maximum = [max(position[axis] for position in positions) for axis in range(3)]
    center = [(minimum[axis] + maximum[axis]) / 2.0 for axis in range(3)]
    max_extent = max(maximum[axis] - minimum[axis] for axis in range(3))
    scale = config.target_max_extent / max_extent if max_extent > MATRIX_TOLERANCE else 1.0
    matrix = [
        [scale, 0.0, 0.0, -scale * center[0]],
        [0.0, scale, 0.0, -scale * center[1]],
        [0.0, 0.0, scale, -scale * center[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]
    normalized = [
        point.model_copy(
            update={
                "position_xyz": [scale * (point.position_xyz[axis] - center[axis]) for axis in range(3)]
            }
        )
        for point in trajectory
    ]
    transform = NormalizationTransform(
        method="bounding_box_center_uniform_scale",
        matrix_4x4=matrix,
        center_xyz=center,
        uniform_scale=scale,
        target_max_extent=config.target_max_extent,
    )
    return normalized, transform


def convert_camera_analysis_to_threejs(
    value: CameraAnalysis | dict[str, Any],
    normalization: VisualizationNormalizationConfig | None = None,
) -> ThreeJsCameraAdapterResult:
    """Convert validated canonical cameras without modifying the input package."""

    analysis = _validate_analysis(value)
    converted: list[ThreeJsCameraPose] = []
    trajectory: list[ThreeJsTrajectoryPoint] = []

    for camera in analysis.cameras:
        world_to_camera = camera.canonical_pose.world_to_camera_4x4
        camera_to_world_opencv = _invert_rigid(world_to_camera)
        camera_to_world_threejs = _matmul4(
            _matmul4(BASIS_CHANGE_4X4, camera_to_world_opencv), BASIS_CHANGE_4X4
        )
        rotation = [row[:3] for row in camera_to_world_threejs[:3]]
        position = [camera_to_world_threejs[row][3] for row in range(3)]
        pose = ThreeJsCameraPose(
            camera_id=camera.camera_id,
            source_frame_id=camera.frame_id,
            timestamp_seconds=camera.timestamp_seconds,
            camera_to_world_threejs_4x4=camera_to_world_threejs,
            position_xyz=position,
            quaternion_xyzw=_rotation_to_quaternion_xyzw(rotation),
            forward_xyz=_transform_direction(rotation, [0.0, 0.0, -1.0]),
            up_xyz=_transform_direction(rotation, [0.0, 1.0, 0.0]),
            scale_type=analysis.scale.scale_type,
            warnings=list(camera.warnings),
        )
        converted.append(pose)
        trajectory.append(
            ThreeJsTrajectoryPoint(
                camera_id=camera.camera_id,
                source_frame_id=camera.frame_id,
                timestamp_seconds=camera.timestamp_seconds,
                position_xyz=position,
            )
        )

    visualization_trajectory, normalization_transform = _normalization(
        trajectory, normalization or VisualizationNormalizationConfig()
    )
    warnings = list(analysis.scale.warnings)
    if analysis.scale.scale_type != ScaleType.METRIC:
        warnings.append("camera translation is not verified metric distance")

    return ThreeJsCameraAdapterResult(
        scale_type=analysis.scale.scale_type,
        cameras=converted,
        trajectory=trajectory,
        visualization_trajectory=visualization_trajectory,
        normalization_transform=normalization_transform,
        warnings=warnings,
    )
