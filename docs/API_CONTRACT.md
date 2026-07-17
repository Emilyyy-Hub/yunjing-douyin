# API Contract

本文件定义第一版前后端接口契约。请求字段和返回字段必须保持一致，后续开发不得私自改名或改变结构。

## 1. 通用约定

- 返回 JSON 使用 UTF-8。
- 时间单位统一为秒。
- ROI 坐标统一为 0～1 比例坐标。
- 路线坐标为教学用相对坐标，不是真实世界米制测量结果。
- 持久化任务状态使用 `pending`、`running`、`awaiting_input`、`succeeded`、`failed`、`cancelled`；`awaiting_input` 表示任务安全暂停等待用户 ROI，不是计时器模拟进度。
- 前端已有 `processing/completed/failed` 类型只用于旧 Mock 展示模型，不代表持久化任务状态。
- 任务 API 错误统一包含 `code`、`message`、`stage`、`retryable` 和可选的安全 `details`；不得返回绝对路径、堆栈或系统敏感信息。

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

用户 CPU 主体 ROI 提交还必须绑定 `video_id`、`frame_index=0` 和 `coordinate_space=normalized_top_left`；`analysis_id` 位于接口路径中。后端按当前任务真实首帧尺寸转换为像素框，像素宽高至少为 8。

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
  "preview_url": "/uploads/video_001.preview.mp4"
}
```

字段说明：

- `video_id`：后续分析使用的视频 ID；
- `duration`：视频总时长，单位秒；
- `preview_url`：浏览器可预览的安全相对地址。对于 HEVC 等浏览器不稳定支持的编码，后端返回 H.264 预览副本；CPU 分析仍使用 `video_id` 对应的原始上传文件。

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

HTTP `202 Accepted`

```json
{
  "analysis_id": "analysis_0123456789abcdef01234567",
  "status": "pending"
}
```

字段说明：

- `analysis_id`：查询分析结果使用；
- `status`：持久化任务初始状态为 `pending`。

可选请求字段：

- `task_type`：`motion_analysis / practice_scoring`，默认 `motion_analysis`；
- `data_mode`：`mock / public_sample / offline_real_sample / user_video_real`，默认 `mock`；
- `requested_outputs`：输出名称数组，默认 `["analysis_result"]`。

请求必须且只能绑定一个 `video_id` 或 `scene_id`。`public_sample` 必须使用 `scene_id`，其他模式必须使用 `video_id`。

用户 CPU 预处理使用 `data_mode=user_video_real`、`requested_outputs=["video_preprocessing"]`，并必须提供 `video_id`、`start_time` 和 `end_time`。本阶段不要求 ROI；ROI 将在真实首帧生成后进入下一阶段初始化。

### 4.1 提交用户主体 ROI 并继续原任务

```http
POST /api/analyze/{analysis_id}/roi
```

```json
{
  "video_id": "video_0123456789ab",
  "frame_index": 0,
  "coordinate_space": "normalized_top_left",
  "x": 0.32,
  "y": 0.18,
  "width": 0.24,
  "height": 0.65
}
```

仅 `user_video_real` 的 `motion_analysis` 任务可在 `awaiting_input/awaiting_roi` 提交。`analysis_id`、`video_id`、首帧和预处理 Artifact 必须互相匹配。首次合法提交返回 HTTP 202 并沿同一 `analysis_id` 进入 `validating_roi`；重复或并发提交返回 HTTP 409 `roi_conflict`，非法绑定或尺寸返回 HTTP 422 `roi_invalid`。

练习评分复用同一路由，但使用以下绑定，不得同时传 `video_id` 或 `scene_id`：

```json
{
  "task_type": "practice_scoring",
  "reference_analysis_id": "analysis_0123456789abcdef01234567",
  "practice_video_id": "video_0123456789ab",
  "start_time": 0,
  "end_time": 4,
  "data_mode": "user_video_real",
  "requested_outputs": ["practice_scoring"]
}
```

Real CPU practice scoring is a two-step task. The create request intentionally
omits `roi`. After FFmpeg preprocessing, the same `practice_analysis_id` stops
at `awaiting_input / awaiting_roi` and exposes `outputs.video_preprocessing.first_frame`.
The client then submits the practice ROI through
`POST /api/analyze/{practice_analysis_id}/roi`, using `practice_video_id` as the
request `video_id`. Tracking, CPU motion analysis, reference comparison, and
scoring continue under that same persisted task id. The product UI uses this
two-step flow. The older create-time `roi` shape is retained only for the
existing explicit Mock-reference compatibility path and is not the real CPU
reference-scoring contract.

`roi` 是练习视频首帧由用户初始化的人物 ROI。任务记录必须持久化 `reference_analysis_id`、`practice_video_id`、片段和 ROI；评分仍通过第 5、5.1 节的原状态与结果接口查询。

## 5. 查询分析任务状态

```http
GET /api/analyze/{analysis_id}
```

```json
{
  "analysis_id": "analysis_0123456789abcdef01234567",
  "status": "running",
  "stage": "analyzing_camera",
  "progress": 40,
  "data_mode": "mock",
  "task_type": "motion_analysis",
  "result_status": "unavailable",
  "warnings": [],
  "error": null,
  "updated_at": "2026-07-16T12:00:00Z"
}
```

练习评分结果位于 `outputs.practice_scoring`。可评分时包含固定五项分数、`overall_score`、`metric_weights`、`issue_segments`、优缺点、改进动作、warnings 和 provenance；必需信号不足时返回 `status=score_unavailable`、`overall_score=null`、`reason_code`、`missing_signals`、说明与建议动作，不得按剩余指标重算总分。

`status` 只表示任务总体状态；`result_status` 独立使用 `unavailable / partial / ready / invalid`。`progress` 范围为 0～100，且不得倒退。终态任务不能回到 `running`。

支持阶段：

- `created`
- `queued`
- `validating_video`
- `probing_video`
- `clipping_video`
- `extracting_frames`
- `awaiting_roi`
- `validating_roi`
- `tracking_subject`
- `tracking_completed`
- `analyzing_motion`
- `motion_analysis_completed`
- `analyzing_camera`
- `validating_scene_package`
- `converting_coordinates`
- `preparing_3dgs_input`
- `preparing_result`
- `completed`

任务不存在返回 HTTP 404，错误码为 `task_not_found`。

## 5.1 查询统一结果 manifest

```http
GET /api/analyze/{analysis_id}/result
```

任务成功且结果可用时返回：

```json
{
  "schema_version": "1.0",
  "analysis_id": "analysis_0123456789abcdef01234567",
  "result_status": "ready",
  "data_mode": "mock",
  "requested_outputs": ["analysis_result"],
  "outputs": {
    "analysis_result": {
      "shot_type": "横移跟拍",
      "confidence": 0.82,
      "subject_path": [],
      "camera_path": []
    }
  },
  "artifacts": [],
  "provenance": {
    "source": "built_in_mock_analysis",
    "data_mode": "mock",
    "is_real_inference": false,
    "is_real_training": false,
    "is_user_video": false,
    "is_current_upload_result": false
  },
  "warnings": [],
  "generated_at": "2026-07-16T12:00:01Z"
}
```

约束：

- 未完成、失败或结果文件缺失时返回 HTTP 409，错误码为 `result_not_ready`；
- 任务不存在返回 HTTP 404；
- manifest 和 Artifact 只允许安全 `/processed/...` 相对 URL；
- 不返回服务器绝对路径、内部堆栈或大型相机矩阵；
- `succeeded` 可以对应 `partial`，不代表所有请求输出都存在；
- `failed` 和 `cancelled` 任务不得返回 `ready`。

统一错误示例：

```json
{
  "detail": {
    "code": "result_not_ready",
    "message": "分析结果尚未准备好。",
    "stage": "queued",
    "retryable": true
  }
}
```

错误码至少包括：`input_unavailable`、`runtime_unavailable`、`sample_unavailable`、`schema_invalid`、`convention_unverified`、`result_not_ready`、`task_not_found`、`task_interrupted`、`internal_error`、`video_not_found`、`video_invalid`、`clip_invalid`、`ffmpeg_unavailable`、`ffprobe_unavailable`、`clipping_failed`、`frame_extraction_failed`、`output_unavailable`、`roi_invalid`、`roi_conflict`、`tracker_unavailable`、`tracking_failed` 和 `motion_analysis_failed`。

用户 CPU 预处理成功后返回 `awaiting_input/awaiting_roi`、`progress=50`，`outputs.video_preprocessing.processing_status` 为 `awaiting_roi`，结果接口此时可读取真实首帧。该输出至少包含：`video_id`、安全的 `source_video` URL、`selected_clip`、`video_metadata`、`extracted_frames`、`first_frame`、`frame_count`、`provenance`、`warnings` 和 `errors`。裁剪视频与每一帧同时作为 `/processed/tasks/{analysis_id}/preprocessing/...` Artifact 记录。ROI 跟踪完成后 manifest 增加 `selected_roi`、`roi_track`、`tracking_summary`、`processing_status` 和 `tracking_provenance`。每个轨迹样本含 `frame_index`、单调 `timestamp`、归一化 `bbox` 或 `null`，以及 `tracked/lost/invalid` 状态；不提供伪造 confidence。

`tracking_summary` 包含真实总帧数、跟踪帧数、丢失帧数、`tracking_coverage=tracked_frame_count/total_frame_count`、最长连续丢失、Tracker 名称和 OpenCV 版本。覆盖率低于 `0.70` 时 `processing_status=analysis_unavailable`、`reason_code=insufficient_tracking_coverage`，不得提供给后续运镜分析。

跟踪门槛通过后，同一任务进入 `analyzing_motion`。结果 manifest 增加 `motion_analysis`、`subject_path`、`camera_path`、`motion_analysis_provenance`，并以 `motion_analysis_completed` 或 `analysis_unavailable` 结束。`motion_analysis.motion_type` 仅允许 `push_in / pull_out / lateral_follow / static_camera / unavailable`；`confidence` 是规则信号一致度，不是机器学习概率。背景运动使用主体扩展遮罩外的 Shi-Tomasi 特征、PyrLK 光流和 RANSAC 二维相似变换，记录平移、尺度、旋转、inlier 与残差抖动信号。短缺口最多插值 2 帧，长缺口不补造轨迹。

`subject_path` 是归一化二维 ROI 中心轨迹；`camera_path` 是背景累计二维全局变换的反向教学估计。为了复用现有 Viewer，路径 `z` 仅承载 ROI 面积/全局尺度的显示代理，绝不表示深度。provenance 必须包含 `source=user_video`、`analysis_method=cpu_opencv_rule_based_motion_analysis`、`roi_method=cpu_opencv_tracker`、具体 `background_motion_method`、`camera_path_is_estimated_2d=true`，并将 `is_mock/is_vggt/is_3dgs` 全部标为 `false`。信号不足、背景特征不足、全局运动不稳定或规则歧义时必须返回 `analysis_unavailable`，不得强行分类或回退 Mock。

用户 CPU 运镜分析完成后，同一 manifest 的 `outputs.coaching` 保存确定性规则教学。教学仅允许消费同一 `analysis_id` / `video_id` 下经过验证的用户 ROI 跟踪、`motion_analysis`、`motion_signals`、`subject_path` 和 `camera_path`。可用结果的 `status=ready`，至少包含 `motion_type`、规则 `confidence`、原样复用的 `subject_route/camera_route`、构图目标、主体尺度、移动方向、速度节奏、按真实时长和信号参数化的 `shooting_steps`、常见错误、器材建议、安全说明、`evidence`、provenance 和 warnings。

`evidence` 至少记录主体中心起止点与位移、主体面积比例、背景水平/垂直/缩放趋势、速度与平均绝对加速度、`residual_jitter`、分类 margin、规则分数和规则置信度。真实教学最低规则置信度为具名常量 `0.55`。分析不可用、低置信度、轨迹或必要信号缺失、数据模式错误、任务/视频/ROI 绑定不一致或 provenance 不可信时返回 `status=coaching_unavailable`、`reason_code`、`missing_signals`、`explanation` 和 `suggested_action`，不得补入 Mock 教学。

用户真实教学 provenance 固定标记 `source=user_video`、`motion_analysis_method=cpu_opencv_rule_based_motion_analysis`、`coaching_method=deterministic_rule_based_coaching`、`subject_path_source=tracked_roi_centers`、`camera_path_source=estimated_2d_background_motion`、`is_mock/is_vggt/is_3dgs=false`、`uses_external_model=false`。Mock 教学继续标记 `is_mock=true`；公开样例不得冒充用户结果。真实 CPU 参考教学尚未接入练习评分，当前评分执行器会明确拒绝该参考模式，评分公式和权重未在本阶段修改。

## 5.2 Executor 与持久化边界

- Mock Executor 只生成明确标记为 `mock` 的教学结果，所有真实推理/训练标识均为 `false`；
- Public Sample Executor 在没有合法配置时以 `sample_unavailable` 失败，不生成虚假 URL；
- User CPU Preprocessing Executor 真实读取当前上传视频并执行 FFprobe、FFmpeg 裁剪和抽帧；它不执行 ROI 跟踪、运镜分析或 GPU 工作，也不回退 Mock；
- ROI 延续阶段复用仓库已有 OpenCV MIL CPU Tracker；运行时同时检查 legacy MIL、CSRT/legacy CSRT 和 KCF/legacy KCF 兼容入口，不使用 GPU 或模型权重；
- CPU 运镜分析复用真实帧和真实 ROI 轨迹，通过背景稀疏光流、RANSAC 全局二维变换与可审计规则生成四类基础分类和二维估计路线；随后由确定性规则生成可追溯教学，不调用三维相机适配器或外部模型，也不启用真实练习评分；
- `offline_real_sample` 的延期 GPU Executor 仍以 `runtime_unavailable` 失败；
- 任务保存在 `backend/processed/tasks/{analysis_id}/task.json`；结果保存在同目录的 `result.json`；
- JSON 使用同目录临时文件后原子替换，后端重启后仍可读取；遗留 `running` 任务恢复为 `failed/task_interrupted`。

## 5.3 前端任务消费规则

- 前端的 Mock、公开样例和用户真实模式分别发送 `mock`、`public_sample` 和 `user_video_real`；
- 前端保存当前 `analysis_id`，刷新后只调用状态与结果查询接口，不重复创建任务；
- `awaiting_input` 会停止轮询并加载首帧结果；ROI 提交后恢复轮询，刷新时可从任务状态恢复已持久化 ROI；
- `progress`、`stage`、`status`、警告和结构化错误均直接采用后端响应，不使用本地定时器伪造进度；
- `succeeded`、`failed` 或 `cancelled` 后停止轮询，页面卸载时取消进行中的请求与轮询；
- Camera Motion Viewer 只消费已校验的 `outputs.analysis_result`；Gaussian Viewer 只消费 `ready` artifact 与有效 manifest URL 一致的资源；
- `partial` 只展示实际可用输出，`unavailable`、`invalid` 和 `result_not_ready` 不展示替代或伪造结果；
- Public Sample、User CPU Preprocessing 和延期 GPU Executor 失败时均不得自动回退 Mock。用户 CPU 模式显示真实处理阶段、裁剪/抽帧错误与首帧，成功后明确提示下一步初始化 ROI。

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
