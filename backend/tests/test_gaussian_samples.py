import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app.api import gaussian as gaussian_api
from app.gaussian.public_samples import PublicSampleManifestStore
from app.gaussian.schemas import GaussianDataMode


class PublicGaussianSampleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="yunjing_gaussian_sample_")
        self.root = Path(self.temporary.name)
        self.store = PublicSampleManifestStore(self.root)
        self.store_patch = patch.object(gaussian_api, "sample_store", self.store)
        self.store_patch.start()

    def tearDown(self) -> None:
        self.store_patch.stop()
        self.temporary.cleanup()

    def _write_manifest(self, scene_id: str, **overrides: object) -> None:
        payload: dict[str, object] = {
            "schema_version": "1.0",
            "scene_id": scene_id,
            "status": "completed",
            "provider": "external_public_sample",
            "data_mode": "public_sample",
            "source": "licensed-test-fixture",
            "source_url": "https://example.invalid/source",
            "asset_license": "test-only",
            "redistribution_allowed": False,
            "data_nature": "external_pre_generated_gaussian",
            "format": "ksplat",
            "file_size_bytes": 1,
            "model_url": "https://example.invalid/sample.ksplat",
            "is_real_training": False,
            "is_user_video": False,
            "is_current_upload_result": False,
            "vggt_real_inference_enabled": False,
            "user_video_3dgs_training_enabled": False,
        }
        payload.update(overrides)
        directory = self.root / scene_id
        directory.mkdir()
        (directory / "manifest.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    def test_missing_sample_returns_404(self) -> None:
        with self.assertRaises(HTTPException) as raised:
            gaussian_api.get_public_gaussian_sample("missing")
        self.assertEqual(raised.exception.status_code, 404)

    def test_manifest_without_data_mode_returns_422(self) -> None:
        self._write_manifest("missing-mode")
        path = self.root / "missing-mode" / "manifest.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload.pop("data_mode")
        path.write_text(json.dumps(payload), encoding="utf-8")

        with self.assertRaises(HTTPException) as raised:
            gaussian_api.get_public_gaussian_sample("missing-mode")
        self.assertEqual(raised.exception.status_code, 422)

    def test_public_sample_cannot_claim_user_video(self) -> None:
        self._write_manifest("false-claim", is_user_video=True)

        with self.assertRaises(HTTPException) as raised:
            gaussian_api.get_public_gaussian_sample("false-claim")
        self.assertEqual(raised.exception.status_code, 422)

    def test_valid_public_sample_keeps_truthfulness_flags_false(self) -> None:
        self._write_manifest("licensed-sample")

        manifest = gaussian_api.get_public_gaussian_sample("licensed-sample")

        self.assertEqual(manifest.data_mode, GaussianDataMode.PUBLIC_SAMPLE)
        self.assertFalse(manifest.is_real_training)
        self.assertFalse(manifest.is_user_video)
        self.assertFalse(manifest.is_current_upload_result)
        self.assertFalse(manifest.vggt_real_inference_enabled)
        self.assertFalse(manifest.user_video_3dgs_training_enabled)


if __name__ == "__main__":
    unittest.main()
