import copy
import hashlib
import json
import math
import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from app.gaussian.input_validator import GaussianInputValidator
from app.scene_contract.colmap_adapter import (
    COLMAP_MAPPING_SPEC,
    GAUSSIAN_TRAINING_REQUIREMENTS,
    ColmapAdapterManifest,
    canonical_source_manifest_sha256,
)
from app.scene_contract.schemas import (
    SCHEMA_STATUS,
    SCHEMA_VERSION,
    CameraAnalysis,
    CameraRecord,
    ConventionStatus,
    ProvenanceRecord,
    ScenePackageManifest,
    SceneValidationStatus,
    RuntimeRecord,
    ModelRecord,
)
from app.scene_contract.validation import ScenePackageValidator


NOW = "2026-01-01T00:00:00Z"
IDENTITY4 = [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]
COORDINATES = {
    "name": "opencv_camera_from_world", "handedness": "right_handed",
    "x_axis_direction": "right", "y_axis_direction": "down", "z_axis_direction": "forward",
    "camera_forward_axis": "+z", "camera_up_axis": "-y", "pose_direction": "world_to_camera",
    "matrix_layout": "row_major", "vector_convention": "column_vector",
    "quaternion_order": "xyzw_scalar_last", "quaternion_semantics": "world_to_camera_rotation",
    "canonical_pose_field": "world_to_camera_4x4", "numeric_tolerance": 1e-5,
    "status": "verified", "source_reference": "official_vggt_pose_and_rotation_sources",
}
SOURCE_COORDINATES = {
    "status": "verified", "source_pose_semantics": "OpenCV camera-from-world [R|t]",
    "source_transform_direction": "world_to_camera", "source_coordinate_system": "OpenCV camera coordinates",
    "source_handedness": "right_handed", "source_x_axis_direction": "right",
    "source_y_axis_direction": "down", "source_z_axis_direction": "forward",
    "source_camera_forward_axis": "+z", "source_camera_up_axis": "-y",
    "source_matrix_layout": "row_major JSON rows", "source_vector_convention": "column_vector",
    "source_translation_semantics": "camera_from_world t in x_camera=R*x_world+t",
    "source_translation_scale": "relative", "source_translation_unit": None,
    "verification_sources": ["official pose_enc.py", "official rotation.py", "official np_to_pycolmap.py"],
    "warnings": ["real GPU output and world gauge remain unvalidated"],
}
SCALE = {
    "scale_type": "relative", "unit": None, "scale_factor": None, "scale_reference": None,
    "normalization_method": None, "metric_verified": False, "metric_calibration_artifact_id": None,
    "warnings": ["synthetic fixture has no metric scale"],
}


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def artifact(artifact_id: str, artifact_type: str, path: str, content: bytes, source_stage: str = "synthetic_test_fixture") -> dict:
    return {
        "artifact_id": artifact_id, "artifact_type": artifact_type, "relative_path": path,
        "media_type": "application/x.synthetic-test-fixture", "format": Path(path).suffix.lstrip(".") or "fixture",
        "shape": None, "dtype": None, "size_bytes": len(content), "sha256": digest(content), "required": True,
        "generated_by": "scene-contract-tests", "source_stage": source_stage,
        "source_provider": "synthetic_test_fixture", "provenance_status": "not_applicable",
        "created_at": NOW, "source_artifact_ids": [], "metadata": {}, "warnings": ["synthetic test fixture only"],
    }


def provenance() -> dict:
    return {
        "provenance_status": "not_applicable", "source": "synthetic_test_fixture",
        "provider": "synthetic_test_fixture", "data_mode": "mock", "is_real_inference": False,
        "is_real_training": None, "is_user_video": False, "generated_by_current_system": False,
        "generated_from_current_upload": False, "model": None,
        "input_binding": {"task_id": None, "upload_id": None, "video_id": None, "input_artifact_ids": [], "input_frame_sha256": []},
        "run_report_artifact_id": None,
    }


def frame_payload(frame_hash: str) -> dict:
    return {
        "frame_index": 1, "frame_id": "frame_0001", "frame_filename": "frame_0001.jpg",
        "relative_path": "frames/frame_0001.jpg", "timestamp_seconds": 0.0,
        "image_width": 100, "image_height": 80, "sha256": frame_hash,
        "source_stage": "ffmpeg_frame_extraction", "selected_for_inference": True,
        "warnings": ["synthetic bytes are not a production image"],
    }


def camera_record() -> dict:
    return {
        "frame_index": 1, "camera_id": "camera_0001", "frame_id": "frame_0001",
        "frame_filename": "frame_0001.jpg", "timestamp_seconds": 0.0,
        "image_width": 100, "image_height": 80,
        "intrinsics": {
            "matrix_3x3": [[100.0, 0.0, 50.0], [0.0, 100.0, 40.0], [0.0, 0.0, 1.0]],
            "fx": 100.0, "fy": 100.0, "cx": 50.0, "cy": 40.0, "skew": 0.0,
            "image_width": 100, "image_height": 80, "calibration_source": "synthetic_test_fixture",
            "resized_from": None, "scaling_applied": None, "authoritative_field": "matrix_3x3",
        },
        "canonical_pose": {"world_to_camera_4x4": copy.deepcopy(IDENTITY4), "authoritative": True},
        "derived_pose": {
            "camera_to_world_4x4": copy.deepcopy(IDENTITY4), "position_world": [0.0, 0.0, 0.0],
            "quaternion_xyzw": [0.0, 0.0, 0.0, 1.0], "derived_from": "world_to_camera_4x4",
        },
        "confidence": 1.0, "warnings": [],
    }


def camera_payload(frame_hash: str) -> dict:
    source = provenance()
    return {
        "schema_version": SCHEMA_VERSION, "schema_status": SCHEMA_STATUS,
        "analysis_id": "analysis_fixture", "package_id": "package_fixture", "scene_id": "scene_fixture",
        "video_id": None, "status": "schema_valid", "provider": "synthetic_test_fixture", "model": None,
        "data_mode": "mock", "provenance": source, "is_real_inference": False, "is_user_video": False,
        "generated_by_current_system": False, "generated_from_current_upload": False,
        "input_frame_count": 1, "input_frames": [frame_payload(frame_hash)], "reference_frame_id": "frame_0001",
        "source_coordinate_system": copy.deepcopy(SOURCE_COORDINATES),
        "canonical_coordinate_system": copy.deepcopy(COORDINATES), "canonical_pose_field": "world_to_camera_4x4",
        "scale": copy.deepcopy(SCALE), "cameras": [camera_record()],
        "trajectory": {
            "derived_from": "cameras", "derivation_version": "rc1-test", "coordinate_system": "opencv_camera_from_world",
            "scale_type": "relative", "sample_count": 1,
            "positions": [{"camera_id": "camera_0001", "timestamp_seconds": 0.0, "position_world": [0.0, 0.0, 0.0]}],
            "orientation_summary": None, "sampling_method": None, "warnings": [],
        },
        "depth_metadata": None, "point_map_metadata": None, "confidence": {"mean": 1.0},
        "artifacts": ["frame_0001_artifact", "camera_analysis_artifact"], "runtime": None,
        "warnings": ["synthetic test fixture only"], "errors": [],
    }


class PackageBuilder:
    def __init__(self, package_root: Path) -> None:
        self.package_root = package_root
        self.video_root = package_root.parent
        package_root.mkdir(parents=True)
        (self.video_root / "frames").mkdir()
        self.frame = b"synthetic-frame-bytes-not-a-production-image"
        self.frame_hash = digest(self.frame)
        (self.video_root / "frames" / "frame_0001.jpg").write_bytes(self.frame)
        self.camera_payload = camera_payload(self.frame_hash)
        self.camera = json.dumps(self.camera_payload, sort_keys=True).encode("utf-8")
        (package_root / "camera-analysis.json").write_bytes(self.camera)
        self.payload = {
            "schema_version": SCHEMA_VERSION, "schema_status": SCHEMA_STATUS,
            "package_id": "package_fixture", "analysis_id": "analysis_fixture", "scene_id": "scene_fixture",
            "video_id": None, "status": "schema_valid", "data_mode": "mock", "provider": "synthetic_test_fixture",
            "model": None, "provenance": provenance(), "coordinate_system": copy.deepcopy(COORDINATES),
            "scale": copy.deepcopy(SCALE), "frames": [frame_payload(self.frame_hash)],
            "camera_analysis": "camera_analysis_artifact", "initial_geometry_artifact_id": None,
            "artifacts": [
                artifact("frame_0001_artifact", "input.frame", "frames/frame_0001.jpg", self.frame),
                artifact("camera_analysis_artifact", "canonical.camera_analysis", "scene-package/camera-analysis.json", self.camera),
            ],
            "adapter_outputs": [], "runtime": None, "warnings": ["synthetic test fixture only"], "errors": [],
            "created_at": NOW, "updated_at": NOW,
        }

    def rewrite_camera(self) -> None:
        self.camera = json.dumps(self.camera_payload, sort_keys=True).encode("utf-8")
        (self.package_root / "camera-analysis.json").write_bytes(self.camera)
        self.payload["artifacts"][1] = artifact("camera_analysis_artifact", "canonical.camera_analysis", "scene-package/camera-analysis.json", self.camera)

    def write(self) -> ScenePackageManifest:
        manifest = ScenePackageManifest.model_validate(self.payload)
        (self.package_root / "manifest.json").write_text(manifest.model_dump_json(indent=2), encoding="utf-8")
        return manifest

    def add_complete_colmap_adapter(self) -> None:
        geometry = b"synthetic-initial-geometry-fixture"
        geometry_path = self.package_root / "geometry" / "initial.fixture"
        geometry_path.parent.mkdir(exist_ok=True)
        geometry_path.write_bytes(geometry)
        self.payload["initial_geometry_artifact_id"] = "initial_geometry_artifact"
        self.payload["artifacts"].append(artifact("initial_geometry_artifact", "canonical.initial_geometry", "scene-package/geometry/initial.fixture", geometry))
        core = ScenePackageManifest.model_validate(self.payload)
        adapter_root = self.video_root / "adapters" / "colmap"
        sparse = adapter_root / "sparse" / "0"
        sparse.mkdir(parents=True)
        contents = {
            "cameras": ("cameras.txt", b"# synthetic_adapter_fixture cameras\n"),
            "images": ("images.txt", b"# synthetic_adapter_fixture images\n"),
            "points3d": ("points3D.txt", b"# synthetic_adapter_fixture points3D\n"),
        }
        file_records = {}
        for key, (filename, content) in contents.items():
            path = sparse / filename
            path.write_bytes(content)
            file_records[key] = artifact(f"colmap_{key}", f"adapter.colmap.{key}", f"adapters/colmap/sparse/0/{filename}", content, "synthetic_adapter_fixture")
        adapter_payload = {
            "schema_version": SCHEMA_VERSION, "schema_status": SCHEMA_STATUS, "adapter_name": "colmap",
            "adapter_version": "rc1-spec-only", "package_id": "package_fixture", "scene_id": "scene_fixture",
            "data_mode": "mock", "source": "canonical_scene_package",
            "source_manifest_relative_path": "scene-package/manifest.json",
            "source_scene_manifest_sha256": canonical_source_manifest_sha256(core), "status": "adapter_ready",
            "images_directory": "frames", "sparse_directory": "adapters/colmap/sparse/0",
            "serialization_format": "text", "camera_model": "PINHOLE", "files": file_records,
            "frame_mappings": [{
                "frame_index": 1, "frame_id": "frame_0001", "camera_id": "camera_0001", "timestamp_seconds": 0.0,
                "source_relative_path": "frames/frame_0001.jpg", "adapter_relative_path": "frames/frame_0001.jpg",
                "mapping_operation": "reuse", "colmap_image_id": 1, "colmap_camera_id": 1, "image_name": "frame_0001.jpg",
            }],
            "initial_geometry_source_artifact_id": "initial_geometry_artifact", "confidence_filter_policy": None,
            "relative_scale_preserved": True, "is_real_adapter_output": False, "is_user_video": False,
            "exporter_run_report_artifact_id": None, "warnings": ["synthetic adapter fixture only"], "errors": [],
        }
        adapter = ColmapAdapterManifest.model_validate(adapter_payload)
        (adapter_root / "adapter-manifest.json").write_text(adapter.model_dump_json(indent=2), encoding="utf-8")
        self.payload["adapter_outputs"] = [{
            "adapter_name": "colmap", "manifest_relative_path": "adapters/colmap/adapter-manifest.json", "status": "adapter_ready",
        }]


class SceneContractTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="yunjing_scene_contract_")
        self.root = Path(self.temporary.name) / "video-fixture" / "scene-package"
        self.builder = PackageBuilder(self.root)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def report(self):
        return ScenePackageValidator().validate_package(self.root)

    def test_minimal_rc1_schema_parses(self) -> None:
        manifest = self.builder.write()
        self.assertEqual((manifest.schema_version, manifest.schema_status), ("1.0.0-rc1", "release_candidate"))

    def test_missing_or_unsupported_version_and_status_fail(self) -> None:
        for key, value in (("schema_version", None), ("schema_version", "1.0.0"), ("schema_status", "stable")):
            payload = copy.deepcopy(self.builder.payload)
            if value is None:
                payload.pop(key)
            else:
                payload[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValidationError):
                ScenePackageManifest.model_validate(payload)

    def test_missing_data_mode_and_unknown_field_fail(self) -> None:
        payload = copy.deepcopy(self.builder.payload); payload.pop("data_mode")
        with self.assertRaises(ValidationError): ScenePackageManifest.model_validate(payload)
        payload = copy.deepcopy(self.builder.payload); payload["unversioned_future_field"] = True
        with self.assertRaises(ValidationError): ScenePackageManifest.model_validate(payload)

    def test_valid_package_is_schema_valid_colmap_incomplete_training_blocked(self) -> None:
        self.builder.write(); report = self.report()
        self.assertEqual(report.schema_validation.status, SceneValidationStatus.SCHEMA_VALID)
        self.assertEqual(report.adapter.status, SceneValidationStatus.COLMAP_INCOMPLETE)
        self.assertEqual(report.training.status, SceneValidationStatus.TRAINING_BLOCKED)

    def test_complete_synthetic_adapter_is_ready_but_mock_never_training_ready(self) -> None:
        self.builder.add_complete_colmap_adapter(); self.builder.write(); report = self.report()
        self.assertEqual(report.adapter.status, SceneValidationStatus.ADAPTER_READY)
        self.assertEqual(report.training.status, SceneValidationStatus.TRAINING_BLOCKED)

    def test_provider_without_colmap_does_not_require_adapter(self) -> None:
        self.builder.write(); report = ScenePackageValidator().validate_package(self.root, provider_requires_colmap=False)
        self.assertEqual(report.adapter.status, SceneValidationStatus.ADAPTER_READY)
        self.assertEqual(report.training.status, SceneValidationStatus.TRAINING_BLOCKED)

    def test_missing_manifest_is_schema_invalid(self) -> None:
        self.assertEqual(self.report().schema_validation.status, SceneValidationStatus.SCHEMA_INVALID)

    def test_artifact_hash_and_size_mismatch_fail(self) -> None:
        self.builder.write(); (self.root.parent / "frames" / "frame_0001.jpg").write_bytes(b"tampered")
        report = self.report(); self.assertEqual(report.schema_validation.status, SceneValidationStatus.SCHEMA_INVALID)
        self.assertTrue(any("sha256" in error or "size_bytes" in error for error in report.schema_validation.errors))

    def test_invalid_sha256_format_fails(self) -> None:
        payload = copy.deepcopy(self.builder.payload); payload["artifacts"][0]["sha256"] = "bad"
        with self.assertRaises(ValidationError): ScenePackageManifest.model_validate(payload)

    def test_absolute_parent_and_backslash_paths_fail(self) -> None:
        for path in ("/absolute/secret.bin", "../secret.bin", "frames\\frame.jpg"):
            payload = copy.deepcopy(self.builder.payload); payload["artifacts"][0]["relative_path"] = path
            with self.subTest(path=path), self.assertRaises(ValidationError): ScenePackageManifest.model_validate(payload)

    def test_public_sample_cannot_claim_user_identity_or_video_id(self) -> None:
        payload = provenance(); payload.update({"data_mode": "public_sample", "is_user_video": True, "generated_from_current_upload": True})
        with self.assertRaises(ValidationError): ProvenanceRecord.model_validate(payload)
        manifest = copy.deepcopy(self.builder.payload); manifest["data_mode"] = "public_sample"; manifest["provenance"]["data_mode"] = "public_sample"; manifest["video_id"] = "video_0123456789ab"
        with self.assertRaises(ValidationError): ScenePackageManifest.model_validate(manifest)

    def test_mock_cannot_claim_real_inference(self) -> None:
        payload = provenance(); payload["is_real_inference"] = True
        with self.assertRaises(ValidationError): ProvenanceRecord.model_validate(payload)

    def test_user_video_real_requires_binding_run_model_and_hash_evidence(self) -> None:
        payload = provenance(); payload.update({
            "data_mode": "user_video_real", "provenance_status": "verified", "is_real_inference": True,
            "is_user_video": True, "generated_by_current_system": True, "generated_from_current_upload": True,
        })
        with self.assertRaises(ValidationError): ProvenanceRecord.model_validate(payload)

    def test_unverified_user_video_provenance_returns_explicit_state(self) -> None:
        video_id = "video_0123456789ab"
        realish = provenance()
        realish.update({
            "data_mode": "user_video_real", "provenance_status": "unverified", "is_real_inference": True,
            "is_user_video": True, "generated_by_current_system": True, "generated_from_current_upload": True,
        })
        realish["input_binding"]["video_id"] = video_id
        self.builder.payload.update({"video_id": video_id, "data_mode": "user_video_real", "provenance": realish})
        self.builder.camera_payload.update({
            "video_id": video_id, "data_mode": "user_video_real", "provenance": copy.deepcopy(realish),
            "is_real_inference": True, "is_user_video": True,
            "generated_by_current_system": True, "generated_from_current_upload": True,
        })
        self.builder.rewrite_camera(); self.builder.write()
        report = ScenePackageValidator().validate_package(self.root, provider_requires_colmap=False)
        self.assertEqual(report.schema_validation.status, SceneValidationStatus.SCHEMA_VALID)
        self.assertEqual(report.training.status, SceneValidationStatus.PROVENANCE_UNVERIFIED)

    def test_validation_failure_never_falls_back_to_mock_success(self) -> None:
        self.builder.write()
        (self.root.parent / "frames" / "frame_0001.jpg").write_bytes(b"tampered")
        report = self.report()
        self.assertEqual(report.schema_validation.status, SceneValidationStatus.SCHEMA_INVALID)
        self.assertNotEqual(report.training.status, SceneValidationStatus.TRAINING_READY)

    def test_nonfinite_artifact_and_confidence_metadata_fail(self) -> None:
        payload = copy.deepcopy(self.builder.payload); payload["artifacts"][0]["metadata"] = {"mean": math.nan}
        with self.assertRaises(ValidationError): ScenePackageManifest.model_validate(payload)
        payload = camera_payload(self.builder.frame_hash); payload["confidence"] = {"mean": math.inf}
        with self.assertRaises(ValidationError): CameraAnalysis.model_validate(payload)

    def test_pose_authority_quaternion_order_and_semantics_are_not_optional(self) -> None:
        for key in ("canonical_pose_field", "quaternion_order", "quaternion_semantics"):
            payload = copy.deepcopy(COORDINATES); payload.pop(key)
            manifest = copy.deepcopy(self.builder.payload); manifest["coordinate_system"] = payload
            with self.subTest(key=key), self.assertRaises(ValidationError): ScenePackageManifest.model_validate(manifest)

    def test_derived_pose_cannot_be_declared_inside_canonical_pose(self) -> None:
        payload = camera_record()
        payload["canonical_pose"]["camera_to_world_4x4"] = copy.deepcopy(IDENTITY4)
        with self.assertRaises(ValidationError):
            CameraRecord.model_validate(payload)

    def test_trajectory_cannot_override_camera_pose(self) -> None:
        payload = camera_payload(self.builder.frame_hash)
        payload["trajectory"]["positions"][0]["world_to_camera_4x4"] = copy.deepcopy(IDENTITY4)
        with self.assertRaises(ValidationError):
            CameraAnalysis.model_validate(payload)

    def test_processed_root_escape_video_id_is_rejected(self) -> None:
        processed = Path(self.temporary.name) / "processed"
        processed.mkdir()
        report = ScenePackageValidator(processed).validate("../outside")
        self.assertEqual(report.schema_validation.status, SceneValidationStatus.SCHEMA_INVALID)

    def test_runtime_and_checkpoint_cannot_expose_local_absolute_paths(self) -> None:
        with self.assertRaises(ValidationError):
            RuntimeRecord.model_validate({"runtime_name": "fixture", "command": ["/local/python"]})
        with self.assertRaises(ValidationError):
            ModelRecord.model_validate({"model_id": "fixture", "checkpoint_source": "/local/weights.bin"})

    def test_camera_artifact_links_must_resolve_to_manifest(self) -> None:
        self.builder.camera_payload["artifacts"].append("undeclared_artifact")
        self.builder.rewrite_camera(); self.builder.write(); report = self.report()
        self.assertEqual(report.schema_validation.status, SceneValidationStatus.SCHEMA_INVALID)

    def test_sampled_trajectory_requires_sampling_method(self) -> None:
        payload = camera_payload(self.builder.frame_hash)
        second_frame = copy.deepcopy(payload["input_frames"][0])
        second_frame.update({"frame_index": 2, "frame_id": "frame_0002", "frame_filename": "frame_0002.jpg", "relative_path": "frames/frame_0002.jpg", "timestamp_seconds": 1.0})
        second_camera = copy.deepcopy(payload["cameras"][0])
        second_camera.update({"frame_index": 2, "camera_id": "camera_0002", "frame_id": "frame_0002", "frame_filename": "frame_0002.jpg", "timestamp_seconds": 1.0})
        payload["input_frame_count"] = 2
        payload["input_frames"].append(second_frame)
        payload["cameras"].append(second_camera)
        with self.assertRaises(ValidationError): CameraAnalysis.model_validate(payload)

    def test_unverified_source_convention_is_schema_valid_but_training_blocked(self) -> None:
        self.builder.camera_payload["source_coordinate_system"]["status"] = ConventionStatus.CONVENTION_UNVERIFIED.value
        self.builder.camera_payload["status"] = SceneValidationStatus.CONVENTION_UNVERIFIED.value
        self.builder.rewrite_camera(); self.builder.write(); report = self.report()
        self.assertEqual(report.schema_validation.status, SceneValidationStatus.SCHEMA_VALID)
        self.assertTrue(report.schema_validation.warnings)
        self.assertNotEqual(report.training.status, SceneValidationStatus.TRAINING_READY)

    def test_intrinsics_dimension_and_derived_value_fail(self) -> None:
        for mutation in ("shape", "fx"):
            payload = camera_payload(self.builder.frame_hash)
            if mutation == "shape": payload["cameras"][0]["intrinsics"]["matrix_3x3"] = [[1, 0], [0, 1]]
            else: payload["cameras"][0]["intrinsics"]["fx"] = 101.0
            with self.subTest(mutation=mutation), self.assertRaises(ValidationError): CameraAnalysis.model_validate(payload)

    def test_pose_dimension_bottom_row_nan_and_infinity_fail(self) -> None:
        for mutation in ("shape", "bottom", "nan", "inf"):
            payload = camera_record()
            matrix = payload["canonical_pose"]["world_to_camera_4x4"]
            if mutation == "shape": payload["canonical_pose"]["world_to_camera_4x4"] = matrix[:3]
            elif mutation == "bottom": matrix[3] = [0, 0, 1, 0]
            elif mutation == "nan": matrix[0][0] = math.nan
            else: matrix[0][0] = math.inf
            with self.subTest(mutation=mutation), self.assertRaises(ValidationError): CameraRecord.model_validate(payload)

    def test_inverse_nonorthogonal_reflection_position_and_quaternion_fail(self) -> None:
        for mutation in ("inverse", "nonorthogonal", "reflection", "position", "quaternion", "not_normalized"):
            payload = camera_record()
            if mutation == "inverse": payload["derived_pose"]["camera_to_world_4x4"][0][3] = 1
            elif mutation == "nonorthogonal": payload["canonical_pose"]["world_to_camera_4x4"][0][0] = 2
            elif mutation == "reflection":
                payload["canonical_pose"]["world_to_camera_4x4"][0][0] = -1; payload["derived_pose"]["camera_to_world_4x4"][0][0] = -1
            elif mutation == "position": payload["derived_pose"]["position_world"][0] = 1
            elif mutation == "quaternion": payload["derived_pose"]["quaternion_xyzw"] = [1, 0, 0, 0]
            else: payload["derived_pose"]["quaternion_xyzw"] = [0, 0, 0, 2]
            with self.subTest(mutation=mutation), self.assertRaises(ValidationError): CameraRecord.model_validate(payload)

    def test_known_translation_and_z_rotation_round_trip(self) -> None:
        payload = camera_record()
        payload["canonical_pose"]["world_to_camera_4x4"][0][3] = 1
        payload["derived_pose"]["camera_to_world_4x4"][0][3] = -1
        payload["derived_pose"]["position_world"] = [-1, 0, 0]
        CameraRecord.model_validate(payload)
        payload = camera_record(); rotation = [[0, -1, 0], [1, 0, 0], [0, 0, 1]]; inverse = [[0, 1, 0], [-1, 0, 0], [0, 0, 1]]
        for row in range(3):
            payload["canonical_pose"]["world_to_camera_4x4"][row][:3] = rotation[row]
            payload["derived_pose"]["camera_to_world_4x4"][row][:3] = inverse[row]
        half = math.sqrt(0.5); payload["derived_pose"]["quaternion_xyzw"] = [0, 0, half, half]
        CameraRecord.model_validate(payload)

    def test_frame_camera_count_id_index_timestamp_and_dimensions_are_enforced(self) -> None:
        mutations = ("count", "frame_id", "index", "timestamp", "dimensions")
        for mutation in mutations:
            payload = camera_payload(self.builder.frame_hash)
            if mutation == "count": payload["input_frame_count"] = 2
            elif mutation == "frame_id": payload["cameras"][0]["frame_id"] = "frame_other"
            elif mutation == "index": payload["cameras"][0]["frame_index"] = 2
            elif mutation == "timestamp": payload["cameras"][0]["timestamp_seconds"] = 1
            else: payload["cameras"][0]["image_width"] = 101
            with self.subTest(mutation=mutation), self.assertRaises(ValidationError): CameraAnalysis.model_validate(payload)

    def test_negative_timestamp_and_invalid_image_size_fail(self) -> None:
        for key, value in (("timestamp_seconds", -1), ("image_width", 0), ("image_height", -1)):
            payload = copy.deepcopy(self.builder.payload); payload["frames"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValidationError): ScenePackageManifest.model_validate(payload)

    def test_duplicate_frame_ids_and_indexes_fail(self) -> None:
        payload = copy.deepcopy(self.builder.payload); second = copy.deepcopy(payload["frames"][0]); second["relative_path"] = "frames/frame_0002.jpg"; second["frame_filename"] = "frame_0002.jpg"; payload["frames"].append(second)
        with self.assertRaises(ValidationError): ScenePackageManifest.model_validate(payload)

    def test_metric_and_normalized_scales_require_evidence(self) -> None:
        for scale in (
            {"scale_type": "metric", "unit": "meter", "scale_factor": 1, "scale_reference": None, "normalization_method": None, "metric_verified": False, "metric_calibration_artifact_id": None, "warnings": []},
            {"scale_type": "normalized", "unit": None, "scale_factor": 1, "scale_reference": None, "normalization_method": None, "metric_verified": False, "metric_calibration_artifact_id": None, "warnings": []},
        ):
            payload = copy.deepcopy(self.builder.payload); payload["scale"] = scale
            with self.assertRaises(ValidationError): ScenePackageManifest.model_validate(payload)

    def test_adapter_digest_ids_format_and_file_containment_are_validated(self) -> None:
        self.builder.add_complete_colmap_adapter(); self.builder.write()
        adapter_path = self.root.parent / "adapters" / "colmap" / "adapter-manifest.json"
        original = adapter_path.read_text(encoding="utf-8")
        for mutation in ("digest", "id", "format", "escape"):
            payload = json.loads(original)
            if mutation == "digest": payload["source_scene_manifest_sha256"] = "f" * 64
            elif mutation == "id": payload["frame_mappings"][0]["colmap_image_id"] = 2
            elif mutation == "format": payload["serialization_format"] = "binary"
            else: payload["files"]["cameras"]["relative_path"] = "scene-package/cameras.txt"
            adapter_path.write_text(json.dumps(payload), encoding="utf-8")
            report = self.report()
            self.assertEqual(report.adapter.status, SceneValidationStatus.COLMAP_INCOMPLETE, mutation)
            adapter_path.write_text(original, encoding="utf-8")

    def test_colmap_mapping_and_training_requirement_layers_are_explicit(self) -> None:
        self.assertIn("world_to_camera_4x4", COLMAP_MAPPING_SPEC["pose"]["source"])
        self.assertIn("fx,fy,cx,cy", COLMAP_MAPPING_SPEC["intrinsics"]["mapping"])
        self.assertEqual(set(GAUSSIAN_TRAINING_REQUIREMENTS), {"canonical", "colmap_adapter", "environment"})

    def test_existing_gaussian_validator_exposes_rc1_without_replacing_legacy(self) -> None:
        processed = Path(self.temporary.name) / "processed"; package = processed / "video_0123456789ab" / "scene-package"; package.mkdir(parents=True)
        report = GaussianInputValidator(processed).validate_scene_package("video_0123456789ab")
        self.assertEqual(report.schema_validation.status, SceneValidationStatus.SCHEMA_INVALID)


if __name__ == "__main__":
    unittest.main()
