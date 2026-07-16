# VGGT → Canonical Scene Package → 3DGS Adapter 数据契约 RC1

## 1. 状态与边界

- `schema_version`: `1.0.0-rc1`
- `schema_status`: `release_candidate`
- 本版本是候选冻结，不是 `stable`。
- 本轮没有运行 VGGT、COLMAP 或 3DGS，没有生成生产相机、点云或训练产物。
- 只有合法公开样例、真实离线 VGGT 输出或真实 GPU 推理完成字段验证后，才可发布 `1.0.0 / stable`。

破坏性字段调整必须提升 `schema_version` 并提供迁移；RC1 之后只允许追加向后兼容的可选字段或修复明确的语义错误。Viewer manifest、Gaussian 训练任务 manifest 和本契约是三个独立边界，不得互相冒充。

## 2. 三层架构

```text
Canonical Scene Package (统一事实层)
  manifest.json
  camera-analysis.json
  depth/ point-maps/ confidence/ geometry/   # 可选 Artifact
  artifacts + provenance
            |
            v
Adapter Output (实现专用层)
  adapters/colmap/adapter-manifest.json
  adapters/colmap/sparse/0/{cameras,images,points3D}.{txt|bin}
            |
            v
Gaussian Output (训练结果层)
  Gaussian task manifest / checkpoint / model
```

Canonical Scene Package 不等于 COLMAP，不等于 Gaussian 输出。COLMAP 文件缺失时，一个包仍可能 `schema_valid`，但只能是 `colmap_incomplete` 和 `training_blocked`。

## 3. 推荐目录

用户任务只允许位于：

```text
backend/processed/{video_id}/
├─ frames/                              # 复用 FFmpeg 输出，不无意义复制
├─ scene-package/
│  ├─ manifest.json
│  ├─ camera-analysis.json
│  ├─ depth/ point-maps/ confidence/
│  └─ geometry/
├─ adapters/colmap/
│  ├─ adapter-manifest.json
│  └─ sparse/0/
└─ gaussian-splat/                      # 独立 Gaussian 输出层
```

公开样例不得占用 `video_id` 或写入用户任务目录。所有 manifest 中的路径均为当前受控 processed video 根目录下的 POSIX 相对路径，禁止绝对路径、`..` 和反斜杠路径。

## 4. 权威相机语义

RC1 采用方案 A：`world_to_camera_4x4` 是唯一权威位姿。

| 项目 | RC1 约定 |
| --- | --- |
| 变换方向 | `world_to_camera` / camera-from-world |
| 数学含义 | `x_camera = R * x_world + t` |
| 向量约定 | 列向量 |
| JSON 矩阵布局 | row-major 行数组 |
| 齐次矩阵最后一行 | `[0, 0, 0, 1]` |
| 相机坐标手性 | 右手系 |
| 相机 x/y/z | 右 / 下 / 前 |
| 前向与上向 | `+Z` / `-Y` |
| 四元数顺序 | `[x, y, z, w]`，scalar-last |
| 四元数含义 | `world_to_camera` 的旋转 |
| 相机位置 | `camera_to_world_4x4[0:3, 3]` |

`camera_to_world_4x4`、`position_world`、`quaternion_xyzw` 都是派生表示，必须与权威矩阵在 `1e-5` 容差内一致。旋转块必须有限、正交且行列式为 `+1`；两个 4×4 矩阵必须互逆；四元数必须归一化。

依据：Meta 官方 VGGT `pose_encoding_to_extri_intri` 将输出定义为 OpenCV `camera-from-world` `[R|t]`；官方 `rotation.py` 明确使用 XYZW scalar-last；官方 `np_to_pycolmap.py` 将同一 `R,t` 直接构造为 `pycolmap.Rigid3d(..., cam_from_world=...)`。来源：

- https://github.com/facebookresearch/vggt/blob/main/vggt/utils/pose_enc.py
- https://github.com/facebookresearch/vggt/blob/main/vggt/utils/rotation.py
- https://github.com/facebookresearch/vggt/blob/main/vggt/dependency/np_to_pycolmap.py

尚未在本机真实 GPU 输出上核验世界坐标 gauge、尺度与运行时数据一致性。因此真实数据在完成证据闭环前必须标记 `convention_unverified`，不能进入 `training_ready`。坐标转换误用的主要风险是方向取反、行/列向量混淆、四元数顺序错误以及把相对平移当成米制。

## 5. 内参与尺度

内参权威字段是 3×3 `matrix_3x3`，派生字段为 `fx/fy/cx/cy`。像素原点为左上角；宽高是产生该内参时图像的真实像素尺寸。适配到 COLMAP `PINHOLE` 时参数顺序固定为 `[fx, fy, cx, cy]`。

`scale_type` 只能是：

- `relative`: 相对尺度，`unit` 必须为空；
- `unknown`: 尚未核验尺度，不能声明物理单位；
- `normalized`: 必须记录 `normalization_method`；
- `metric`: 必须声明 `unit=meter`、`scale_factor`，并引用不可变的标定 Artifact。

VGGT 平移默认不得宣传为米制或厘米级结果。没有外部标定证据时，3DGS 只能消费内部一致的相对尺度。

## 6. 核心对象

### ScenePackageManifest

至少包含：版本/状态、`package_id / analysis_id / scene_id`、可选 `video_id`、`data_mode / provider / model`、创建和更新时间、可空 runtime、Provenance、坐标约定、尺度、时间有序的 frames、`camera_analysis` Artifact 引用、可选初始几何、Artifact 清单、Adapter 输出引用、warnings 与 errors。Mock/不适用场景必须使用 `null`，不得虚构模型、checkpoint、提交、GPU 或 runtime。

### CameraAnalysis

至少包含：版本/状态与 package/analysis/scene/video 绑定、provider/model/data_mode/provenance、真实性标识、input frame 清单和 reference frame、source/canonical 两套约定描述、尺度、逐帧 CameraRecord、派生 trajectory、depth/point-map/confidence Artifact 引用、可空 runtime、warnings 与 errors。每个 input frame 记录 index/id/filename/相对路径/时间戳/尺寸/SHA-256/source stage/是否送入推理；CameraRecord 与其一一对应，并包含同样的帧绑定、权威内参矩阵、唯一权威位姿、派生位姿和可选置信度。

### ArtifactRecord

每个资源至少包含：稳定 `artifact_id`、`artifact_type`、安全相对路径、media type、format、可空 shape/dtype、精确 size、required、小写 64 位 SHA-256、generated-by/source-stage/source-provider/provenance-status、创建时间、上游 artifact ids、可空 metadata 和 warnings。大型 depth、point map、point cloud 与 confidence 数组只能作为外部 Artifact；JSON 只放有限数值元数据，禁止 NaN/Infinity。

校验器读取文件字节重新计算 SHA-256。运行报告、模型版本、权重 SHA-256、输入帧 SHA-256 和任务绑定是 `user_video_real` 的必要证据，而不是可选说明文字。

## 7. 数据模式与 Provenance

复用现有模式：`mock / public_sample / offline_real_sample / user_video_real`。

- `mock`: 永远不能声明真实推理或进入用户真实训练路径。
- `public_sample`: 不得拥有用户 `video_id`，不得声明属于用户或当前上传。
- `offline_real_sample`: 可用于契约/算法离线验证，但不得冒充当前上传结果。
- `user_video_real`: 必须同时满足真实推理、用户视频绑定、当前上传绑定、verified provenance、输入 Artifact、模型名/修订、权重 SHA-256 和运行报告。

仅有 `source="vggt"` 或若干布尔字段不足以证明真实来源。来源不完整、哈希不匹配或模式矛盾必须失败，不能静默降级成成功。

## 8. COLMAP Adapter 映射

Adapter manifest 只描述转换结果，不改变统一契约：

- `world_to_camera_4x4` → COLMAP `Image.cam_from_world` 的 `R,t`，不做轴翻转；
- 项目派生四元数 `[x,y,z,w]` 如写入 COLMAP text，必须重排为 Hamilton `(QW,QX,QY,QZ)=(w,x,y,z)`；旋转方向仍是 world-to-camera；
- `matrix_3x3` → `PINHOLE [fx,fy,cx,cy]`；
- 按 scene frame 时间顺序分配唯一、连续、从 1 开始的 COLMAP image id；
- frame filename 保留，frame/camera id 的映射写入 adapter manifest；
- 初始几何必须保留 source artifact lineage；
- `cameras / images / points3D` 必须全部声明、非空并通过 Artifact 校验。

COLMAP 格式语义依据官方文档：https://colmap.github.io/format.html 。

RC1 只实现映射规范和验证边界，不导出真实 COLMAP 文件，不调用 pycolmap/COLMAP。Adapter 中的 `source_scene_manifest_sha256` 是“清空 `adapter_outputs` 后的 canonical JSON（键排序、紧凑分隔、ASCII）”的 SHA-256，从而避免自引用。图片 reuse/copy/link/rename 操作及源/目标路径必须逐帧记录；图像缩放必须先同步内参并记录，不允许 Adapter 隐式修改。初始几何可以是 Provider 支持的 point map、depth、point cloud 或 COLMAP points3D，只有选定 Provider 要求 COLMAP 时才强制 COLMAP readiness。

## 9. 三层验证状态

| 层级 | 成功 | 失败/未完成 |
| --- | --- | --- |
| Schema | `schema_valid` | `schema_invalid` |
| Adapter | `adapter_ready` | `colmap_incomplete` |
| Training | `training_ready` | `training_blocked`, `provenance_unverified`, `provenance_invalid`, `convention_unverified` |

`training_ready` 还不是“已训练”或“训练成功”。它只表示 canonical、adapter 和真实性输入满足统一门槛；GaussianProvider 的环境检查仍是下一道独立门。对应现有 Gaussian 状态：任何 Schema/Adapter/Training 失败都映射为旧接口的 `input_unavailable`；全部输入就绪后才可能映射 `ready`；训练期和结果仍使用 `training/completed/failed`。

## 10. 兼容与迁移

旧布局 `camera-analysis.json + gaussian-input/images + gaussian-input/sparse/0` 仍由 legacy `GaussianInputValidator.validate()` 支持，避免破坏现有测试和接口。新代码通过 `validate_scene_package()` 使用 RC1。两者不是同一个 manifest。

从旧格式迁移时必须：验证旧 extrinsic 的真实方向；扩展为 4×4 并计算派生字段；绑定 frame/camera/timestamp；生成 SHA-256；补充真实运行、模型和权重证据；先生成 canonical package，再由独立 Adapter 导出 COLMAP。

没有上述证据的旧数据只能标记 `mock`、`offline_real_sample` 或 `convention_unverified`，不得迁移成 `user_video_real`。

## 11. 测试夹具规则

专用测试位于 `backend/tests/test_scene_contract.py` 和 `backend/tests/fixtures/scene_contract/`。夹具只在系统临时目录生成少量字节和 JSON，固定标记 `data_mode=mock`、`source=synthetic_test_fixture`，不写入 `backend/processed`，不生成 PLY、SPLAT、KSPLAT、checkpoint 或生产 COLMAP 数据。

## 12. Stable 冻结前置条件

升级 `1.0.0 / stable` 前必须至少完成：许可明确的公开真实数据字段验证；真实离线 VGGT 输出；一次 NVIDIA CUDA 环境真实 VGGT 推理；独立矩阵/四元数验证；真实 Adapter 输出被 COLMAP/目标 Provider 读取；frame/camera/initial geometry 关联一致；provenance 审计无缺口；破坏性变化有版本迁移方案。

在这些条件完成前，本契约只能称 RC1 工程边界，不能声称用户视频已完成重建或训练。

## 13. 当前未完成与下一阶段输入

当前没有运行真实 VGGT、3DGS 或 COLMAP；没有生产 `camera-analysis.json`、生产 COLMAP、用户 Gaussian 模型；公开 Gaussian 样例仍未配置，真实 WebGL 画面仍未验收。

OpenCV → Three.js 坐标转换已作为独立可视化 Adapter 实现。它只读取 `schema_valid` 且 convention verified 的 canonical camera 数据，以 `B=diag(1,-1,-1,1)` 和 `B * inverse(world_to_camera) * B` 转换到现有 Viewer 的 `+Y` 向上、相机朝 `-Z` 的显示世界；坐标转换与可选归一化分离，且不反向改写 Canonical Scene Package。完整边界见 [OPENCV_THREEJS_ADAPTER.md](OPENCV_THREEJS_ADAPTER.md)。
