from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.health import router as health_router
from app.api.analyze import router as analyze_router
from app.api.gaussian import router as gaussian_router
from app.api.vggt import router as vggt_router
from app.api.videos import router as videos_router
from app.services.frame_extractor import PROCESSED_DIR, ensure_processed_dir
from app.services.video_storage import UPLOAD_DIR, ensure_upload_dir

ensure_upload_dir()
ensure_processed_dir()

app = FastAPI(title="同款运镜教练 API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://127.0.0.1:5174",
        "http://localhost:5173",
        "http://localhost:5174",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(analyze_router)
app.include_router(videos_router)
app.include_router(vggt_router)
app.include_router(gaussian_router)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
app.mount("/processed", StaticFiles(directory=PROCESSED_DIR), name="processed")
