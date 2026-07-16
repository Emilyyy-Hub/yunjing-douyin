# 3DGS 工程接入骨架

> RC1 更新：本文后续的 `gaussian-input` 是早期 legacy 边界，现有接口为
> 兼容测试仍保留；它不再定义统一契约。新的权威边界是
> [`SCENE_PACKAGE_CONTRACT.md`](SCENE_PACKAGE_CONTRACT.md) 中的
> `scene-package/manifest.json + camera-analysis.json`，COLMAP 位于独立
> `adapters/colmap/` 层。缺少 COLMAP 时可以 `schema_valid`，但不能
> `adapter_ready` 或 `training_ready`。

## 当前阶段

当前只完成可替换的 3D Gaussian Splatting 工程接口和数据边界：

- 尚未安装 `gsplat` 或其他 3DGS 训练依赖；
- 尚未运行真实 3DGS 训练；
- 尚未生成用户视频的 Gaussian 模型、PLY 或 checkpoint；
- VGGT 官方权重尚未完成真实加载；
- VGGT 真实 GPU 推理尚未完成；
- `camera-analysis.json`、COLMAP 数据和真实 3DGS 输入均不存在；
- 当前 provider 固定为 `unavailable`，不会伪造成功结果。

未来优先评估 `gsplat`，但必须在单独授权后安装和验证。

## 模块结构

```text
backend/app/gaussian/
├─ base.py
├─ schemas.py
├─ input_validator.py
├─ manifest.py
├─ runner.py
└─ providers/
   └─ unavailable_provider.py
```

`GaussianProvider` 统一定义：

- `provider_name`
- `is_available()`
- `check_environment()`
- `validate_input()`
- `prepare_dataset()`
- `train()`
- `get_status()`
- `export_model()`
- `cleanup()`

## 状态与数据模式

状态只允许：

- `input_unavailable`
- `environment_unavailable`
- `ready`
- `training`
- `completed`
- `failed`

`data_mode` 必须是以下值之一且不得为空：

- `mock`
- `public_sample`
- `offline_real_sample`
- `user_video_real`

`mock`、`public_sample` 和 `offline_real_sample` 不得被包装成 `user_video_real`。当前真实用户视频训练路径只接受 `user_video_real`。

## 真实输入目录约定

未来真实输入必须位于：

```text
backend/processed/{video_id}/
├─ camera-analysis.json
└─ gaussian-input/
   ├─ images/
   └─ sparse/0/
      ├─ cameras.bin 或 cameras.txt
      ├─ images.bin 或 images.txt
      └─ points3D.bin 或 points3D.txt
```

`camera-analysis.json` 至少需要包含：

```json
{
  "schema_version": "1.0",
  "video_id": "video_001",
  "source": "vggt",
  "data_mode": "user_video_real",
  "is_real_inference": true,
  "is_user_video": true,
  "cameras": [
    {
      "frame": "frame_0001.jpg",
      "intrinsic": [],
      "extrinsic": []
    }
  ]
}
```

文档中的空矩阵只表示字段位置，不是可用于训练的数据。验证器要求真实相机矩阵非空、图片和相机数量一致，并要求 COLMAP cameras、images 和 points3D 文件存在且非空。

当前仅检查声明式 provenance；未来真实训练前还需要增加输出签名、哈希或任务链路记录，避免手工篡改 `is_real_inference`。

## Manifest

任务清单保存位置：

```text
backend/processed/{video_id}/gaussian-splat/manifest.json
```

字段包括：

- `schema_version`
- `video_id`
- `status`
- `provider`
- `data_mode`
- `source`
- `is_real_training`
- `is_user_video`
- `input_validation`
- `environment`
- `training_config`
- `outputs`
- `warnings`
- `errors`

当前没有真实输入时，manifest 必须为 `input_unavailable`，`is_real_training` 必须为 `false`，outputs 必须为空。Provider 不可用时不得返回 `completed`。

## 恢复真实训练的前置条件

1. 在 NVIDIA CUDA GPU 环境完成 VGGT 官方权重加载与真实推理验收。
2. 生成可验证且属于当前用户视频的相机内外参。
3. 生成非空、可解析的 COLMAP cameras、images 和 points3D 数据。
4. 验证图片数量与相机数量一致。
5. 单独审核并批准 `gsplat` 依赖、CUDA 编译和训练配置。
6. 训练输出继续放在 `backend/processed`，不得进入 Git。

未满足这些条件时，不得启动真实 3DGS 训练。
