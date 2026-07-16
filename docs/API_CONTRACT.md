# API Contract

本文件定义第一版前后端接口契约。请求字段和返回字段必须保持一致，后续开发不得私自改名或改变结构。

## 1. 通用约定

- 返回 JSON 使用 UTF-8。
- 时间单位统一为秒。
- ROI 坐标统一为 0～1 比例坐标。
- 路线坐标为教学用相对坐标，不是真实世界米制测量结果。
- 第一版状态字段使用 `processing`、`completed`、`failed`。
- 错误结构待确认；未确认前不得影响以下核心成功响应字段。

## 2. 数据结构

### 2.1 ROI

```json
{
  "x": 0.32,
  "y": 0.18,
  "width": 0.24,
  "height": 0.65
}
```

字段说明：

- `x`：矩形左上角横向比例，范围 0～1；
- `y`：矩形左上角纵向比例，范围 0～1；
- `width`：矩形宽度比例，范围 0～1；
- `height`：矩形高度比例，范围 0～1。

### 2.2 PathPoint

```json
{
  "t": 0,
  "x": 0,
  "y": 0,
  "z": 0
}
```

字段说明：

- `t`：时间，单位秒；
- `x`：水平方向；
- `y`：高度方向；
- `z`：前后距离。

### 2.3 AnalysisResult

```json
{
  "shot_type": "横移跟拍",
  "confidence": 0.82,
  "subject_path": [
    {
      "t": 0,
      "x": 0,
      "y": 0,
      "z": 0
    },
    {
      "t": 4,
      "x": 4,
      "y": 0,
      "z": 0
    }
  ],
  "camera_path": [
    {
      "t": 0,
      "x": 0,
      "y": 1.5,
      "z": 3
    },
    {
      "t": 4,
      "x": 4,
      "y": 1.5,
      "z": 3
    }
  ],
  "tips": [
    "与主体保持相对固定距离",
    "使用小碎步横向移动",
    "让主体保持在画面中心偏右"
  ],
  "safety_warning": "不要在机动车道或楼梯边缘倒退拍摄"
}
```

说明：

- `shot_type` 第一版只允许返回 `推镜头`、`拉镜头`、`横移跟拍`、`固定机位`；`环绕跟拍`为可选增强，默认不作为必需项。
- `confidence` 范围为 0～1。
- `tips` 用于承载手机操作、构图建议、距离建议、速度建议等结构化指导文本。是否拆分为更细字段待确认；未确认前保持本契约。
- `safety_warning` 必须返回。

## 3. 上传视频

```http
POST /api/videos
```

### 请求

```text
multipart/form-data
file: 视频文件
```

### 响应

```json
{
  "video_id": "video_001",
  "duration": 12.6,
  "preview_url": "/uploads/video_001.mp4"
}
```

字段说明：

- `video_id`：后续分析使用的视频 ID；
- `duration`：视频总时长，单位秒；
- `preview_url`：浏览器可预览的视频地址。

待确认：

- 文件最大大小；
- 视频最大长度；
- 上传文件保存时长；
- 是否支持内置样例视频通过同一结构返回。

## 4. 发起分析

```http
POST /api/analyze
```

### 请求

```json
{
  "video_id": "video_001",
  "start_time": 2.5,
  "end_time": 8,
  "roi": {
    "x": 0.32,
    "y": 0.18,
    "width": 0.24,
    "height": 0.65
  },
  "question": "这个镜头怎么拍？我只有手机。"
}
```

字段说明：

- `video_id`：来自 `POST /api/videos`；
- `start_time`：片段开始时间，单位秒；
- `end_time`：片段结束时间，单位秒；
- `roi`：第一帧主体框选比例坐标；
- `question`：用户文字问题；语音输入最终也应转为该字段，真实语音识别是否实现待确认。

校验规则：

- `end_time` 必须大于 `start_time`；
- `end_time - start_time` 必须为 3～10 秒；
- ROI 数值必须在 0～1 范围内；
- `question` 为空时是否允许发起分析待确认。

### 响应

```json
{
  "analysis_id": "analysis_001",
  "status": "processing"
}
```

字段说明：

- `analysis_id`：查询分析结果使用；
- `status`：初始为 `processing`。

## 5. 查询分析结果

```http
GET /api/analyze/{analysis_id}
```

### 处理中响应

```json
{
  "status": "processing",
  "progress": 65,
  "stage": "正在分析背景运动"
}
```

字段说明：

- `status`：当前为 `processing`；
- `progress`：进度百分比，范围 0～100；
- `stage`：当前处理阶段文案。

### 完成响应

```json
{
  "status": "completed",
  "result": {
    "shot_type": "横移跟拍",
    "confidence": 0.82,
    "subject_path": [
      {
        "t": 0,
        "x": 0,
        "y": 0,
        "z": 0
      },
      {
        "t": 4,
        "x": 4,
        "y": 0,
        "z": 0
      }
    ],
    "camera_path": [
      {
        "t": 0,
        "x": 0,
        "y": 1.5,
        "z": 3
      },
      {
        "t": 4,
        "x": 4,
        "y": 1.5,
        "z": 3
      }
    ],
    "tips": [
      "与主体保持相对固定距离",
      "使用小碎步横向移动",
      "让主体保持在画面中心偏右"
    ],
    "safety_warning": "不要在机动车道或楼梯边缘倒退拍摄"
  }
}
```

### 失败响应

失败响应结构待确认。最低要求：

- 必须包含 `status: "failed"`；
- 必须包含可展示给用户的错误提示；
- 必须允许前端回退到 Mock 演示或引导用户重新分析。

## 6. 抽取视频帧

```http
POST /api/videos/{video_id}/extract-frames
```

MVP 默认每秒抽取 1 帧，最多返回 30 帧。成功响应：

```json
{
  "video_id": "video_001",
  "status": "completed",
  "frame_count": 13,
  "frame_interval": 1.0,
  "output_directory": "/processed/video_001/frames",
  "frames": [
    "/processed/video_001/frames/frame_0001.jpg"
  ],
  "video_metadata": {
    "duration": 12.6,
    "width": 640,
    "height": 360,
    "fps": 30.0,
    "codec": "h264"
  }
}
```

`output_directory` 和 `frames` 只返回后端静态文件 URL，不返回服务器绝对磁盘路径。

## 7. VGGT 相机参数分析（可选增强）

```http
POST /api/videos/{video_id}/vggt/analyze
```

该接口只消费第 6 节已生成的 JPG 抽帧，使用独立 VGGT 环境执行可选增强分析。它不替换第一版 Mock 分析，也不直接生成 Three.js 教学路线。默认最多从完整抽帧序列中均匀选择 8 帧。

成功响应：

```json
{
  "video_id": "video_001",
  "status": "completed",
  "provider": "vggt",
  "model": "VGGT-1B",
  "frame_count": 2,
  "frames": [
    "/processed/video_001/frames/frame_0001.jpg",
    "/processed/video_001/frames/frame_0002.jpg"
  ],
  "device": "NVIDIA GPU",
  "precision": "bfloat16",
  "image_size": {
    "height": 518,
    "width": 518
  },
  "pose_convention": "OpenCV camera-from-world, x-right y-down z-forward",
  "cameras": [
    {
      "frame": "frame_0001.jpg",
      "extrinsic": [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0]],
      "intrinsic": [[500, 0, 259], [0, 500, 259], [0, 0, 1]]
    }
  ]
}
```

约束：

- `extrinsic` 使用 OpenCV 的 camera-from-world 约定，不是 Three.js 坐标；
- 该结果不承诺厘米级尺度，不得直接表述为真实米制轨迹；
- 未抽帧返回 HTTP 409；
- 独立环境、权重或 CUDA 不可用返回 HTTP 503；
- Worker 执行失败返回 HTTP 500，但不向前端暴露本机绝对路径；
- 当前实现明确拒绝 CPU 推理，真实分析失败时前端继续保留原有 Mock 流程。
- 默认公开 `facebook/VGGT-1B` 原始权重按非商业用途管理；商业使用必须另行确认官方授权。

运行环境变量：

- `VGGT_RUNTIME_DIR`：独立环境根目录；必须由部署环境配置，不在仓库中写死本机路径；
- `VGGT_PYTHON`：独立环境 Python 路径；
- `VGGT_WEIGHT_PATH`：官方 safetensors 权重路径；
- `VGGT_CACHE_DIR`：Hugging Face 缓存目录；
- `VGGT_MAX_FRAMES`：输入帧数，默认 8，上限 16；
- `VGGT_TIMEOUT_SECONDS`：Worker 超时秒数，默认 900。

## 8. Canonical Scene Package（内部数据边界，非新增 HTTP API）

VGGT 相机响应不直接等于 3DGS 输入。RC1 在内部增加独立的 Canonical
Scene Package，再由 Adapter 生成 COLMAP 兼容输出。版本为
`1.0.0-rc1 / release_candidate`。本轮未新增路由，也未改变第 6、7 节现有
HTTP 字段。完整字段、坐标约定、Provenance、Artifact 哈希和状态映射见
[`SCENE_PACKAGE_CONTRACT.md`](SCENE_PACKAGE_CONTRACT.md)。

## 8. 公开 Gaussian 样例 manifest（Viewer 可选增强）

```http
GET /api/gaussian/samples/{scene_id}
```

该接口只读取运维人员明确配置并完成许可审核的公开样例 manifest，不创建训练任务，也不读取用户视频目录。当前尚未配置或批准公开样例，因此默认返回 HTTP 404。

未来合法样例的响应至少包含：

```json
{
  "schema_version": "1.0",
  "scene_id": "licensed-scene",
  "status": "completed",
  "provider": "external_public_sample",
  "data_mode": "public_sample",
  "source": "公开来源名称",
  "source_url": "https://example.org/source",
  "asset_license": "明确的资产许可证",
  "redistribution_allowed": false,
  "data_nature": "external_pre_generated_gaussian",
  "format": "ksplat",
  "file_size_bytes": 123456,
  "model_url": "https://example.org/model.ksplat",
  "is_real_training": false,
  "is_user_video": false,
  "is_current_upload_result": false,
  "vggt_real_inference_enabled": false,
  "user_video_3dgs_training_enabled": false
}
```

约束：

- `data_mode` 必须为 `public_sample`；
- 只接受 `.ply`、`.splat` 或 `.ksplat` 对应格式；
- 模型地址必须是安全相对 URL 或无凭据的 HTTPS URL；
- 公开样例所有用户视频、当前上传、真实推理和真实训练标识必须为 `false`；
- manifest 不存在返回 HTTP 404，JSON、字段或真实性校验失败返回 HTTP 422；
- 代码的 MIT 许可证不自动授予样例资产再分发权，资产许可必须独立审核。
