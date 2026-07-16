from pathlib import Path

from app.services.frame_extractor import PROCESSED_DIR, resolve_video_path
from app.vision.errors import VggtFramesNotFoundError
from app.vision.runner import VggtRunner


class VggtProvider:
    def __init__(self, runner: VggtRunner | None = None) -> None:
        self.runner = runner or VggtRunner()

    def analyze(self, video_id: str) -> dict[str, object]:
        resolve_video_path(video_id)
        processed_root = PROCESSED_DIR.resolve()
        frames_dir = (processed_root / video_id / "frames").resolve()
        if processed_root not in frames_dir.parents:
            raise VggtFramesNotFoundError("抽帧目录不存在。")

        frame_files = sorted(frames_dir.glob("frame_*.jpg"))
        if not frames_dir.is_dir() or not frame_files:
            raise VggtFramesNotFoundError(
                "尚未生成抽帧图片，请先调用 extract-frames 接口。"
            )

        result = self.runner.run(frames_dir)
        selected_names = [str(name) for name in result["selected_frames"]]
        frame_urls = [
            f"/processed/{video_id}/frames/{Path(name).name}"
            for name in selected_names
        ]
        return {
            "video_id": video_id,
            "status": "completed",
            "provider": "vggt",
            "model": "VGGT-1B",
            "frame_count": len(frame_urls),
            "frames": frame_urls,
            "device": result["device"],
            "precision": result["precision"],
            "image_size": result["image_size"],
            "pose_convention": result["pose_convention"],
            "cameras": result["cameras"],
        }
