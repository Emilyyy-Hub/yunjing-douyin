import json
import re
from pathlib import Path

from pydantic import ValidationError

from app.gaussian.schemas import PublicGaussianSampleManifest


PUBLIC_SAMPLE_ROOT = Path(__file__).resolve().parents[2] / "public-gaussian-samples"
SCENE_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


class PublicSampleNotFoundError(FileNotFoundError):
    pass


class PublicSampleManifestError(ValueError):
    pass


class PublicSampleManifestStore:
    def __init__(self, root: Path | None = None) -> None:
        self.root = (root or PUBLIC_SAMPLE_ROOT).resolve()

    def read(self, scene_id: str) -> PublicGaussianSampleManifest:
        if not SCENE_ID_PATTERN.fullmatch(scene_id):
            raise PublicSampleNotFoundError("公开 Gaussian 样例不存在。")

        manifest_path = (self.root / scene_id / "manifest.json").resolve()
        if self.root not in manifest_path.parents or not manifest_path.is_file():
            raise PublicSampleNotFoundError("公开 Gaussian 样例不存在。")

        try:
            payload = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest = PublicGaussianSampleManifest.model_validate(payload)
        except (OSError, json.JSONDecodeError, ValidationError) as exc:
            raise PublicSampleManifestError("公开 Gaussian 样例 manifest 无效。") from exc

        if manifest.scene_id != scene_id:
            raise PublicSampleManifestError("公开 Gaussian 样例 manifest 的 scene_id 不匹配。")
        return manifest
