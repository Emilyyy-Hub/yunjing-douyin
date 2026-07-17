import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from uuid import uuid4

from app.services.video_storage import UPLOAD_DIR


BACKEND_DIR = Path(__file__).resolve().parents[2]
PROCESSED_DIR = BACKEND_DIR / "processed"
DEFAULT_FRAME_INTERVAL = 1.0
MAX_FRAMES = 30
MAX_CLIP_FRAMES = 60
VIDEO_ID_PATTERN = re.compile(r"video_[A-Za-z0-9_-]{1,64}")


class VideoIdNotFoundError(ValueError):
    pass


class VideoFileMissingError(FileNotFoundError):
    pass


class FFmpegNotInstalledError(RuntimeError):
    pass


class VideoProbeError(ValueError):
    pass


class FrameExtractionError(RuntimeError):
    pass


def ensure_processed_dir() -> None:
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)


def _find_binary(name: str) -> str:
    environment_name = f"{name.upper()}_BINARY"
    configured = os.environ.get(environment_name)
    candidates = [
        configured,
        shutil.which(name),
        str(BACKEND_DIR / ".ffmpeg" / "bin" / f"{name}.exe"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return str(Path(candidate).resolve())
    raise FFmpegNotInstalledError(
        f"未找到 {name}，请先安装 FFmpeg 并确认 {name} 可执行文件可用。"
    )


def _run(command: list[str], timeout: int) -> subprocess.CompletedProcess[str]:
    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        return subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=creation_flags,
        )
    except FileNotFoundError as exc:
        raise FFmpegNotInstalledError("FFmpeg 可执行文件不可用。") from exc
    except subprocess.TimeoutExpired as exc:
        raise FrameExtractionError("FFmpeg 处理超时。") from exc


def resolve_video_path(video_id: str) -> Path:
    if not VIDEO_ID_PATTERN.fullmatch(video_id):
        raise VideoIdNotFoundError("video_id 不存在。")

    upload_root = UPLOAD_DIR.resolve()
    video_path = (upload_root / f"{video_id}.mp4").resolve()
    if upload_root not in video_path.parents:
        raise VideoIdNotFoundError("video_id 不存在。")
    if not video_path.is_file():
        raise VideoFileMissingError("视频文件不存在。")
    return video_path


def _parse_rate(value: str | None) -> float:
    if not value or value in {"0/0", "N/A"}:
        return 0.0
    try:
        if "/" in value:
            numerator, denominator = value.split("/", maxsplit=1)
            return float(numerator) / float(denominator) if float(denominator) else 0.0
        return float(value)
    except (TypeError, ValueError, ZeroDivisionError):
        return 0.0


def probe_video(video_path: Path) -> dict[str, float | int | str | None]:
    ffprobe = _find_binary("ffprobe")
    result = _run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "format=duration:stream=width,height,avg_frame_rate,r_frame_rate,codec_name,duration",
            "-of",
            "json",
            str(video_path),
        ],
        timeout=30,
    )
    if result.returncode != 0:
        raise VideoProbeError("视频格式无法由 ffprobe 解析。")

    try:
        payload = json.loads(result.stdout)
        stream = payload["streams"][0]
        duration_value = payload.get("format", {}).get("duration") or stream.get("duration")
        duration = float(duration_value)
        width = int(stream["width"])
        height = int(stream["height"])
        fps = _parse_rate(stream.get("avg_frame_rate")) or _parse_rate(stream.get("r_frame_rate"))
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError) as exc:
        raise VideoProbeError("ffprobe 返回的视频信息不完整。") from exc

    if duration <= 0 or width <= 0 or height <= 0 or fps <= 0:
        raise VideoProbeError("ffprobe 返回的视频信息无效。")

    return {
        "duration": round(duration, 3),
        "width": width,
        "height": height,
        "fps": round(fps, 3),
        "codec": stream.get("codec_name"),
    }


def extract_frames(
    video_id: str,
    frame_interval: float = DEFAULT_FRAME_INTERVAL,
) -> dict[str, object]:
    if frame_interval <= 0:
        raise FrameExtractionError("抽帧时间间隔必须大于 0 秒。")

    video_path = resolve_video_path(video_id)
    metadata = probe_video(video_path)
    ffmpeg = _find_binary("ffmpeg")
    ensure_processed_dir()

    video_output_dir = (PROCESSED_DIR / video_id).resolve()
    processed_root = PROCESSED_DIR.resolve()
    if processed_root not in video_output_dir.parents:
        raise VideoIdNotFoundError("video_id 不存在。")

    video_output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = video_output_dir / "frames"
    temporary_dir = video_output_dir / f".frames_{uuid4().hex}"
    temporary_dir.mkdir()

    frame_rate = 1.0 / frame_interval
    output_pattern = temporary_dir / "frame_%04d.jpg"
    try:
        result = _run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(video_path),
                "-vf",
                f"fps={frame_rate:.12g}",
                "-frames:v",
                str(MAX_FRAMES),
                "-q:v",
                "2",
                "-start_number",
                "1",
                "-y",
                str(output_pattern),
            ],
            timeout=120,
        )
        if result.returncode != 0:
            raise FrameExtractionError("FFmpeg 抽帧执行失败。")

        frame_files = sorted(temporary_dir.glob("frame_*.jpg"))
        if not frame_files:
            raise FrameExtractionError("FFmpeg 未生成任何抽帧图片。")
        if len(frame_files) > MAX_FRAMES:
            raise FrameExtractionError("抽帧数量超过最大限制。")

        if frames_dir.exists():
            shutil.rmtree(frames_dir)
        temporary_dir.replace(frames_dir)
    finally:
        if temporary_dir.exists():
            shutil.rmtree(temporary_dir, ignore_errors=True)

    frame_files = sorted(frames_dir.glob("frame_*.jpg"))
    output_url = f"/processed/{video_id}/frames"
    return {
        "video_id": video_id,
        "status": "completed",
        "frame_count": len(frame_files),
        "frame_interval": frame_interval,
        "output_directory": output_url,
        "frames": [f"{output_url}/{frame.name}" for frame in frame_files],
        "video_metadata": metadata,
    }


def extract_clip_frames(
    video_id: str,
    start_time: float,
    end_time: float,
    frame_interval: float,
    output_key: str,
) -> list[Path]:
    """Extract a bounded clip into an isolated processed subdirectory."""
    if start_time < 0 or end_time <= start_time or not 3 <= end_time - start_time <= 10:
        raise FrameExtractionError("练习片段长度必须为 3～10 秒。")
    if frame_interval <= 0:
        raise FrameExtractionError("抽帧时间间隔必须大于 0 秒。")
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", output_key):
        raise FrameExtractionError("抽帧输出标识无效。")

    video_path = resolve_video_path(video_id)
    metadata = probe_video(video_path)
    if end_time > float(metadata["duration"]) + 0.05:
        raise FrameExtractionError("练习片段超出视频时长。")
    ffmpeg = _find_binary("ffmpeg")
    video_output_dir = (PROCESSED_DIR / video_id).resolve()
    processed_root = PROCESSED_DIR.resolve()
    if processed_root not in video_output_dir.parents:
        raise VideoIdNotFoundError("video_id 不存在。")
    video_output_dir.mkdir(parents=True, exist_ok=True)
    frames_dir = video_output_dir / output_key
    temporary_dir = video_output_dir / f".{output_key}_{uuid4().hex}"
    temporary_dir.mkdir()
    output_pattern = temporary_dir / "frame_%04d.jpg"
    maximum = min(MAX_CLIP_FRAMES, int((end_time - start_time) / frame_interval) + 2)
    try:
        result = _run(
            [
                ffmpeg,
                "-v",
                "error",
                "-ss",
                f"{start_time:.6f}",
                "-t",
                f"{end_time - start_time:.6f}",
                "-i",
                str(video_path),
                "-vf",
                f"fps={1.0 / frame_interval:.12g}",
                "-frames:v",
                str(maximum),
                "-q:v",
                "2",
                "-start_number",
                "1",
                "-y",
                str(output_pattern),
            ],
            timeout=120,
        )
        if result.returncode != 0:
            raise FrameExtractionError("FFmpeg 练习片段抽帧执行失败。")
        generated = sorted(temporary_dir.glob("frame_*.jpg"))
        if len(generated) < 2:
            raise FrameExtractionError("练习片段没有生成足够的抽帧图片。")
        if frames_dir.exists():
            shutil.rmtree(frames_dir)
        temporary_dir.replace(frames_dir)
    finally:
        if temporary_dir.exists():
            shutil.rmtree(temporary_dir, ignore_errors=True)
    return sorted(frames_dir.glob("frame_*.jpg"))
