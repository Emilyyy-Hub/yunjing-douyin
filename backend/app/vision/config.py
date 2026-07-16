import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_RUNTIME_DIR = Path.home() / ".cache" / "yunjing" / "vggt-runtime"
DEFAULT_WEIGHT_RELATIVE_PATH = Path(
    "weights/facebook--VGGT-1B-noncommercial/model.safetensors"
)


def _read_positive_int(name: str, default: int) -> int:
    raw_value = os.environ.get(name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError:
        return default
    return value if value > 0 else default


@dataclass(frozen=True)
class VggtSettings:
    runtime_dir: Path
    python_executable: Path
    weight_path: Path
    cache_dir: Path
    max_frames: int
    timeout_seconds: int

    @classmethod
    def from_environment(cls) -> "VggtSettings":
        runtime_dir = Path(
            os.environ.get("VGGT_RUNTIME_DIR", str(DEFAULT_RUNTIME_DIR))
        ).expanduser()
        python_default = (
            runtime_dir / ".venv" / "Scripts" / "python.exe"
            if os.name == "nt"
            else runtime_dir / ".venv" / "bin" / "python"
        )
        return cls(
            runtime_dir=runtime_dir,
            python_executable=Path(
                os.environ.get("VGGT_PYTHON", str(python_default))
            ).expanduser(),
            weight_path=Path(
                os.environ.get(
                    "VGGT_WEIGHT_PATH",
                    str(runtime_dir / DEFAULT_WEIGHT_RELATIVE_PATH),
                )
            ).expanduser(),
            cache_dir=Path(
                os.environ.get(
                    "VGGT_CACHE_DIR", str(runtime_dir / "cache" / "huggingface")
                )
            ).expanduser(),
            max_frames=min(_read_positive_int("VGGT_MAX_FRAMES", 8), 16),
            timeout_seconds=_read_positive_int("VGGT_TIMEOUT_SECONDS", 900),
        )
