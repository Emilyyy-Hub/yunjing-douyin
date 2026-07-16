from abc import ABC, abstractmethod
from pathlib import Path

from app.gaussian.schemas import (
    GaussianDataMode,
    GaussianEnvironment,
    GaussianManifest,
    GaussianOperationResult,
    InputValidationResult,
)


class GaussianProvider(ABC):
    @property
    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def check_environment(self) -> GaussianEnvironment:
        raise NotImplementedError

    @abstractmethod
    def validate_input(
        self, video_id: str, data_mode: GaussianDataMode
    ) -> InputValidationResult:
        raise NotImplementedError

    @abstractmethod
    def prepare_dataset(
        self, validation: InputValidationResult
    ) -> GaussianOperationResult:
        raise NotImplementedError

    @abstractmethod
    def train(self, manifest: GaussianManifest) -> GaussianOperationResult:
        raise NotImplementedError

    @abstractmethod
    def get_status(self, video_id: str) -> GaussianOperationResult:
        raise NotImplementedError

    @abstractmethod
    def export_model(
        self, video_id: str, output_directory: Path
    ) -> GaussianOperationResult:
        raise NotImplementedError

    @abstractmethod
    def cleanup(self, video_id: str) -> GaussianOperationResult:
        raise NotImplementedError
