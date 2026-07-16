from app.gaussian.base import GaussianProvider
from app.gaussian.manifest import GaussianManifestStore
from app.gaussian.providers.unavailable_provider import UnavailableGaussianProvider
from app.gaussian.schemas import (
    GaussianDataMode,
    GaussianManifest,
    GaussianOperationResult,
    GaussianOutputs,
    GaussianStatus,
    GaussianTrainingConfig,
)


class GaussianRunner:
    def __init__(
        self,
        provider: GaussianProvider | None = None,
        manifest_store: GaussianManifestStore | None = None,
    ) -> None:
        self.provider = provider or UnavailableGaussianProvider()
        self.manifest_store = manifest_store or GaussianManifestStore()

    def build_manifest(
        self,
        video_id: str,
        data_mode: GaussianDataMode = GaussianDataMode.USER_VIDEO_REAL,
        persist: bool = False,
    ) -> GaussianManifest:
        validation = self.provider.validate_input(video_id, data_mode)
        environment = self.provider.check_environment()
        if not validation.valid:
            status = GaussianStatus.INPUT_UNAVAILABLE
        elif not self.provider.is_available() or not environment.available:
            status = GaussianStatus.ENVIRONMENT_UNAVAILABLE
        else:
            status = GaussianStatus.READY

        warnings = [
            "当前只完成 3DGS 工程骨架，未运行真实训练。",
            *validation.warnings,
        ]
        manifest = GaussianManifest(
            schema_version="1.0",
            video_id=video_id,
            status=status,
            provider=self.provider.provider_name,
            data_mode=data_mode,
            source=validation.source,
            is_real_training=False,
            is_user_video=validation.is_user_video,
            input_validation=validation,
            environment=environment,
            training_config=GaussianTrainingConfig(
                enabled=False,
                implementation="not_installed",
            ),
            outputs=GaussianOutputs(),
            warnings=warnings,
            errors=list(validation.errors),
        )
        if persist:
            self.manifest_store.write(manifest)
        return manifest

    def train(self, manifest: GaussianManifest) -> GaussianOperationResult:
        if manifest.status != GaussianStatus.READY:
            return GaussianOperationResult(
                succeeded=False,
                status=manifest.status,
                message="输入或环境未就绪，3DGS 训练未执行。",
            )
        return self.provider.train(manifest)
