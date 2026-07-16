from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import ValidationError

from app.gaussian.schemas import GaussianDataMode
from app.scene_contract.colmap_adapter import ColmapAdapterManifest, canonical_source_manifest_sha256
from app.scene_contract.schemas import (
    CameraAnalysis,
    ConventionStatus,
    ProvenanceStatus,
    ScenePackageManifest,
    SceneValidationReport,
    SceneValidationStatus,
    ValidationLayer,
)
from app.services.frame_extractor import PROCESSED_DIR, VIDEO_ID_PATTERN


class ScenePackageValidator:
    """Validate schema, adapter readiness, and training readiness independently."""

    def __init__(self, processed_root: Path | None = None) -> None:
        self.processed_root = (processed_root or PROCESSED_DIR).resolve()

    def validate(self, video_id: str, provider_requires_colmap: bool = True) -> SceneValidationReport:
        if not VIDEO_ID_PATTERN.fullmatch(video_id):
            return self._invalid("video_id format is invalid")
        video_root = (self.processed_root / video_id).resolve()
        package_root = (video_root / "scene-package").resolve()
        if self.processed_root not in video_root.parents or video_root not in package_root.parents:
            return self._invalid("scene package path escapes the processed root")
        return self.validate_package(package_root, provider_requires_colmap)

    def validate_package(self, package_root: Path, provider_requires_colmap: bool = True) -> SceneValidationReport:
        package_root = package_root.resolve()
        video_root = package_root.parent
        manifest_path = package_root / "manifest.json"
        if not manifest_path.is_file() or manifest_path.stat().st_size == 0:
            return self._invalid("missing non-empty scene-package/manifest.json")
        try:
            manifest = ScenePackageManifest.model_validate_json(manifest_path.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            return self._invalid(f"scene package manifest is invalid: {exc}")

        schema_errors: list[str] = []
        schema_warnings: list[str] = []
        artifacts = {artifact.artifact_id: artifact for artifact in manifest.artifacts}
        for artifact in manifest.artifacts:
            self._validate_artifact(video_root, artifact, schema_errors)

        camera_artifact = artifacts[manifest.camera_analysis]
        camera_path = (video_root / camera_artifact.relative_path).resolve()
        camera_analysis: CameraAnalysis | None = None
        if camera_path.is_file():
            try:
                camera_analysis = CameraAnalysis.model_validate_json(camera_path.read_text(encoding="utf-8"))
            except (OSError, ValidationError) as exc:
                schema_errors.append(f"camera-analysis artifact is invalid: {exc}")
        if camera_analysis:
            expected = (manifest.package_id, manifest.analysis_id, manifest.scene_id, manifest.video_id)
            actual = (camera_analysis.package_id, camera_analysis.analysis_id, camera_analysis.scene_id, camera_analysis.video_id)
            if expected != actual:
                schema_errors.append("camera-analysis package/analysis/scene/video binding does not match manifest")
            if camera_analysis.data_mode != manifest.data_mode or camera_analysis.provenance != manifest.provenance:
                schema_errors.append("camera-analysis provenance does not match manifest")
            if camera_analysis.canonical_coordinate_system != manifest.coordinate_system or camera_analysis.scale != manifest.scale:
                schema_errors.append("camera coordinate system or scale does not match manifest")
            if [frame.model_dump() for frame in camera_analysis.input_frames] != [frame.model_dump() for frame in manifest.frames]:
                schema_errors.append("camera-analysis input frames do not match manifest")
            declared_artifact_ids = set(artifacts)
            if not set(camera_analysis.artifacts).issubset(declared_artifact_ids):
                schema_errors.append("camera-analysis references undeclared artifacts")
            binding = manifest.provenance.input_binding
            if not set(binding.input_artifact_ids).issubset(declared_artifact_ids):
                schema_errors.append("provenance input binding references undeclared artifacts")
            if binding.input_frame_sha256 and binding.input_frame_sha256 != [frame.sha256 for frame in manifest.frames]:
                schema_errors.append("provenance input frame hashes do not match manifest frames")
            if manifest.provenance.run_report_artifact_id and manifest.provenance.run_report_artifact_id not in declared_artifact_ids:
                schema_errors.append("provenance run report artifact is not declared")

        if schema_errors:
            return SceneValidationReport(
                scene_id=manifest.scene_id,
                data_mode=manifest.data_mode,
                schema_validation=ValidationLayer(status=SceneValidationStatus.SCHEMA_INVALID, errors=schema_errors),
                adapter=ValidationLayer(status=SceneValidationStatus.COLMAP_INCOMPLETE),
                training=ValidationLayer(status=SceneValidationStatus.TRAINING_BLOCKED),
            )

        if camera_analysis and camera_analysis.source_coordinate_system.status == ConventionStatus.CONVENTION_UNVERIFIED:
            schema_warnings.append("source pose convention requires real-runtime verification")

        adapter_layer = self._validate_colmap(video_root, manifest) if provider_requires_colmap else ValidationLayer(
            status=SceneValidationStatus.ADAPTER_READY,
            warnings=["selected provider does not require the COLMAP adapter"],
        )
        training_errors: list[str] = []
        if manifest.data_mode != GaussianDataMode.USER_VIDEO_REAL:
            training_status = SceneValidationStatus.TRAINING_BLOCKED
            training_errors.append("only verified user_video_real data may enter the user training path")
        elif manifest.provenance.provenance_status == ProvenanceStatus.UNVERIFIED:
            training_status = SceneValidationStatus.PROVENANCE_UNVERIFIED
            training_errors.append("training requires verified provenance")
        elif manifest.provenance.provenance_status != ProvenanceStatus.VERIFIED:
            training_status = SceneValidationStatus.PROVENANCE_INVALID
            training_errors.append("training requires verified provenance")
        elif camera_analysis and camera_analysis.source_coordinate_system.status != ConventionStatus.VERIFIED:
            training_status = SceneValidationStatus.CONVENTION_UNVERIFIED
            training_errors.append("training requires a verified source pose convention")
        elif adapter_layer.status != SceneValidationStatus.ADAPTER_READY:
            training_status = SceneValidationStatus.TRAINING_BLOCKED
            training_errors.append("the selected provider's adapter input is incomplete")
        elif manifest.initial_geometry_artifact_id is None:
            training_status = SceneValidationStatus.TRAINING_BLOCKED
            training_errors.append("provider-supported initial geometry is required for training")
        else:
            training_status = SceneValidationStatus.TRAINING_READY

        return SceneValidationReport(
            scene_id=manifest.scene_id,
            data_mode=manifest.data_mode,
            schema_validation=ValidationLayer(status=SceneValidationStatus.SCHEMA_VALID, warnings=schema_warnings),
            adapter=adapter_layer,
            training=ValidationLayer(status=training_status, errors=training_errors),
        )

    def _validate_colmap(self, video_root: Path, manifest: ScenePackageManifest) -> ValidationLayer:
        references = [reference for reference in manifest.adapter_outputs if reference.adapter_name == "colmap"]
        if not references:
            return ValidationLayer(status=SceneValidationStatus.COLMAP_INCOMPLETE, errors=["COLMAP adapter manifest is not declared"])
        reference = references[0]
        path = (video_root / reference.manifest_relative_path).resolve()
        if video_root not in path.parents:
            return ValidationLayer(status=SceneValidationStatus.COLMAP_INCOMPLETE, errors=["COLMAP adapter path escapes video root"])
        try:
            adapter = ColmapAdapterManifest.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            return ValidationLayer(status=SceneValidationStatus.COLMAP_INCOMPLETE, errors=[f"COLMAP adapter manifest is invalid: {exc}"])
        errors: list[str] = []
        if (adapter.package_id, adapter.scene_id, adapter.data_mode) != (manifest.package_id, manifest.scene_id, manifest.data_mode):
            errors.append("COLMAP adapter package/scene/data_mode binding does not match")
        if adapter.source_scene_manifest_sha256 != canonical_source_manifest_sha256(manifest):
            errors.append("COLMAP source scene manifest sha256 does not match")
        source_manifest_path = (video_root / adapter.source_manifest_relative_path).resolve()
        if source_manifest_path != (video_root / "scene-package" / "manifest.json").resolve():
            errors.append("COLMAP adapter source must point to the canonical scene manifest")
        if adapter.initial_geometry_source_artifact_id != manifest.initial_geometry_artifact_id:
            errors.append("COLMAP initial geometry lineage does not match")
        frame_ids = [mapping.frame_id for mapping in adapter.frame_mappings]
        frame_indexes = [mapping.frame_index for mapping in adapter.frame_mappings]
        timestamps = [mapping.timestamp_seconds for mapping in adapter.frame_mappings]
        if frame_ids != [frame.frame_id for frame in manifest.frames] or frame_indexes != [frame.frame_index for frame in manifest.frames] or timestamps != [frame.timestamp_seconds for frame in manifest.frames]:
            errors.append("COLMAP frame mappings do not match scene frame order")
        camera_artifact = next(artifact for artifact in manifest.artifacts if artifact.artifact_id == manifest.camera_analysis)
        try:
            camera_analysis = CameraAnalysis.model_validate_json((video_root / camera_artifact.relative_path).read_text(encoding="utf-8"))
            if [mapping.camera_id for mapping in adapter.frame_mappings] != [camera.camera_id for camera in camera_analysis.cameras]:
                errors.append("COLMAP camera mappings do not match camera analysis")
        except (OSError, ValidationError):
            errors.append("camera analysis is unavailable for COLMAP mapping validation")
        for item in (adapter.files.cameras, adapter.files.images, adapter.files.points3d):
            if item is not None:
                self._validate_artifact(video_root, item, errors)
                adapter_parent = (video_root / "adapters" / "colmap").resolve()
                item_path = (video_root / item.relative_path).resolve()
                if adapter_parent not in item_path.parents:
                    errors.append(f"COLMAP artifact {item.artifact_id} escapes the adapter directory")
        images_directory = (video_root / adapter.images_directory).resolve()
        sparse_directory = (video_root / adapter.sparse_directory).resolve()
        if not images_directory.is_dir():
            errors.append("COLMAP images directory is missing")
        if not sparse_directory.is_dir() or (video_root / "adapters" / "colmap").resolve() not in sparse_directory.parents:
            errors.append("COLMAP sparse directory is missing or escapes the adapter directory")
        if errors or adapter.status != SceneValidationStatus.ADAPTER_READY:
            return ValidationLayer(status=SceneValidationStatus.COLMAP_INCOMPLETE, errors=errors)
        return ValidationLayer(status=SceneValidationStatus.ADAPTER_READY)

    @staticmethod
    def _validate_artifact(root: Path, artifact, errors: list[str]) -> None:
        path = (root / artifact.relative_path).resolve()
        if root not in path.parents:
            errors.append(f"artifact {artifact.artifact_id} escapes the allowed root")
            return
        if not path.is_file():
            if artifact.required:
                errors.append(f"required artifact {artifact.artifact_id} is missing")
            return
        content = path.read_bytes()
        if len(content) != artifact.size_bytes:
            errors.append(f"artifact {artifact.artifact_id} size_bytes does not match")
        if hashlib.sha256(content).hexdigest() != artifact.sha256:
            errors.append(f"artifact {artifact.artifact_id} sha256 does not match")

    @staticmethod
    def _invalid(message: str) -> SceneValidationReport:
        return SceneValidationReport(
            schema_validation=ValidationLayer(status=SceneValidationStatus.SCHEMA_INVALID, errors=[message]),
            adapter=ValidationLayer(status=SceneValidationStatus.COLMAP_INCOMPLETE),
            training=ValidationLayer(status=SceneValidationStatus.TRAINING_BLOCKED),
        )
