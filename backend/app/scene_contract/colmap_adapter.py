from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import Field, model_validator

from app.gaussian.schemas import GaussianDataMode
from app.scene_contract.schemas import (
    SCHEMA_STATUS,
    SCHEMA_VERSION,
    ArtifactRecord,
    ContractModel,
    ScenePackageManifest,
    SceneValidationStatus,
    finite_json,
    safe_relative_path,
)


COLMAP_MAPPING_SPEC = {
    "pose": {
        "source": "camera-analysis.json#cameras[*].canonical_pose.world_to_camera_4x4",
        "target": "images.(txt|bin)#cam_from_world",
        "mapping": "R=matrix[0:3,0:3], t=matrix[0:3,3]",
        "conversion": "same world-to-camera rotation; project xyzw is reordered to COLMAP Hamilton QW,QX,QY,QZ",
    },
    "intrinsics": {
        "source": "camera-analysis.json#cameras[*].intrinsics.matrix_3x3",
        "target": "cameras.(txt|bin)#PINHOLE",
        "mapping": "params=[fx,fy,cx,cy], width=image_width, height=image_height",
        "conversion": "apply recorded image scaling before export; no implicit resize",
    },
    "frame": {
        "source": "manifest.json#frames[*]",
        "target": "images.(txt|bin)#name",
        "mapping": "frame filename and timestamp retained; COLMAP ids are deterministic 1-based time order",
        "conversion": "copy/link/rename must be recorded per frame",
    },
    "initial_geometry": {
        "source": "manifest.json#initial_geometry_artifact_id",
        "target": "points3D.(txt|bin)",
        "mapping": "provider-specific geometry conversion with artifact lineage and confidence policy",
        "conversion": "future exporter responsibility; RC1 does not export",
    },
}


GAUSSIAN_TRAINING_REQUIREMENTS = {
    "canonical": (
        "schema_valid", "verified_provenance", "verified_coordinate_convention",
        "user_video_real", "provider-supported initial_geometry",
    ),
    "colmap_adapter": (
        "only when the selected provider requires COLMAP", "adapter_ready",
        "supported PINHOLE cameras", "registered images", "non-empty required points3D",
    ),
    "environment": ("available GaussianProvider", "provider-specific CUDA requirements"),
}


def canonical_source_manifest_sha256(manifest: ScenePackageManifest) -> str:
    """Hash the adapter-independent manifest to avoid adapter self-reference."""
    payload = manifest.model_dump(mode="json")
    payload["adapter_outputs"] = []
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class ColmapFrameMapping(ContractModel):
    frame_index: int = Field(ge=1)
    frame_id: str = Field(min_length=1)
    camera_id: str = Field(min_length=1)
    timestamp_seconds: float = Field(ge=0)
    source_relative_path: str
    adapter_relative_path: str
    mapping_operation: Literal["reuse", "copy", "hardlink", "symlink", "rename"]
    colmap_image_id: int = Field(ge=1)
    colmap_camera_id: int = Field(ge=1)
    image_name: str = Field(min_length=1)

    @model_validator(mode="after")
    def validate_paths(self) -> "ColmapFrameMapping":
        safe_relative_path(self.source_relative_path)
        safe_relative_path(self.adapter_relative_path)
        return self


class ColmapFiles(ContractModel):
    cameras: ArtifactRecord
    images: ArtifactRecord
    points3d: ArtifactRecord | None = None


class ColmapAdapterManifest(ContractModel):
    schema_version: Literal[SCHEMA_VERSION]
    schema_status: Literal[SCHEMA_STATUS]
    adapter_name: Literal["colmap"] = "colmap"
    adapter_version: str = Field(min_length=1)
    package_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    data_mode: GaussianDataMode
    source: Literal["canonical_scene_package"] = "canonical_scene_package"
    source_manifest_relative_path: str
    source_scene_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: SceneValidationStatus
    images_directory: str = Field(min_length=1)
    sparse_directory: str = Field(min_length=1)
    serialization_format: Literal["text", "binary"]
    camera_model: Literal["PINHOLE"] = "PINHOLE"
    files: ColmapFiles
    frame_mappings: list[ColmapFrameMapping] = Field(min_length=1)
    initial_geometry_source_artifact_id: str | None = None
    confidence_filter_policy: dict[str, object] | None = None
    relative_scale_preserved: bool = True
    is_real_adapter_output: bool
    is_user_video: bool
    exporter_run_report_artifact_id: str | None = None
    warnings: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_adapter(self) -> "ColmapAdapterManifest":
        for path in (self.source_manifest_relative_path, self.images_directory, self.sparse_directory):
            safe_relative_path(path)
        if self.status not in (SceneValidationStatus.ADAPTER_READY, SceneValidationStatus.ADAPTER_INCOMPLETE, SceneValidationStatus.COLMAP_INCOMPLETE):
            raise ValueError("COLMAP manifest status must describe adapter readiness")
        if self.data_mode != GaussianDataMode.USER_VIDEO_REAL and self.is_user_video:
            raise ValueError("non-user data cannot be marked as user-video adapter output")
        if self.is_real_adapter_output and not self.exporter_run_report_artifact_id:
            raise ValueError("real adapter output requires an exporter run report")
        if self.status == SceneValidationStatus.ADAPTER_READY and self.files.points3d is None:
            raise ValueError("this COLMAP profile requires points3D before adapter_ready")
        expected_suffix = ".txt" if self.serialization_format == "text" else ".bin"
        for item in (self.files.cameras, self.files.images, self.files.points3d):
            if item is not None and not item.relative_path.endswith(expected_suffix):
                raise ValueError("COLMAP file suffix does not match serialization_format")
        image_ids = [mapping.colmap_image_id for mapping in self.frame_mappings]
        frame_ids = [mapping.frame_id for mapping in self.frame_mappings]
        frame_indexes = [mapping.frame_index for mapping in self.frame_mappings]
        if len(set(image_ids)) != len(image_ids) or image_ids != list(range(1, len(image_ids) + 1)):
            raise ValueError("COLMAP image ids must be unique contiguous 1-based ids")
        if len(set(frame_ids)) != len(frame_ids) or len(set(frame_indexes)) != len(frame_indexes):
            raise ValueError("each scene frame and index may be mapped only once")
        if [mapping.timestamp_seconds for mapping in self.frame_mappings] != sorted(mapping.timestamp_seconds for mapping in self.frame_mappings):
            raise ValueError("COLMAP frame mappings must retain timestamp order")
        if not finite_json(self.confidence_filter_policy):
            raise ValueError("confidence filter policy cannot contain NaN or Infinity")
        return self
