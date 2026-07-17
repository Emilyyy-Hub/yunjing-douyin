import asyncio
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.services.frame_extractor import FrameExtractionError, _find_binary
from app.services.video_preview import BrowserPreviewError, prepare_browser_preview


class VideoPreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ffmpeg = _find_binary("ffmpeg")
        cls.ffprobe = _find_binary("ffprobe")

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="yunjing_video_preview_")
        self.root = Path(self.temporary.name)
        self.uploads = self.root / "uploads"
        self.uploads.mkdir()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _run_ffmpeg(self, *arguments: str) -> None:
        subprocess.run([self.ffmpeg, "-v", "error", *arguments], check=True)

    def _presentation_timestamps(self, video_path: Path) -> list[float]:
        result = subprocess.run(
            [
                self.ffprobe, "-v", "error", "-select_streams", "v:0", "-show_frames",
                "-show_entries", "frame=best_effort_timestamp_time", "-of", "csv=p=0", str(video_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return [
            float(line.split(",", 1)[0])
            for line in result.stdout.splitlines()
            if line.strip()
        ]

    @staticmethod
    async def _asgi_get(application: FastAPI, path: str, headers: list[tuple[bytes, bytes]] | None = None):
        messages: list[dict] = []
        request_sent = False

        async def receive() -> dict:
            nonlocal request_sent
            if not request_sent:
                request_sent = True
                return {"type": "http.request", "body": b"", "more_body": False}
            return {"type": "http.disconnect"}

        async def send(message: dict) -> None:
            messages.append(message)

        await application(
            {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": path,
                "raw_path": path.encode("ascii"),
                "query_string": b"",
                "root_path": "",
                "headers": headers or [],
                "client": ("127.0.0.1", 50000),
                "server": ("testserver", 80),
            },
            receive,
            send,
        )
        start = next(message for message in messages if message["type"] == "http.response.start")
        body = b"".join(message.get("body", b"") for message in messages if message["type"] == "http.response.body")
        response_headers = {key.lower(): value for key, value in start["headers"]}
        return start["status"], response_headers, body

    def test_standard_h264_preview_is_reused(self) -> None:
        source = self.uploads / "video_h264.mp4"
        self._run_ffmpeg(
            "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10", "-t", "2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-y", str(source),
        )

        result = prepare_browser_preview(source)

        self.assertFalse(result.transcoded)
        self.assertEqual(result.path, source)
        self.assertEqual(result.source.video_codec, "h264")
        self.assertEqual(result.source.frame_count, 20)

    def test_mpeg4_preview_is_h264_and_preserves_all_packets(self) -> None:
        source = self.uploads / "video_packet_check.mp4"
        self._run_ffmpeg(
            "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=12", "-t", "3",
            "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-y", str(source),
        )

        with self.assertLogs("uvicorn.error.video_preview", level="INFO") as captured:
            result = prepare_browser_preview(source)

        self.assertTrue(result.transcoded)
        self.assertEqual(result.path.name, "video_packet_check.preview.mp4")
        self.assertEqual(result.preview.video_codec, "h264")
        self.assertEqual(result.preview.video_codec_tag, "avc1")
        self.assertEqual(result.preview.pixel_format, "yuv420p")
        self.assertEqual(result.source.frame_count, 36)
        self.assertEqual(result.preview.frame_count, result.source.frame_count)
        self.assertTrue(any("video_preview completed" in message for message in captured.output))
        self.assertNotIn(str(self.root), "\n".join(captured.output))

    def test_variable_frame_rate_preview_preserves_packet_count(self) -> None:
        source = self.uploads / "video_vfr.mp4"
        self._run_ffmpeg(
            "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=30", "-t", "3",
            "-vf", "select=not(mod(n\\,3))", "-fps_mode", "vfr",
            "-c:v", "mpeg4", "-pix_fmt", "yuv420p", "-y", str(source),
        )

        result = prepare_browser_preview(source)

        self.assertEqual(result.source.frame_count, 30)
        self.assertEqual(result.preview.frame_count, 30)
        self.assertAlmostEqual(result.preview.duration, result.source.duration, delta=0.25)
        timestamps = self._presentation_timestamps(result.path)
        self.assertEqual(len(timestamps), result.preview.frame_count)
        self.assertTrue(all(current > previous for previous, current in zip(timestamps, timestamps[1:])))

    def test_fragmented_mp4_uses_ffprobe_duration_and_reuses_h264(self) -> None:
        source = self.uploads / "video_fragmented.mp4"
        self._run_ffmpeg(
            "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10", "-t", "3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-movflags", "+frag_keyframe+empty_moov", "-y", str(source),
        )

        result = prepare_browser_preview(source)

        self.assertFalse(result.transcoded)
        self.assertEqual(result.path, source)
        self.assertAlmostEqual(result.source.duration, 3.0, delta=0.1)
        self.assertEqual(result.source.frame_count, 30)

    def test_audio_only_mp4_is_rejected(self) -> None:
        source = self.uploads / "video_audio_only.mp4"
        self._run_ffmpeg(
            "-f", "lavfi", "-i", "sine=frequency=1000:sample_rate=44100", "-t", "1",
            "-c:a", "aac", "-y", str(source),
        )

        with self.assertRaisesRegex(BrowserPreviewError, "没有可用的视频流"):
            prepare_browser_preview(source)

    def test_corrupt_mp4_and_probe_interruption_return_safe_errors(self) -> None:
        corrupt = self.uploads / "video_corrupt.mp4"
        corrupt.write_bytes(b"not a video")

        with self.assertRaises(BrowserPreviewError) as corrupt_error:
            prepare_browser_preview(corrupt)
        self.assertNotIn(str(self.root), str(corrupt_error.exception))

        with patch(
            "app.services.video_preview._run",
            side_effect=FrameExtractionError(f"private interruption at {self.root}"),
        ):
            with self.assertRaisesRegex(BrowserPreviewError, "读取视频编码信息超时") as interrupted:
                prepare_browser_preview(corrupt)
        self.assertNotIn(str(self.root), str(interrupted.exception))

    def test_static_preview_supports_range_content_type_missing_and_traversal(self) -> None:
        preview = self.uploads / "video_range.mp4"
        self._run_ffmpeg(
            "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=10", "-t", "2",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-y", str(preview),
        )
        secret = self.root / "secret.mp4"
        secret.write_bytes(b"must not be served")
        application = FastAPI()
        application.mount("/uploads", StaticFiles(directory=self.uploads), name="uploads")

        status, headers, body = asyncio.run(self._asgi_get(
            application,
            "/uploads/video_range.mp4",
            [(b"range", b"bytes=0-1023")],
        ))
        self.assertEqual(status, 206)
        self.assertEqual(headers[b"content-type"], b"video/mp4")
        self.assertEqual(headers[b"accept-ranges"], b"bytes")
        self.assertTrue(headers[b"content-range"].startswith(b"bytes 0-1023/"))
        self.assertEqual(len(body), 1024)

        missing_status, missing_headers, missing_body = asyncio.run(
            self._asgi_get(application, "/uploads/not-found.mp4")
        )
        self.assertEqual(missing_status, 404)
        self.assertEqual(missing_headers[b"content-type"], b"application/json")
        self.assertNotIn(str(self.root).encode(), missing_body)

        traversal_status, _, traversal_body = asyncio.run(
            self._asgi_get(application, "/uploads/../secret.mp4")
        )
        self.assertEqual(traversal_status, 404)
        self.assertNotIn(b"must not be served", traversal_body)
        self.assertNotIn(str(self.root).encode(), traversal_body)


if __name__ == "__main__":
    unittest.main()
