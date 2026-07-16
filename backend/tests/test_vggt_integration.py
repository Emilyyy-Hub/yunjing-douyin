import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app.api.vggt import analyze_video_with_vggt
from app.services import frame_extractor
from app.vision.errors import (
    VggtConfigurationError,
    VggtCudaUnavailableError,
    VggtExecutionError,
    VggtFramesNotFoundError,
)
from app.vision.provider import VggtProvider
from app.vision.vggt_worker import _select_frames


class FakeRunner:
    def run(self, frames_dir: Path) -> dict[str, object]:
        frames = sorted(frames_dir.glob("frame_*.jpg"))
        cameras = [
            {
                "frame": frame.name,
                "extrinsic": [
                    [1.0, 0.0, 0.0, 0.0],
                    [0.0, 1.0, 0.0, 0.0],
                    [0.0, 0.0, 1.0, 0.0],
                ],
                "intrinsic": [
                    [100.0, 0.0, 50.0],
                    [0.0, 100.0, 50.0],
                    [0.0, 0.0, 1.0],
                ],
            }
            for frame in frames
        ]
        return {
            "status": "completed",
            "selected_frames": [frame.name for frame in frames],
            "device": "test-gpu",
            "precision": "float16",
            "image_size": {"height": 518, "width": 518},
            "pose_convention": "OpenCV camera-from-world, x-right y-down z-forward",
            "cameras": cameras,
        }


class VggtProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="yunjing_vggt_test_")
        root = Path(self.temporary.name)
        self.uploads = root / "uploads"
        self.processed = root / "processed"
        self.uploads.mkdir()
        self.processed.mkdir()
        self.video_id = "video_0123456789ab"
        (self.uploads / f"{self.video_id}.mp4").write_bytes(b"test")
        self.path_patch = patch.multiple(
            frame_extractor,
            UPLOAD_DIR=self.uploads,
            PROCESSED_DIR=self.processed,
        )
        self.path_patch.start()
        self.provider_patch = patch("app.vision.provider.PROCESSED_DIR", self.processed)
        self.provider_patch.start()

    def tearDown(self) -> None:
        self.provider_patch.stop()
        self.path_patch.stop()
        self.temporary.cleanup()

    def test_provider_returns_safe_frame_urls_and_camera_matrices(self) -> None:
        frames_dir = self.processed / self.video_id / "frames"
        frames_dir.mkdir(parents=True)
        for index in range(1, 4):
            (frames_dir / f"frame_{index:04d}.jpg").write_bytes(b"jpg")

        result = VggtProvider(runner=FakeRunner()).analyze(self.video_id)

        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["provider"], "vggt")
        self.assertEqual(result["frame_count"], 3)
        self.assertEqual(len(result["cameras"]), 3)
        self.assertTrue(
            all(str(frame).startswith("/processed/") for frame in result["frames"])
        )
        self.assertNotIn(str(self.processed), str(result))

    def test_provider_requires_existing_extracted_frames(self) -> None:
        with self.assertRaises(VggtFramesNotFoundError):
            VggtProvider(runner=FakeRunner()).analyze(self.video_id)

    def test_frame_selection_preserves_first_and_last_frame(self) -> None:
        frames = [Path(f"frame_{index:04d}.jpg") for index in range(1, 14)]
        selected = _select_frames(frames, 8)

        self.assertEqual(len(selected), 8)
        self.assertEqual(selected[0], frames[0])
        self.assertEqual(selected[-1], frames[-1])


class VggtApiTests(unittest.TestCase):
    def test_configuration_error_returns_503(self) -> None:
        with patch("app.api.vggt.VggtProvider") as provider_class:
            provider_class.return_value.analyze.side_effect = VggtConfigurationError(
                "VGGT 独立运行目录不存在。"
            )
            with self.assertRaises(HTTPException) as raised:
                analyze_video_with_vggt("video_0123456789ab")

        self.assertEqual(raised.exception.status_code, 503)

    def test_cuda_unavailable_returns_503(self) -> None:
        with patch("app.api.vggt.VggtProvider") as provider_class:
            provider_class.return_value.analyze.side_effect = (
                VggtCudaUnavailableError("已拒绝 CPU VGGT 推理。")
            )
            with self.assertRaises(HTTPException) as raised:
                analyze_video_with_vggt("video_0123456789ab")

        self.assertEqual(raised.exception.status_code, 503)

    def test_inference_failure_returns_500_not_success(self) -> None:
        with patch("app.api.vggt.VggtProvider") as provider_class:
            provider_class.return_value.analyze.side_effect = VggtExecutionError(
                "VGGT Worker 执行失败。"
            )
            with self.assertRaises(HTTPException) as raised:
                analyze_video_with_vggt("video_0123456789ab")

        self.assertEqual(raised.exception.status_code, 500)

    def test_missing_frames_returns_409(self) -> None:
        with patch("app.api.vggt.VggtProvider") as provider_class:
            provider_class.return_value.analyze.side_effect = VggtFramesNotFoundError(
                "尚未生成抽帧图片。"
            )
            with self.assertRaises(HTTPException) as raised:
                analyze_video_with_vggt("video_0123456789ab")

        self.assertEqual(raised.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
