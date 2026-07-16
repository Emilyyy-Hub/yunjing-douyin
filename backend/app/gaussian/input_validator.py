import json
from pathlib import Path

from app.gaussian.schemas import (
    GaussianDataMode,
    GaussianInputSpec,
    GaussianStatus,
    InputValidationResult,
)
from app.services.frame_extractor import PROCESSED_DIR, VIDEO_ID_PATTERN


IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png"}


class GaussianInputValidator:
    def __init__(self, processed_root: Path | None = None) -> None:
        self.processed_root = (processed_root or PROCESSED_DIR).resolve()

    def validate(
        self, video_id: str, requested_mode: GaussianDataMode
    ) -> InputValidationResult:
        errors: list[str] = []
        warnings = [
            "输入来源当前只通过声明字段验证，未来需要增加不可篡改的 provenance。"
        ]
        if not VIDEO_ID_PATTERN.fullmatch(video_id):
            return self._unavailable(
                requested_mode, ["video_id 格式无效。"], warnings
            )

        video_root = (self.processed_root / video_id).resolve()
        if self.processed_root not in video_root.parents:
            return self._unavailable(
                requested_mode, ["3DGS 输入路径越界。"], warnings
            )

        camera_analysis = (video_root / "camera-analysis.json").resolve()
        dataset_root = (video_root / "gaussian-input").resolve()
        images_directory = (dataset_root / "images").resolve()
        sparse_directory = (dataset_root / "sparse" / "0").resolve()
        guarded_paths = (
            camera_analysis,
            dataset_root,
            images_directory,
            sparse_directory,
        )
        if any(video_root not in path.parents for path in guarded_paths):
            return self._unavailable(
                requested_mode, ["3DGS 输入子路径越界。"], warnings
            )

        if not camera_analysis.is_file() or camera_analysis.stat().st_size == 0:
            errors.append("缺少非空 camera-analysis.json。")
            return self._unavailable(requested_mode, errors, warnings)

        try:
            payload = json.loads(camera_analysis.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            errors.append("camera-analysis.json 不是有效 JSON。")
            return self._unavailable(requested_mode, errors, warnings)

        source = payload.get("source")
        raw_mode = payload.get("data_mode")
        is_real_inference = payload.get("is_real_inference") is True
        is_user_video = payload.get("is_user_video") is True
        if not isinstance(source, str) or not source.strip():
            errors.append("camera-analysis.json 缺少非空 source。")
            source = "unavailable"
        else:
            source = source.strip()
        if not isinstance(raw_mode, str) or not raw_mode.strip():
            errors.append("camera-analysis.json 缺少非空 data_mode。")
            actual_mode = requested_mode
        else:
            try:
                actual_mode = GaussianDataMode(raw_mode)
            except ValueError:
                errors.append("camera-analysis.json 的 data_mode 不受支持。")
                actual_mode = requested_mode

        if actual_mode != requested_mode:
            errors.append("camera-analysis.json 的 data_mode 与请求模式不一致。")
        if actual_mode != GaussianDataMode.USER_VIDEO_REAL:
            errors.append("Mock、公开样例或离线样例不能进入用户视频真实训练路径。")
        if source != "vggt":
            errors.append("camera-analysis.json 未声明 source=vggt。")
        if not is_real_inference:
            errors.append("camera-analysis.json 未标记为真实 VGGT 推理。")
        if not is_user_video:
            errors.append("camera-analysis.json 未标记为当前用户视频。")
        if payload.get("video_id") != video_id:
            errors.append("camera-analysis.json 的 video_id 与当前视频不一致。")

        cameras = payload.get("cameras")
        if not isinstance(cameras, list) or not cameras:
            errors.append("camera-analysis.json 缺少 cameras。")
            cameras = []
        else:
            for camera in cameras:
                if not isinstance(camera, dict):
                    errors.append("camera-analysis.json 包含无效 camera。")
                    break
                if not camera.get("intrinsic") or not camera.get("extrinsic"):
                    errors.append("camera 缺少 intrinsic 或 extrinsic。")
                    break

        image_files = (
            sorted(
                path
                for path in images_directory.iterdir()
                if path.is_file()
                and path.suffix.lower() in IMAGE_SUFFIXES
                and path.stat().st_size > 0
            )
            if images_directory.is_dir()
            else []
        )
        if not image_files:
            errors.append("缺少非空 images 目录或图片。")
        if cameras and len(image_files) != len(cameras):
            errors.append("图片数量与相机数量不一致。")

        cameras_file = self._find_colmap_file(sparse_directory, "cameras")
        images_file = self._find_colmap_file(sparse_directory, "images")
        points_file = self._find_colmap_file(sparse_directory, "points3D")
        if cameras_file is None:
            errors.append("缺少非空 COLMAP cameras.bin 或 cameras.txt。")
        if images_file is None:
            errors.append("缺少非空 COLMAP images.bin 或 images.txt。")
        if points_file is None:
            errors.append("缺少非空 COLMAP points3D.bin 或 points3D.txt。")

        if errors:
            return InputValidationResult(
                valid=False,
                status=GaussianStatus.INPUT_UNAVAILABLE,
                source=str(source),
                data_mode=actual_mode,
                is_real_inference=is_real_inference,
                is_user_video=is_user_video,
                image_count=len(image_files),
                camera_count=len(cameras),
                errors=errors,
                warnings=warnings,
            )

        relative = lambda path: path.relative_to(video_root).as_posix()
        input_spec = GaussianInputSpec(
            video_id=video_id,
            images_directory=relative(images_directory),
            camera_analysis_file=relative(camera_analysis),
            camera_intrinsics_source="camera-analysis.json#cameras[*].intrinsic",
            camera_extrinsics_source="camera-analysis.json#cameras[*].extrinsic",
            initial_point_cloud=relative(points_file),
            colmap_directory=relative(sparse_directory),
            image_count=len(image_files),
            camera_count=len(cameras),
            source=str(source),
            data_mode=actual_mode,
            is_real_inference=is_real_inference,
            is_user_video=is_user_video,
        )
        return InputValidationResult(
            valid=True,
            status=GaussianStatus.READY,
            source=str(source),
            data_mode=actual_mode,
            is_real_inference=True,
            is_user_video=True,
            image_count=len(image_files),
            camera_count=len(cameras),
            input_spec=input_spec,
            warnings=warnings,
        )

    def validate_scene_package(self, video_id: str):
        """Validate the RC1 canonical package without changing the legacy API contract."""
        from app.scene_contract.validation import ScenePackageValidator

        return ScenePackageValidator(self.processed_root).validate(video_id)

    @staticmethod
    def _find_colmap_file(directory: Path, stem: str) -> Path | None:
        for suffix in (".bin", ".txt"):
            candidate = directory / f"{stem}{suffix}"
            if candidate.is_file() and candidate.stat().st_size > 0:
                return candidate
        return None

    @staticmethod
    def _unavailable(
        data_mode: GaussianDataMode,
        errors: list[str],
        warnings: list[str],
    ) -> InputValidationResult:
        return InputValidationResult(
            valid=False,
            status=GaussianStatus.INPUT_UNAVAILABLE,
            source="unavailable",
            data_mode=data_mode,
            errors=errors,
            warnings=warnings,
        )
