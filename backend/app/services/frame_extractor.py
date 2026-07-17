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
ANALYSIS_ID_PATTERN = re.compile(r"analysis_[0-9a-f]{24}")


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


class VideoClipError(RuntimeError):
    pass


class ProcessingOutputError(RuntimeError):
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


def validate_clip_range(metadata: dict[str, float | int | str | None], start_time: float, end_time: float) -> None:
    duration = end_time - start_time
    if start_time < 0:
        raise VideoClipError("片段开始时间不能小于 0 秒。")
    if end_time <= start_time:
        raise VideoClipError("片段结束时间必须大于开始时间。")
    if duration < 3 or duration > 10:
        raise VideoClipError("分析片段长度必须为 3～10 秒。")
    video_duration = float(metadata["duration"])
    if end_time > video_duration + 0.05:
        raise VideoClipError("所选片段超出视频时长。")


def create_cpu_analysis_clip(
    video_path: Path,
    analysis_id: str,
    start_time: float,
    end_time: float,
    processed_root: Path = PROCESSED_DIR,
) -> tuple[Path, Path]:
    """Create a real clipped MP4 in the existing task artifact boundary."""
    if not ANALYSIS_ID_PATTERN.fullmatch(analysis_id):
        raise ProcessingOutputError("分析任务标识无效。")
    ffmpeg = _find_binary("ffmpeg")
    root = processed_root.resolve()
    task_dir = (root / "tasks" / analysis_id).resolve()
    if root not in task_dir.parents:
        raise ProcessingOutputError("任务输出目录无效。")
    temporary_dir = task_dir / f".preprocessing_{uuid4().hex}"
    try:
        task_dir.mkdir(parents=True, exist_ok=True)
        temporary_dir.mkdir()
    except OSError as exc:
        raise ProcessingOutputError("无法创建视频处理输出目录。") from exc

    clip_path = temporary_dir / "selected_clip.mp4"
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
                "-map",
                "0:v:0",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "20",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "-y",
                str(clip_path),
            ],
            timeout=120,
        )
        if result.returncode != 0 or not clip_path.is_file() or clip_path.stat().st_size <= 0:
            raise VideoClipError("FFmpeg 视频裁剪执行失败。")
    except OSError as exc:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise ProcessingOutputError("无法写入裁剪视频。") from exc
    except Exception:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    return temporary_dir, clip_path


def extract_cpu_analysis_frames(
    clip_path: Path,
    temporary_dir: Path,
    analysis_id: str,
    processed_root: Path = PROCESSED_DIR,
    frame_interval: float = 0.5,
) -> tuple[Path, list[Path]]:
    """Extract first frame plus a bounded sequence, then publish atomically."""
    if frame_interval <= 0:
        raise FrameExtractionError("抽帧时间间隔必须大于 0 秒。")
    try:
        ffmpeg = _find_binary("ffmpeg")
    except FFmpegNotInstalledError:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    frames_dir = temporary_dir / "frames"
    try:
        frames_dir.mkdir()
    except OSError as exc:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise ProcessingOutputError("无法创建抽帧输出目录。") from exc
    output_pattern = frames_dir / "frame_%04d.jpg"
    try:
        result = _run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                str(clip_path),
                "-vf",
                f"fps={1.0 / frame_interval:.12g}",
                "-frames:v",
                str(MAX_CLIP_FRAMES),
                "-q:v",
                "2",
                "-start_number",
                "1",
                "-y",
                str(output_pattern),
            ],
            timeout=120,
        )
        generated = sorted(frames_dir.glob("frame_*.jpg"))
        if result.returncode != 0 or not generated:
            raise FrameExtractionError("FFmpeg 抽帧执行失败。")
        if len(generated) > MAX_CLIP_FRAMES:
            raise FrameExtractionError("抽帧数量超过最大限制。")

        root = processed_root.resolve()
        final_dir = (root / "tasks" / analysis_id / "preprocessing").resolve()
        if root not in final_dir.parents:
            raise ProcessingOutputError("任务输出目录无效。")
        if final_dir.exists():
            shutil.rmtree(final_dir)
        temporary_dir.replace(final_dir)
    except OSError as exc:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise ProcessingOutputError("无法发布视频处理产物。") from exc
    except Exception:
        shutil.rmtree(temporary_dir, ignore_errors=True)
        raise
    published_frames = sorted((final_dir / "frames").glob("frame_*.jpg"))
    return final_dir / "selected_clip.mp4", published_frames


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
