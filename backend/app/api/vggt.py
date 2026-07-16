from fastapi import APIRouter, HTTPException

from app.models.schemas import VggtAnalysisResponse
from app.services.frame_extractor import VideoFileMissingError, VideoIdNotFoundError
from app.vision.errors import (
    VggtConfigurationError,
    VggtCudaUnavailableError,
    VggtExecutionError,
    VggtFramesNotFoundError,
)
from app.vision.provider import VggtProvider


router = APIRouter(prefix="/api", tags=["vggt"])


@router.post(
    "/videos/{video_id}/vggt/analyze",
    response_model=VggtAnalysisResponse,
)
def analyze_video_with_vggt(video_id: str) -> VggtAnalysisResponse:
    try:
        result = VggtProvider().analyze(video_id)
    except (VideoIdNotFoundError, VideoFileMissingError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except VggtFramesNotFoundError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (VggtConfigurationError, VggtCudaUnavailableError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except VggtExecutionError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    return VggtAnalysisResponse(**result)
