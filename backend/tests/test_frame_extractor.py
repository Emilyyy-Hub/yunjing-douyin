import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app.api.videos import extract_video_frames
from app.services import frame_extractor
from app.services.frame_extractor import FFmpegNotInstalledError, FrameExtractionError


class FrameExtractorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ffmpeg = frame_extractor._find_binary("ffmpeg")
        frame_extractor._find_binary("ffprobe")

    def setUp(self) -> None:
        self.temporary_root = Path(tempfile.mkdtemp(prefix="yunjing_frames_test_"))
        self.upload_dir = self.temporary_root / "uploads"
        self.processed_dir = self.temporary_root / "processed"
        self.upload_dir.mkdir()
        self.video_id = "video_0123456789ab"
        self.video_path = self.upload_dir / f"{self.video_id}.mp4"
        subprocess.run(
            [
                self.ffmpeg,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=160x120:rate=10",
                "-t",
                "2.4",
                "-c:v",
                "mpeg4",
                "-pix_fmt",
                "yuv420p",
                "-y",
                str(self.video_path),
            ],
            check=True,
        )
        self.paths = patch.multiple(
            frame_extractor,
            UPLOAD_DIR=self.upload_dir,
            PROCESSED_DIR=self.processed_dir,
        )
        self.paths.start()

    def tearDown(self) -> None:
        self.paths.stop()
        shutil.rmtree(self.temporary_root, ignore_errors=True)

    def test_normal_mp4_generates_frames_and_matching_count(self) -> None:
        result = frame_extractor.extract_frames(self.video_id)
        frames_dir = self.processed_dir / self.video_id / "frames"
        actual_frames = sorted(frames_dir.glob("frame_*.jpg"))

        self.assertGreater(result["frame_count"], 0)
        self.assertLessEqual(result["frame_count"], frame_extractor.MAX_FRAMES)
        self.assertEqual(result["frame_count"], len(actual_frames))
        self.assertEqual(actual_frames[0].name, "frame_0001.jpg")
        self.assertTrue(all(frame.stat().st_size > 0 for frame in actual_frames))
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["frame_interval"], 1.0)
        self.assertEqual(result["video_metadata"]["width"], 160)
        self.assertEqual(result["video_metadata"]["height"], 120)

    def test_missing_video_id_returns_404_without_unhandled_exception(self) -> None:
        with self.assertRaises(HTTPException) as raised:
            extract_video_frames("video_ffffffffffff")

        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(raised.exception.detail, "视频文件不存在。")

    def test_invalid_video_id_returns_404(self) -> None:
        with self.assertRaises(HTTPException) as raised:
            extract_video_frames("../unsafe")

        self.assertEqual(raised.exception.status_code, 404)
        self.assertEqual(raised.exception.detail, "video_id 不存在。")

    def test_ffmpeg_missing_returns_503(self) -> None:
        with patch(
            "app.api.videos.extract_frames",
            side_effect=FFmpegNotInstalledError("未找到 ffmpeg。"),
        ):
            with self.assertRaises(HTTPException) as raised:
                extract_video_frames(self.video_id)

        self.assertEqual(raised.exception.status_code, 503)
        self.assertEqual(raised.exception.detail, "未找到 ffmpeg。")

    def test_unparseable_video_returns_422(self) -> None:
        self.video_path.write_bytes(b"not an mp4")

        with self.assertRaises(HTTPException) as raised:
            extract_video_frames(self.video_id)

        self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(raised.exception.detail, "视频格式无法由 ffprobe 解析。")

    def test_extraction_failure_returns_500(self) -> None:
        with patch(
            "app.api.videos.extract_frames",
            side_effect=FrameExtractionError("FFmpeg 抽帧执行失败。"),
        ):
            with self.assertRaises(HTTPException) as raised:
                extract_video_frames(self.video_id)

        self.assertEqual(raised.exception.status_code, 500)
        self.assertEqual(raised.exception.detail, "FFmpeg 抽帧执行失败。")

    def test_frame_count_is_capped_at_thirty(self) -> None:
        subprocess.run(
            [
                self.ffmpeg,
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=64x64:rate=1",
                "-t",
                "35",
                "-c:v",
                "mpeg4",
                "-pix_fmt",
                "yuv420p",
                "-y",
                str(self.video_path),
            ],
            check=True,
        )

        result = frame_extractor.extract_frames(self.video_id)
        actual_frames = list(
            (self.processed_dir / self.video_id / "frames").glob("frame_*.jpg")
        )

        self.assertEqual(result["frame_count"], 30)
        self.assertEqual(len(actual_frames), 30)

    def test_clip_extraction_respects_time_range_and_isolated_output(self) -> None:
        subprocess.run(
            [
                self.ffmpeg, "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10",
                "-t", "4", "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-y", str(self.video_path),
            ],
            check=True,
        )
        frames = frame_extractor.extract_clip_frames(self.video_id, 0, 4, 0.2, "practice-test")
        self.assertGreaterEqual(len(frames), 19)
        self.assertLessEqual(len(frames), 22)
        self.assertTrue(all(frame.parent.name == "practice-test" for frame in frames))
        self.assertTrue(all(frame.stat().st_size > 0 for frame in frames))


if __name__ == "__main__":
    unittest.main()
