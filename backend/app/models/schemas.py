from pydantic import BaseModel


class VideoUploadResponse(BaseModel):
    video_id: str
    duration: float
    preview_url: str


class HealthResponse(BaseModel):
    status: str
