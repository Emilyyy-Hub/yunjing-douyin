from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from app.services.frame_extractor import (
    FFmpegNotInstalledError,
    FrameExtractionError,
    _find_binary,
    _run,
)


logger = logging.getLogger("uvicorn.error.video_preview")
SUPPORTED_MP4_FORMAT_NAMES = {"mov", "mp4", "m4a", "3gp", "3g2", "mj2"}
MAX_DURATION_DRIFT_SECONDS = 0.25


class BrowserPreviewError(ValueError):
    pass


class BrowserPreviewUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True)
class VideoMediaInfo:
    format_name: str
    duration: float
    width: int
    height: int
    fps: float
    frame_count: int | None
    video_stream_index: int
    video_codec: str
    video_codec_tag: str
    pixel_format: str
    audio_stream_index: int | None
    audio_codec: str | None


@dataclass(frozen=True)
class BrowserPreviewResult:
    path: Path
    source: VideoMediaInfo
    preview: VideoMediaInfo
    transcoded: bool


def _parse_fraction(value: object) -> float:
    if not isinstance(value, str) or value in {"", "0/0", "N/A"}:
        return 0.0
    try:
        if "/" in value:
            numerator, denominator = value.split("/", maxsplit=1)
            return float(numerator) / float(denominator) if float(denominator) else 0.0
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def _positive_float(*values: object) -> float:
    for value in values:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            continue
        if math.isfinite(parsed) and parsed > 0:
            return parsed
    return 0.0


def _positive_int(*values: object) -> int | None:
    for value in values:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            continue
        if parsed > 0:
            return parsed
    return None


def _probe_media(video_path: Path) -> VideoMediaInfo:
    try:
        ffprobe = _find_binary("ffprobe")
        result = _run(
            [
                ffprobe,
                "-v",
                "error",
                "-count_packets",
                "-show_entries",
                (
                    "format=format_name,duration:"
                    "stream=index,codec_type,codec_name,codec_tag_string,pix_fmt,width,height,"
                    "avg_frame_rate,r_frame_rate,duration,nb_frames,nb_read_packets:"
                    "stream_disposition=attached_pic"
                ),
                "-of",
                "json",
                str(video_path),
            ],
            timeout=60,
        )
    except FFmpegNotInstalledError as exc:
        raise BrowserPreviewUnavailableError("视频预览工具不可用。") from exc
    except FrameExtractionError as exc:
        raise BrowserPreviewError("读取视频编码信息超时。") from exc

    if result.returncode != 0:
        raise BrowserPreviewError("无法读取视频编码信息。")

    try:
        payload = json.loads(result.stdout)
        streams = payload.get("streams", [])
        format_payload = payload.get("format", {})
    except (AttributeError, json.JSONDecodeError) as exc:
        raise BrowserPreviewError("无法读取视频编码信息。") from exc

    videos = [
        stream for stream in streams
        if stream.get("codec_type") == "video"
        and not bool(stream.get("disposition", {}).get("attached_pic"))
    ]
    if not videos:
        raise BrowserPreviewError("上传文件中没有可用的视频流。")
    video = videos[0]
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), None)

    format_name = str(format_payload.get("format_name") or "").lower()
    if not set(format_name.split(",")) & SUPPORTED_MP4_FORMAT_NAMES:
        raise BrowserPreviewError("上传文件不是受支持的 MP4 容器。")
    duration = _positive_float(format_payload.get("duration"), video.get("duration"))
    width = _positive_int(video.get("width")) or 0
    height = _positive_int(video.get("height")) or 0
    fps = _parse_fraction(video.get("avg_frame_rate")) or _parse_fraction(video.get("r_frame_rate"))
    if duration <= 0 or width <= 0 or height <= 0 or fps <= 0:
        raise BrowserPreviewError("视频元数据不完整或无效。")

    return VideoMediaInfo(
        format_name=format_name,
        duration=round(duration, 6),
        width=width,
        height=height,
        fps=round(fps, 6),
        frame_count=_positive_int(video.get("nb_read_packets"), video.get("nb_frames")),
        video_stream_index=int(video["index"]),
        video_codec=str(video.get("codec_name") or "").lower(),
        video_codec_tag=str(video.get("codec_tag_string") or "").lower(),
        pixel_format=str(video.get("pix_fmt") or "").lower(),
        audio_stream_index=int(audio["index"]) if audio is not None else None,
        audio_codec=str(audio.get("codec_name") or "").lower() if audio is not None else None,
    )


def _is_browser_compatible(info: VideoMediaInfo) -> bool:
    video_compatible = (
        info.video_codec == "h264"
        and info.video_codec_tag == "avc1"
        and info.pixel_format in {"yuv420p", "yuvj420p"}
    )
    audio_compatible = info.audio_codec is None or info.audio_codec in {"aac", "mp3"}
    return video_compatible and audio_compatible


def _validate_preview(source: VideoMediaInfo, preview: VideoMediaInfo) -> None:
    if not _is_browser_compatible(preview):
        raise BrowserPreviewError("生成的视频预览不是浏览器兼容格式。")
    duration_tolerance = max(MAX_DURATION_DRIFT_SECONDS, 2.0 / source.fps)
    if abs(preview.duration - source.duration) > duration_tolerance:
        raise BrowserPreviewError("视频预览时长与上传视频不一致。")
    if (
        source.frame_count is not None
        and preview.frame_count is not None
        and preview.frame_count != source.frame_count
    ):
        raise BrowserPreviewError("视频预览帧数与上传视频不一致。")


def prepare_browser_preview(video_path: Path) -> BrowserPreviewResult:
    """Create a verified browser preview while preserving source frames and timestamps."""
    video_key = video_path.stem
    source = _probe_media(video_path)
    logger.info(
        "video_preview source video_id=%s format=%s codec=%s tag=%s size=%sx%s "
        "duration=%.3f fps=%.3f frames=%s",
        video_key,
        source.format_name,
        source.video_codec,
        source.video_codec_tag,
        source.width,
        source.height,
        source.duration,
        source.fps,
        source.frame_count if source.frame_count is not None else "unknown",
    )
    if _is_browser_compatible(source):
        logger.info("video_preview reused video_id=%s reason=browser_compatible", video_key)
        return BrowserPreviewResult(path=video_path, source=source, preview=source, transcoded=False)

    preview_path = video_path.with_name(f"{video_path.stem}.preview.mp4")
    temporary_path = video_path.with_name(f".{video_path.stem}.preview_{uuid4().hex}.mp4")
    try:
        ffmpeg = _find_binary("ffmpeg")
        command = [
            ffmpeg,
            "-v",
            "error",
            "-fflags",
            "+genpts",
            "-i",
            str(video_path),
            "-map",
            f"0:{source.video_stream_index}",
        ]
        if source.audio_stream_index is not None:
            command.extend(["-map", f"0:{source.audio_stream_index}"])
        command.extend([
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-fps_mode",
            "passthrough",
        ])
        if source.audio_stream_index is not None:
            command.extend(["-c:a", "aac", "-b:a", "128k"])
        command.extend([
            "-avoid_negative_ts",
            "make_zero",
            "-movflags",
            "+faststart",
            "-y",
            str(temporary_path),
        ])
        logger.info("video_preview transcoding video_id=%s target_codec=h264", video_key)
        result = _run(command, timeout=120)
        if result.returncode != 0 or not temporary_path.is_file() or temporary_path.stat().st_size <= 0:
            logger.warning("video_preview transcode_failed video_id=%s return_code=%s", video_key, result.returncode)
            raise BrowserPreviewError("无法生成浏览器兼容的视频预览。")

        preview = _probe_media(temporary_path)
        _validate_preview(source, preview)
        temporary_path.replace(preview_path)
        logger.info(
            "video_preview completed video_id=%s source_frames=%s preview_frames=%s "
            "source_duration=%.3f preview_duration=%.3f",
            video_key,
            source.frame_count if source.frame_count is not None else "unknown",
            preview.frame_count if preview.frame_count is not None else "unknown",
            source.duration,
            preview.duration,
        )
    except FFmpegNotInstalledError as exc:
        raise BrowserPreviewUnavailableError("视频预览工具不可用。") from exc
    except FrameExtractionError as exc:
        raise BrowserPreviewError("生成视频预览超时。") from exc
    except OSError as exc:
        raise BrowserPreviewError("无法写入视频预览文件。") from exc
    finally:
        temporary_path.unlink(missing_ok=True)

    return BrowserPreviewResult(path=preview_path, source=source, preview=preview, transcoded=True)
