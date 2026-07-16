import argparse
import json
import sys
from pathlib import Path


def _write_output(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _select_frames(frames: list[Path], maximum: int) -> list[Path]:
    if len(frames) <= maximum:
        return frames
    if maximum == 1:
        return [frames[0]]
    indices = [round(index * (len(frames) - 1) / (maximum - 1)) for index in range(maximum)]
    return [frames[index] for index in indices]


def _run(args: argparse.Namespace) -> dict[str, object]:
    import torch
    from safetensors.torch import load_file
    from vggt.models.vggt import VGGT
    from vggt.utils.load_fn import load_and_preprocess_images
    from vggt.utils.pose_enc import pose_encoding_to_extri_intri

    if not torch.cuda.is_available():
        return {
            "status": "failed",
            "error_code": "CUDA_UNAVAILABLE",
            "message": "当前机器没有可用的 NVIDIA CUDA 设备，已拒绝 CPU VGGT 推理。",
        }

    frames = sorted(args.frames_dir.glob("frame_*.jpg"))
    if not frames:
        return {
            "status": "failed",
            "error_code": "FRAMES_NOT_FOUND",
            "message": "VGGT Worker 未找到输入帧。",
        }
    selected = _select_frames(frames, args.max_frames)
    images = load_and_preprocess_images([str(frame) for frame in selected], mode="pad")
    device = torch.device("cuda")
    capability = torch.cuda.get_device_capability(device)
    dtype = torch.bfloat16 if capability[0] >= 8 else torch.float16

    model = VGGT(
        enable_camera=True,
        enable_point=False,
        enable_depth=False,
        enable_track=False,
    )
    state_dict = load_file(str(args.weights), device="cpu")
    load_result = model.load_state_dict(state_dict, strict=False)
    critical_missing = [
        key
        for key in load_result.missing_keys
        if key.startswith(("aggregator.", "camera_head."))
    ]
    if critical_missing:
        raise RuntimeError("权重与当前 VGGT camera-only 模型不兼容。")
    del state_dict
    model.eval().to(device)
    images = images.to(device)

    with torch.inference_mode():
        with torch.cuda.amp.autocast(dtype=dtype):
            predictions = model(images)
        extrinsics, intrinsics = pose_encoding_to_extri_intri(
            predictions["pose_enc"], images.shape[-2:]
        )

    extrinsics_list = extrinsics[0].float().cpu().tolist()
    intrinsics_list = intrinsics[0].float().cpu().tolist()
    cameras = [
        {
            "frame": frame.name,
            "extrinsic": extrinsic,
            "intrinsic": intrinsic,
        }
        for frame, extrinsic, intrinsic in zip(
            selected, extrinsics_list, intrinsics_list, strict=True
        )
    ]
    return {
        "status": "completed",
        "selected_frames": [frame.name for frame in selected],
        "device": torch.cuda.get_device_name(device),
        "precision": "bfloat16" if dtype == torch.bfloat16 else "float16",
        "image_size": {"height": images.shape[-2], "width": images.shape[-1]},
        "pose_convention": "OpenCV camera-from-world, x-right y-down z-forward",
        "cameras": cameras,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--frames-dir", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--max-frames", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        payload = _run(args)
    except Exception:
        payload = {
            "status": "failed",
            "error_code": "INFERENCE_FAILED",
            "message": "VGGT Worker 执行失败，服务器未返回本机路径或内部异常细节。",
        }
    _write_output(args.output, payload)
    return 0 if payload.get("status") == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
