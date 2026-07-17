from fastapi import APIRouter, File, HTTPException, UploadFile

from app.models.schemas import FrameExtractionResponse, VideoUploadResponse
from app.services.frame_extractor import (
    FFmpegNotInstalledError,
    FrameExtractionError,
    VideoFileMissingError,
    VideoIdNotFoundError,
    VideoProbeError,
    extract_frames,
)
from app.services.video_metadata import VideoMetadataError, read_mp4_duration
from app.services.video_preview import (
    BrowserPreviewError,
    BrowserPreviewUnavailableError,
    prepare_browser_preview,
)
from app.services.video_storage import VideoStorageError, save_uploaded_video

router = APIRouter(prefix="/api", tags=["videos"])


@router.post("/videos", response_model=VideoUploadResponse)
async def upload_video(file: UploadFile = File(...)) -> VideoUploadResponse:
    try:
        video_id, saved_path = await save_uploaded_video(file)
        duration = read_mp4_duration(saved_path)
        preview_path = prepare_browser_preview(saved_path)
    except VideoStorageError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except VideoMetadataError as exc:
        saved_path.unlink(missing_ok=True) if "saved_path" in locals() else None
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except BrowserPreviewUnavailableError as exc:
        saved_path.unlink(missing_ok=True) if "saved_path" in locals() else None
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except BrowserPreviewError as exc:
        saved_path.unlink(missing_ok=True) if "saved_path" in locals() else None
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return VideoUploadResponse(
        video_id=video_id,
        duration=duration,
        preview_url=f"/uploads/{preview_path.name}",
    )


@router.post(
    "/videos/{video_id}/extract-frames",
    response_model=FrameExtractionResponse,
)
def extract_video_frames(video_id: str) -> FrameExtractionResponse:
    try:
        result = extract_frames(video_id)
    except (VideoIdNotFoundError, VideoFileMissingError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except FFmpegNotInstalledError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except VideoProbeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except FrameExtractionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    return FrameExtractionResponse(**result)
