# OpenCV Canonical Camera → Three.js Adapter

## 范围

该 Adapter 只把已经通过 RC1 Schema 校验的 Canonical Camera 转换为 Three.js 可视化坐标。它不运行 VGGT、COLMAP 或 3DGS，不修改 Canonical Scene Package，也不把 Mock 路线声明为真实推理结果。

当前没有新增 HTTP API。后端统一转换工具位于 `backend/app/scene_contract/threejs_adapter.py`；前端只消费其结构化输出，不读取或重新解释 OpenCV 矩阵。

## 输入门槛

仅接受以下输入：

- `schema_version=1.0.0-rc1`；
- `CameraAnalysis.status=schema_valid`；
- `canonical_pose_field=world_to_camera_4x4`；
- canonical coordinate convention 为 `verified`；
- RC1 `CameraRecord` 能重新通过有限数值、齐次矩阵、正交、行列式、互逆与四元数一致性校验。

`schema_invalid`、`convention_unverified`、NaN、Infinity、错误矩阵或不支持的版本都会被明确拒绝。Adapter 不修补、不猜测、不静默回退。

## 坐标公式

RC1 OpenCV Canonical Camera 使用右手系、`+X` 右、`+Y` 下、`+Z` 前、列向量和 row-major JSON 行数组，权威位姿是：

```text
x_camera = world_to_camera * x_world
```

先求刚体逆：

```text
camera_to_world_opencv = inverse(world_to_camera)
```

基变换为：

```text
B = diag(1, -1, -1, 1)
```

两个不同语义的公式必须区分：

```text
# 只改变相机局部轴，保留 OpenCV 世界
camera_to_world_three_same_world = camera_to_world_opencv * B

# 同时把 OpenCV 世界改为 Three.js 显示世界
camera_to_world_threejs = B * camera_to_world_opencv * B
```

项目采用第二个公式。现有 Camera Motion Viewer 使用 Three.js 标准显示世界：GridHelper 位于 XZ 平面、`+Y` 向上，摄影机/镜头局部前向为 `-Z`。若只转换相机局部轴，OpenCV 世界的 `+Y` 向下和 `+Z` 向前会与现有显示世界冲突。

`position_xyz`、`quaternion_xyzw`、`forward_xyz` 和 `up_xyz` 均从最终 `camera_to_world_threejs_4x4` 派生。四元数顺序固定为 `[x,y,z,w]`。没有欧拉角修补、单独位置翻转或四元数符号猜测。

## 输出边界

每个转换相机至少包含：

- `source_frame_id` 与 `camera_id`；
- `source_coordinate_system`；
- `target_coordinate_system`；
- `camera_to_world_threejs_4x4`；
- `position_xyz`；
- `quaternion_xyzw`；
- `forward_xyz` 与 `up_xyz`；
- `scale_type`；
- `conversion_version`；
- `warnings`。

顶层结果还包含按时间排序的 `trajectory`、可选 `visualization_trajectory` 和可选 `normalization_transform`。相对尺度不会声明为米制。

## 可视化归一化

坐标转换与可视化归一化是两个独立步骤：

- 默认禁用归一化，`trajectory` 保留转换后的原始相对尺度；
- 启用时，以轨迹包围盒中心居中并按最大轴跨度做统一缩放；
- 完整的 4×4 `normalization_transform`、中心、统一比例和目标跨度都会记录；
- `cameras` 与原始 `trajectory` 始终保留坐标转换结果，只有 `visualization_trajectory` 保存归一化位置；
- Canonical 输入不会被修改。

## 前端消费边界

`frontend/src/utils/threejs-camera-adapter.ts` 只把后端已转换的 `trajectory`（或已记录变换的 `visualization_trajectory`）映射为现有 `PathPoint`。它不接受 OpenCV 矩阵。当前 Camera Motion Viewer 仍使用已有 Mock 路线；在真实 API 输出建立前，不自动把公开样例或 Mock 当成用户相机事实。

## 人工视觉检查

自动测试覆盖轴方向、左右转、上下旋转、矩阵求逆、正交性、四元数、相对距离、非法输入和归一化记录。真实浏览器方向验收仍需在未来有合法 Canonical Camera 输出时执行：

1. 在调试页面仅传入 Adapter 输出，不传 OpenCV 矩阵。
2. 使用身份位姿确认相机沿显示世界 `-Z` 看、`+Y` 向上。
3. 依次使用已知 `+X` 平移、OpenCV `+Y/+Z` 平移夹具确认显示为 `+X/-Y/-Z`。
4. 使用已知左转和抬头夹具确认没有左右镜像或俯仰反转。
5. 对比未归一化与归一化轨迹，确认只发生可追溯的居中和统一缩放。
6. 检查浏览器控制台与 WebGL 资源释放；不要据此声称真实 VGGT 或 3DGS 已运行。
