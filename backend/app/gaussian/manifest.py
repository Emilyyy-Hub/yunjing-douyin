import json
from pathlib import Path

from app.gaussian.schemas import GaussianManifest
from app.services.frame_extractor import PROCESSED_DIR, VIDEO_ID_PATTERN


class GaussianManifestStore:
    def __init__(self, processed_root: Path | None = None) -> None:
        self.processed_root = (processed_root or PROCESSED_DIR).resolve()

    def path_for(self, video_id: str) -> Path:
        if not VIDEO_ID_PATTERN.fullmatch(video_id):
            raise ValueError("video_id 格式无效。")
        output_directory = (
            self.processed_root / video_id / "gaussian-splat"
        ).resolve()
        if self.processed_root not in output_directory.parents:
            raise ValueError("manifest 路径越界。")
        return output_directory / "manifest.json"

    def write(self, manifest: GaussianManifest) -> Path:
        target = self.path_for(manifest.video_id)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(manifest.model_dump(mode="json"), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(target)
        return target
