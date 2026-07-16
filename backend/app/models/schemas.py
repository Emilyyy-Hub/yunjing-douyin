from pydantic import BaseModel


class VideoUploadResponse(BaseModel):
    video_id: str
    duration: float
    preview_url: str


class HealthResponse(BaseModel):
    status: str


class VideoMetadata(BaseModel):
    duration: float
    width: int
    height: int
    fps: float
    codec: str | None = None


class FrameExtractionResponse(BaseModel):
    video_id: str
    status: str
    frame_count: int
    frame_interval: float
    output_directory: str
    frames: list[str]
    video_metadata: VideoMetadata
