from fastapi import APIRouter, HTTPException

from app.gaussian.public_samples import (
    PublicSampleManifestError,
    PublicSampleManifestStore,
    PublicSampleNotFoundError,
)
from app.gaussian.schemas import PublicGaussianSampleManifest


router = APIRouter(prefix="/api/gaussian", tags=["gaussian"])
sample_store = PublicSampleManifestStore()


@router.get(
    "/samples/{scene_id}",
    response_model=PublicGaussianSampleManifest,
)
def get_public_gaussian_sample(scene_id: str) -> PublicGaussianSampleManifest:
    try:
        return sample_store.read(scene_id)
    except PublicSampleNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PublicSampleManifestError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
