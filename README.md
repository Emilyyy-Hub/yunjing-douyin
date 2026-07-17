# CPU 运镜教练

CPU 运镜教练是一个**基于 CPU 视觉分析的智能运镜教学与练习评分系统**。当前正式交付方向使用 FFmpeg、OpenCV、FastAPI 和 Three.js，帮助用户理解参考视频中的基础运镜，获得教学用人物与摄影机相对路线，并通过练习视频得到规则评分和改进建议。

项目只输出教学意义上的近似路线，不承诺真实世界尺度、真实相机内外参或三维摄影机位姿，也不提供“一键复刻原视频”。

可选增强方向是通过 LibTV 调用 Seedance 生成 AI 运镜示范视频。LibTV 和 Seedance 尚未接入，不属于当前 CPU 核心版本，也不作为当前验收条件。

## 当前 CPU 核心流程

目标流程如下，括号内为当前状态：

```text
上传目标视频（已实现）
  → 选择 3～10 秒短片段（已实现）
  → FFmpeg 片段范围抽帧（已实现；当前不生成独立裁剪 MP4）
  → 人物 ROI 初始化（已实现）
  → OpenCV 人物跟踪（练习视频已实现；目标视频待接入）
  → CPU 基础运镜分析（待实现）
  → 二维人物轨迹与模拟摄影机路线展示（Viewer 已实现；真实路线待实现）
  → 运镜教学（Mock 教学已实现；真实 CPU 结果驱动待实现）
  → 上传练习视频（已实现）
  → 规则评分（已实现；当前参考目标可能来自 Mock）
  → 问题片段与改进建议（已实现）
```

这里的“模拟摄影机路线”是教学用相对坐标，不是真实三维摄影机位姿。Three.js 只负责显示路线，不负责分析视频。

## 当前能力状态

### 已真实实现

- 本地 MP4 上传、格式检查、200MB 大小限制、视频时长读取和浏览器预览；
- 3～10 秒片段选择和第一帧 0～1 归一化 ROI 框选；
- FFmpeg/FFprobe 视频探测、完整视频抽帧和指定时间范围抽帧；
- FastAPI 健康检查、视频接口、分析任务状态接口和结果 manifest 接口；
- 基于原子 JSON 文件的任务/结果持久化、状态推进、取消和重启后中断恢复；
- 前端任务创建、轮询、刷新恢复、错误与来源展示；
- Three.js Camera Motion Viewer，可显示 `subject_path` 和 `camera_path`；
- 练习视频上传及首帧 ROI 初始化；
- OpenCV MIL Tracker 练习人物跟踪，以及 ROI 外稀疏光流背景运动估计；
- 稳定度、构图、距离、方向、节奏五项固定权重规则评分；
- 信号不足时返回 `score_unavailable`，不生成随机分数或部分加权总分；
- 问题时间段、优缺点和改进动作输出。

### 已有工程骨架但仍为 Mock 或不可用

- Mock Executor 可以生成固定运镜类型、人物路线、摄影机路线和教学内容；
- Mock 结果不是当前上传视频的真实分析结果；
- 当前目标视频尚未通过 OpenCV 生成真实运镜分类和真实相对路线；
- 现有用户真实模式 Executor 返回 `runtime_unavailable`，尚未成为用户 CPU 分析执行器；
- 内置/公开样例模式保留数据边界，但仓库当前没有配置可用样例；
- Gaussian Viewer 具备受控资源加载骨架，但当前没有获批样例，也不生成用户 Gaussian 模型；
- Scene Package、OpenCV 到 Three.js 相机转换和 3DGS Provider 是实验性工程边界，不属于当前 CPU 主流程。

### 正在开发的 CPU 能力

- 将目标视频真正送入 FFmpeg 和 OpenCV 分析执行器；
- 复用 ROI 跟踪能力生成目标视频人物轨迹；
- 估算背景全局运动并分离主体与摄影机的相对运动；
- 规则识别推镜头、拉镜头、横移跟拍和固定机位；
- 生成教学用二维人物轨迹和模拟摄影机路线；
- 用真实 CPU 参考结果驱动教学和练习评分；
- 完成真实短视频样例、端到端测试和 CPU 性能校准。

### 暂停或未来规划

- VGGT 真实推理；
- 3DGS 真实训练；
- COLMAP 导出；
- 点云和 Gaussian 模型生成；
- 真实相机内外参或三维场景恢复；
- LibTV 与 Seedance 示范视频生成。

## 数据模式

仓库现有技术字段是 `mock`、`public_sample`、`offline_real_sample` 和 `user_video_real`。CPU 正式产品按以下三种用户可理解模式组织；后续代码阶段会在不伪造结果的前提下调整旧字段语义和 UI：

### Mock 演示模式

使用后端 Mock Executor 的固定教学数据，用于验证任务、结果、教学和 Viewer 流程。它不读取用户视频像素，不得标记为用户真实分析。

### 内置样例模式

用于未来经过许可和人工验证的内置 CPU 样例。当前代码中的相近字段是 `public_sample`，但其现有实现面向外部预生成 Gaussian manifest，且仓库没有配置可用样例。因此当前内置 CPU 样例模式尚不可用。

### 用户 CPU 分析模式

正式目标是使用当前上传视频、FFmpeg 和 OpenCV 完成 CPU 规则分析。现有代码暂用 `user_video_real` 表示用户任务，但真实目标视频执行器尚未实现。该模式不得再解释为 VGGT 推理或 3DGS 训练。

CPU 规则分析不等于 VGGT；二维人物轨迹和模拟摄影机路线不等于真实三维相机轨迹。

## 技术栈与工程边界

### 后端

- FastAPI `0.116.1`；
- Uvicorn `0.35.0`；
- `python-multipart` 处理上传；
- FFmpeg/FFprobe 处理视频和抽帧；
- `opencv-python-headless 4.12.0.88` 进行 CPU 跟踪、光流和规则评分；
- 本地 JSON 文件保存任务与结果，采用同目录临时文件和原子替换；
- 当前没有数据库、Redis、Celery 或分布式任务队列。

### 前端

- React 19；
- TypeScript；
- Vite 7；
- Three.js `0.178.0`；
- Camera Motion Viewer 消费教学用相对路线；
- Gaussian Viewer 依赖仍保留，但属于暂停的实验入口。

## 当前正式版本不支持

- VGGT 真实推理；
- 3DGS 真实训练；
- COLMAP 导出；
- 点云生成；
- Gaussian 模型生成；
- 真实相机内外参恢复；
- 真实三维摄影机位姿恢复；
- 真实三维场景重建；
- 本地 Seedance 推理；
- 已接入的 LibTV 或 Seedance 外部服务；
- 厘米级或米制路线测量；
- 自动一键复刻原视频。

## 路线图

1. **阶段 1：修复可复现运行环境。** 验证 Python 虚拟环境、FFmpeg、前端安装、启动和统一测试命令。
2. **阶段 2：让任务真实处理用户视频。** 将目标视频片段接入现有任务执行器和错误边界。
3. **阶段 3：实现首帧 ROI 初始化与 OpenCV 跟踪。** 泛化现有练习跟踪能力并接入目标视频。
4. **阶段 4：实现 CPU 基础运镜分类和轨迹分析。** 完成四类运镜规则、置信度、二维主体轨迹和模拟摄影机路线。
5. **阶段 5：实现运镜教学。** 由真实 CPU 结果生成手机动作、构图、节奏和安全提示。
6. **阶段 6：实现练习评分。** 复用现有评分骨架，以真实 CPU 参考结果完成校准和闭环。
7. **阶段 7：完成端到端测试与 CPU 部署。** 覆盖真实短视频、失败边界、性能、文件清理和部署说明。
8. **阶段 8：可选接入 LibTV 与 Seedance 生成示范视频。** 必须由用户另行批准，并明确标记 AI 生成内容。

VGGT、COLMAP、Scene Package、3DGS 和 Gaussian 位于远期实验路线（Deferred GPU Pipeline），不属于当前 CPU 版本验收条件。

## 安装、启动与测试

仓库已定义以下依赖和脚本，但本轮仅更新文档，没有重新安装依赖、启动服务或执行完整测试。因此当前环境的可复现命令统一标记为：**待环境修复阶段验证**。

### 后端依赖

依赖文件为 `backend/requirements.txt`。仓库中存在 `backend/.venv` 和 `backend/.ffmpeg/bin`，但不应把本机目录状态当作跨机器可复现安装说明。

计划在环境修复阶段验证：

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

### 前端脚本

`frontend/package.json` 实际定义：

```powershell
npm.cmd run dev
npm.cmd run build
npm.cmd run preview
```

应在 `frontend` 目录运行。完整安装、启动和生产构建仍待环境修复阶段验证。

### 测试

仓库存在后端和前端测试文件，但后端 requirements 未声明 pytest，前端 `package.json` 也未定义 `test` script。统一测试命令尚未形成，待环境修复阶段验证；README 不声明当前全部测试通过。

## 文档索引

### 当前 CPU 核心

- [产品需求](docs/PRD.md)
- [MVP 范围](docs/MVP.md)
- [用户流程](docs/USER_FLOW.md)
- [API 契约](docs/API_CONTRACT.md)
- [开发任务](docs/TASKS.md)
- [练习评分](docs/PRACTICE_SCORING.md)
- [后续开发规则](AGENTS.md)

### Experimental / Deferred GPU Pipeline

以下文档保留未来工程价值，但对应能力当前不启用：

- [3DGS 工程骨架](docs/3DGS_SCAFFOLD.md)
- [Gaussian Viewer](docs/3DGS_VIEWER.md)
- [Scene Package RC1](docs/SCENE_PACKAGE_CONTRACT.md)
- [OpenCV Canonical Camera 到 Three.js Adapter](docs/OPENCV_THREEJS_ADAPTER.md)

这些实验文档不得作为“当前已完成真实三维重建”的证据。
