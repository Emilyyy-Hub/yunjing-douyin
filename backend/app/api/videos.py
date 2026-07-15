from fastapi import APIRouter, File, HTTPException, UploadFile

from app.models.schemas import VideoUploadResponse
from app.services.video_metadata import VideoMetadataError, read_mp4_duration
from app.services.video_storage import VideoStorageError, save_uploaded_video

router = APIRouter(prefix="/api", tags=["videos"])


@router.post("/videos", response_model=VideoUploadResponse)
async def upload_video(file: UploadFile = File(...)) -> VideoUploadResponse:
    try:
        video_id, saved_path = await save_uploaded_video(file)
        duration = read_mp4_duration(saved_path)
    except VideoStorageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except VideoMetadataError as exc:
        saved_path.unlink(missing_ok=True) if "saved_path" in locals() else None
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return VideoUploadResponse(
        video_id=video_id,
        duration=duration,
        preview_url=f"/uploads/{saved_path.name}",
    )
