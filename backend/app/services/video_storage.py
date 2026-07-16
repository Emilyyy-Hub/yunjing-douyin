from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile


UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads"
MAX_FILE_SIZE = 200 * 1024 * 1024


class VideoStorageError(ValueError):
    pass


def ensure_upload_dir() -> None:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def validate_video_file(file: UploadFile) -> None:
    filename = file.filename or ""
    if not filename.lower().endswith(".mp4"):
        raise VideoStorageError("当前仅支持 MP4 视频文件。")

    if file.content_type and file.content_type not in {"video/mp4", "application/octet-stream"}:
        raise VideoStorageError("当前仅支持 MP4 视频文件。")


async def save_uploaded_video(file: UploadFile) -> tuple[str, Path]:
    validate_video_file(file)
    ensure_upload_dir()

    video_id = f"video_{uuid4().hex[:12]}"
    target = (UPLOAD_DIR / f"{video_id}.mp4").resolve()

    if UPLOAD_DIR.resolve() not in target.parents:
        raise VideoStorageError("视频保存路径无效。")

    total_size = 0
    try:
      with target.open("wb") as output:
          while chunk := await file.read(1024 * 1024):
              total_size += len(chunk)
              if total_size > MAX_FILE_SIZE:
                  raise VideoStorageError("视频文件不能超过 200MB。")
              output.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    finally:
        await file.close()

    if total_size == 0:
        target.unlink(missing_ok=True)
        raise VideoStorageError("上传的视频文件为空。")

    return video_id, target
