import json
from pathlib import Path
from uuid import uuid4

from app.services.frame_extractor import (
    FFmpegNotInstalledError,
    FrameExtractionError,
    _find_binary,
    _run,
)


class BrowserPreviewError(ValueError):
    pass


class BrowserPreviewUnavailableError(RuntimeError):
    pass


def _probe_streams(video_path: Path) -> list[dict[str, str | None]]:
    try:
        ffprobe = _find_binary("ffprobe")
        result = _run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,codec_name,codec_tag_string,pix_fmt",
                "-of",
                "json",
                str(video_path),
            ],
            timeout=30,
        )
    except (FFmpegNotInstalledError, FrameExtractionError) as exc:
        raise BrowserPreviewUnavailableError("视频预览工具不可用。") from exc

    if result.returncode != 0:
        raise BrowserPreviewError("无法读取视频编码信息。")

    try:
        streams = json.loads(result.stdout).get("streams", [])
    except json.JSONDecodeError as exc:
        raise BrowserPreviewError("无法读取视频编码信息。") from exc
    if not any(stream.get("codec_type") == "video" for stream in streams):
        raise BrowserPreviewError("上传文件中没有可用的视频流。")
    return streams


def _is_browser_compatible(streams: list[dict[str, str | None]]) -> bool:
    video = next(stream for stream in streams if stream.get("codec_type") == "video")
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)
    video_compatible = (
        video.get("codec_name") == "h264"
        and video.get("codec_tag_string") == "avc1"
        and video.get("pix_fmt") in {"yuv420p", "yuvj420p"}
    )
    audio_compatible = audio is None or audio.get("codec_name") in {"aac", "mp3"}
    return video_compatible and audio_compatible


def prepare_browser_preview(video_path: Path) -> Path:
    """Return a browser-playable MP4 without changing the analysis source file."""
    streams = _probe_streams(video_path)
    if _is_browser_compatible(streams):
        return video_path

    preview_path = video_path.with_name(f"{video_path.stem}.preview.mp4")
    temporary_path = video_path.with_name(f".{video_path.stem}.preview_{uuid4().hex}.mp4")
    try:
        ffmpeg = _find_binary("ffmpeg")
        result = _run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(video_path),
                "-map",
                "0:v:0",
                "-map",
                "0:a:0?",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "-y",
                str(temporary_path),
            ],
            timeout=120,
        )
        if result.returncode != 0 or not temporary_path.is_file() or temporary_path.stat().st_size <= 0:
            raise BrowserPreviewError("无法生成浏览器兼容的视频预览。")
        temporary_path.replace(preview_path)
    except FFmpegNotInstalledError as exc:
        raise BrowserPreviewUnavailableError("视频预览工具不可用。") from exc
    except FrameExtractionError as exc:
        raise BrowserPreviewError("生成视频预览超时。") from exc
    except OSError as exc:
        raise BrowserPreviewError("无法写入视频预览文件。") from exc
    finally:
        temporary_path.unlink(missing_ok=True)

    return preview_path
