import json
import tempfile
import unittest
from pathlib import Path

from app.gaussian.input_validator import GaussianInputValidator
from app.gaussian.manifest import GaussianManifestStore
from app.gaussian.providers.unavailable_provider import UnavailableGaussianProvider
from app.gaussian.runner import GaussianRunner
from app.gaussian.schemas import GaussianDataMode, GaussianStatus


class GaussianScaffoldTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="yunjing_gaussian_test_")
        self.processed_root = Path(self.temporary.name) / "processed"
        self.processed_root.mkdir()
        self.video_id = "video_0123456789ab"
        self.video_root = self.processed_root / self.video_id
        self.video_root.mkdir()
        self.validator = GaussianInputValidator(self.processed_root)
        self.provider = UnavailableGaussianProvider(self.validator)
        self.store = GaussianManifestStore(self.processed_root)
        self.runner = GaussianRunner(self.provider, self.store)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _write_camera_analysis(self, data_mode: str, is_real: bool) -> None:
        payload = {
            "schema_version": "1.0",
            "video_id": self.video_id,
            "source": "vggt",
            "data_mode": data_mode,
            "is_real_inference": is_real,
            "is_user_video": is_real,
            "cameras": [
                {
                    "frame": "frame_0001.jpg",
                    "intrinsic": [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
                    "extrinsic": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]],
                }
            ],
        }
        (self.video_root / "camera-analysis.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    def test_missing_camera_analysis_returns_input_unavailable(self) -> None:
        result = self.validator.validate(
            self.video_id, GaussianDataMode.USER_VIDEO_REAL
        )

        self.assertFalse(result.valid)
        self.assertEqual(result.status, GaussianStatus.INPUT_UNAVAILABLE)
        self.assertTrue(any("camera-analysis.json" in error for error in result.errors))

    def test_mock_camera_data_cannot_enter_real_training_path(self) -> None:
        self._write_camera_analysis(GaussianDataMode.MOCK.value, is_real=False)

        result = self.validator.validate(
            self.video_id, GaussianDataMode.USER_VIDEO_REAL
        )

        self.assertFalse(result.valid)
        self.assertEqual(result.status, GaussianStatus.INPUT_UNAVAILABLE)
        self.assertTrue(any("不能进入" in error for error in result.errors))
        self.assertFalse(result.is_real_inference)

    def test_missing_colmap_files_returns_clear_errors(self) -> None:
        self._write_camera_analysis(
            GaussianDataMode.USER_VIDEO_REAL.value, is_real=True
        )
        images = self.video_root / "gaussian-input" / "images"
        images.mkdir(parents=True)
        (images / "frame_0001.jpg").write_bytes(b"image")

        result = self.validator.validate(
            self.video_id, GaussianDataMode.USER_VIDEO_REAL
        )

        self.assertFalse(result.valid)
        self.assertTrue(any("cameras" in error for error in result.errors))
        self.assertTrue(any("images.bin" in error for error in result.errors))
        self.assertTrue(any("points3D" in error for error in result.errors))

    def test_data_mode_cannot_be_empty(self) -> None:
        with self.assertRaises(ValueError):
            GaussianDataMode("")

    def test_unavailable_provider_never_reports_success(self) -> None:
        manifest = self.runner.build_manifest(self.video_id)
        operation = self.runner.train(manifest)

        self.assertFalse(self.provider.is_available())
        self.assertEqual(manifest.status, GaussianStatus.INPUT_UNAVAILABLE)
        self.assertFalse(manifest.is_real_training)
        self.assertFalse(operation.succeeded)
        self.assertNotEqual(operation.status, GaussianStatus.COMPLETED)

    def test_manifest_contains_required_scaffold_fields(self) -> None:
        manifest = self.runner.build_manifest(self.video_id, persist=True)
        manifest_path = self.store.path_for(self.video_id)
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))

        required = {
            "schema_version",
            "video_id",
            "status",
            "provider",
            "data_mode",
            "source",
            "is_real_training",
            "is_user_video",
            "input_validation",
            "environment",
            "training_config",
            "outputs",
            "warnings",
            "errors",
        }
        self.assertEqual(manifest.status, GaussianStatus.INPUT_UNAVAILABLE)
        self.assertEqual(required, set(payload))
        self.assertFalse(payload["is_real_training"])
        self.assertEqual(payload["outputs"], {
            "model": None,
            "checkpoint": None,
            "point_cloud": None,
        })


if __name__ == "__main__":
    unittest.main()
