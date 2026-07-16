import json
import os
import subprocess
import tempfile
from pathlib import Path

from app.vision.config import VggtSettings
from app.vision.errors import (
    VggtConfigurationError,
    VggtCudaUnavailableError,
    VggtExecutionError,
)


class VggtRunner:
    def __init__(self, settings: VggtSettings | None = None) -> None:
        self.settings = settings or VggtSettings.from_environment()
        self.worker_path = Path(__file__).with_name("vggt_worker.py")

    def validate_installation(self) -> None:
        if not self.settings.runtime_dir.is_dir():
            raise VggtConfigurationError("VGGT 独立运行目录不存在。")
        if not self.settings.python_executable.is_file():
            raise VggtConfigurationError("VGGT 独立环境 Python 不存在。")
        if not self.settings.weight_path.is_file():
            raise VggtConfigurationError("VGGT 权重文件不存在。")
        if not self.worker_path.is_file():
            raise VggtConfigurationError("VGGT Worker 文件不存在。")

    def check_environment(self) -> dict[str, object]:
        self.validate_installation()
        script = (
            "import json, torch, vggt; "
            "available=torch.cuda.is_available(); "
            "print(json.dumps({'torch_version':torch.__version__,"
            "'torch_cuda_version':torch.version.cuda,"
            "'cuda_available':available,"
            "'cuda_device_count':torch.cuda.device_count(),"
            "'device_name':torch.cuda.get_device_name(0) if available else None}))"
        )
        result = self._run_process(
            [str(self.settings.python_executable), "-c", script], timeout=120
        )
        if result.returncode != 0:
            raise VggtConfigurationError("VGGT 独立环境 import 检查失败。")
        try:
            return json.loads(result.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError) as exc:
            raise VggtConfigurationError("VGGT 环境检查返回了无效结果。") from exc

    def run(self, frames_dir: Path) -> dict[str, object]:
        self.validate_installation()
        output_handle = tempfile.NamedTemporaryFile(
            prefix="yunjing_vggt_", suffix=".json", delete=False
        )
        output_path = Path(output_handle.name)
        output_handle.close()
        try:
            command = [
                str(self.settings.python_executable),
                str(self.worker_path),
                "--frames-dir",
                str(frames_dir),
                "--weights",
                str(self.settings.weight_path),
                "--max-frames",
                str(self.settings.max_frames),
                "--output",
                str(output_path),
            ]
            result = self._run_process(command, timeout=self.settings.timeout_seconds)
            payload = self._read_output(output_path)
            if result.returncode != 0:
                self._raise_worker_error(payload)
            if payload.get("status") != "completed":
                raise VggtExecutionError("VGGT Worker 未返回完成状态。")
            return payload
        finally:
            output_path.unlink(missing_ok=True)

    def _run_process(
        self, command: list[str], timeout: int
    ) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        environment.update(
            {
                "HF_HOME": str(self.settings.cache_dir),
                "HF_HUB_CACHE": str(self.settings.cache_dir / "hub"),
                "PYTHONUTF8": "1",
            }
        )
        creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        try:
            return subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
                timeout=timeout,
                env=environment,
                creationflags=creation_flags,
            )
        except (FileNotFoundError, PermissionError) as exc:
            raise VggtConfigurationError("无法启动 VGGT 独立环境。") from exc
        except subprocess.TimeoutExpired as exc:
            raise VggtExecutionError("VGGT 推理超时。") from exc

    @staticmethod
    def _read_output(output_path: Path) -> dict[str, object]:
        try:
            return json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise VggtExecutionError("VGGT Worker 未返回有效 JSON。") from exc

    @staticmethod
    def _raise_worker_error(payload: dict[str, object]) -> None:
        code = payload.get("error_code")
        message = str(payload.get("message") or "VGGT 推理执行失败。")
        if code == "CUDA_UNAVAILABLE":
            raise VggtCudaUnavailableError(message)
        raise VggtExecutionError(message)
