# CPU 运镜教练

CPU 运镜教练是一个**基于 CPU 视觉分析的智能运镜教学与练习评分系统**。当前正式交付方向使用 FFmpeg、OpenCV、FastAPI 和 Three.js，帮助用户理解参考视频中的基础运镜，获得教学用人物与摄影机相对路线，并通过练习视频得到规则评分和改进建议。

项目只输出教学意义上的近似路线，不承诺真实世界尺度、真实相机内外参或三维摄影机位姿，也不提供“一键复刻原视频”。

可选增强方向是通过 LibTV 调用 Seedance 生成 AI 运镜示范视频。LibTV 和 Seedance 尚未接入，不属于当前 CPU 核心版本，也不作为当前验收条件。

## 当前 CPU 核心流程

目标流程如下，括号内为当前状态：

```text
上传目标视频（已实现）
  → 选择 3～10 秒短片段（已实现）
  → FFmpeg 裁剪并抽取真实帧序列（用户 CPU 模式已实现）
  → 人物 ROI 初始化（用户真实首帧框选与持久化已实现）
  → OpenCV 人物跟踪（目标视频与练习视频均已实现）
  → CPU 基础运镜分析（已实现）
  → 二维人物轨迹与模拟摄影机路线展示（已实现）
  → 运镜教学（Mock 与真实 CPU 确定性教学均已实现）
  → 上传练习视频（已实现）
  → 规则评分（真实 CPU 参考与练习信号对比已实现；Mock 仅保留为显式演示边界）
  → 问题片段与改进建议（已实现）
```

这里的“模拟摄影机路线”是教学用相对坐标，不是真实三维摄影机位姿。Three.js 只负责显示路线，不负责分析视频。

## 当前能力状态

### 已真实实现

- 本地 MP4 上传、格式检查、200MB 大小限制、视频时长读取和浏览器预览；
- 3～10 秒片段选择和第一帧 0～1 归一化 ROI 框选；
- 用户 CPU 任务根据 `video_id` 读取当前上传视频，使用 FFprobe 校验真实元数据；
- FFmpeg 真实生成所选片段 MP4、首帧和帧序列，并将安全相对 URL 写入任务结果；
- `validating_video`、`probing_video`、`clipping_video`、`extracting_frames` 等真实处理阶段、结构化错误和刷新恢复；
- `POST /api/analyze/{analysis_id}/roi` 将用户归一化 ROI 绑定到原 `analysis_id`、`video_id` 和真实首帧；
- OpenCV MIL CPU Tracker 读取当前任务真实帧序列，生成逐帧二维 bbox、跟踪状态、覆盖率和丢失统计；
- 低于 0.70 覆盖率时返回 `analysis_unavailable`，不把低质量轨迹交给后续运镜分析；
- OpenCV 在主体扩展遮罩外提取 Shi-Tomasi 特征，使用 PyrLK 光流和 RANSAC 二维全局变换估计背景平移、尺度、旋转与残差抖动；
- 可审计 CPU 规则将真实二维信号分类为推镜头、拉镜头、横移跟拍或固定机位；歧义和信号不足时返回 `analysis_unavailable`；
- 生成真实 ROI 中心二维人物轨迹和背景全局运动反向推导的二维模拟摄影机路线，并在现有 Three.js Viewer 中明确按二维估计展示；
- 真实 CPU 教学读取同一任务的运镜分类、二维路线、主体尺度、背景运动、速度、加速度和残差抖动，生成可追溯的构图、节奏、拍摄步骤、常见错误、器材与安全建议；
- 真实 CPU 参考分析与真实练习视频通过同一任务体系完成预处理、ROI、跟踪、运镜分析和固定权重规则评分；
- 规则置信度低于 0.55、分析不可用、任务绑定或必要信号缺失时返回 `coaching_unavailable`，不回退 Mock 教学；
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
- 用户 CPU 结果已包含真实二维 ROI 轨迹、CPU 规则运镜分类、二维估计路线和数据驱动规则教学；
- 内置/公开样例模式保留数据边界，但仓库当前没有配置可用样例；
- Gaussian Viewer 具备受控资源加载骨架，但当前没有获批样例，也不生成用户 Gaussian 模型；
- Scene Package、OpenCV 到 Three.js 相机转换和 3DGS Provider 是实验性工程边界，不属于当前 CPU 主流程。

### 正在开发的 CPU 能力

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

该模式使用 `user_video_real` 技术字段。当前已真实读取本次上传视频，执行 FFmpeg 裁剪和抽帧，在真实首帧接受用户 ROI，并使用 OpenCV MIL CPU Tracker 生成二维 ROI 轨迹。任务在 `awaiting_input/awaiting_roi` 暂停等待用户输入，提交后沿同一 `analysis_id` 继续；跟踪门槛通过后使用背景稀疏光流、RANSAC 二维全局变换和可审计规则完成四类基础运镜分类，并生成二维人物轨迹、二维模拟摄影机路线及数据驱动规则教学。真实教学不会调用外部模型，也不会在失败时静默回退 Mock。练习任务现在沿同一两阶段链路分析用户练习视频，并将真实二维信号与真实参考结果进行固定权重规则评分。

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
2. **阶段 2：让任务真实处理用户视频（已完成）。** 目标视频已接入现有任务执行器，完成校验、裁剪、抽帧、产物持久化和错误边界。
3. **阶段 3：实现首帧 ROI 初始化与 OpenCV 跟踪（已完成）。** 真实首帧框选、ROI 持久化、目标视频逐帧跟踪和质量门已接入。
4. **阶段 4：实现 CPU 基础运镜分类和轨迹分析（已完成）。** 已接入四类运镜规则、规则信号一致度、二维主体轨迹和模拟摄影机路线；真实视频继续用于阈值校准。
5. **阶段 5：实现运镜教学（已完成）。** 已由真实 CPU 运动信号生成可追溯的手机动作、构图、节奏、器材和安全提示。
6. **阶段 6：实现练习评分（已完成）。** 复用现有任务、跟踪和运镜分析能力，以真实 CPU 参考与练习信号完成固定权重比较和问题片段输出。
7. **阶段 7：完成端到端测试与 CPU 部署。** 覆盖真实短视频、失败边界、性能、文件清理和部署说明。
8. **阶段 8：可选接入 LibTV 与 Seedance 生成示范视频。** 必须由用户另行批准，并明确标记 AI 生成内容。

VGGT、COLMAP、Scene Package、3DGS 和 Gaussian 位于远期实验路线（Deferred GPU Pipeline），不属于当前 CPU 版本验收条件。

## 安装、启动与测试

以下基线已于 2026-07-17 在 Windows、Python 3.12.13、Node.js 24.15.0 和 npm 11.12.1 环境验证。系统 PATH 中的裸 `python`、`ffmpeg`、`ffprobe` 当前不可用，因此命令使用项目虚拟环境的 Python；视频处理代码会依次检查环境变量、PATH 和 `backend/.ffmpeg/bin`。

### 后端依赖

依赖文件为 `backend/requirements.txt`，运行依赖使用精确版本。当前测试使用 Python 标准库 `unittest`，不需要 pytest。

仓库不提交 `.venv`。当前虚拟环境已存在时，在项目根目录执行：

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m pip check
```

如果虚拟环境不存在，应先安装 Python 3.12 并按本机 Python Launcher 的实际路径创建 `backend/.venv`；该全新机器步骤未在本轮重复执行，不应假设裸 `python` 命令可用。

启动后端：

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8011
```

健康检查地址为 `http://127.0.0.1:8011/api/health`。本机已真实验证 Uvicorn 可以监听该地址并返回 `{"status":"ok"}`，前端 Vite 代理也已统一使用该端口。

当前 Windows 环境中，`8000`、`8001` 虽然没有 `LISTENING` 进程，却被 Windows 用户模式驱动框架宿主以 `BOUND` 状态占用，因此绑定 `127.0.0.1:8000` 会返回 `WinError 10013`。同时，本机 TCP 动态端口范围被设置为 `1024～65534`，会让常见开发端口被系统组件当作临时出站端口使用。该问题不来自 FastAPI、Uvicorn、Windows 防火墙入站策略或项目启动脚本。诊断时使用：

```powershell
netstat -ano -q -p tcp | Select-String ':8000\s|:8001\s|:8011\s'
netsh interface ipv4 show dynamicportrange protocol=tcp
netsh interface ipv4 show excludedportrange protocol=tcp
```

不要为解决该问题终止 `WUDFCompanionHost` 等系统驱动宿主，也不要把“以管理员身份运行 Uvicorn”作为长期方案。需要从系统层恢复默认动态端口范围时，应由 Windows 管理员先确认 VPN、代理、驱动或企业策略要求，再在独立维护窗口处理；项目日常开发直接使用已验证的 `8011`。

如果 PowerShell `Start-Process` 报告 `Path`/`PATH` 重复关键字，说明调用进程同时携带两个仅大小写不同的环境变量。直接在当前终端执行上述 Uvicorn 命令不受影响；启动脚本若使用 `Start-Process`，应只在该脚本进程内合并为单一 `Path`，不要修改业务代码。

`backend/.ffmpeg` 是本机忽略目录，不随 Git 分发。当前机器的 FFmpeg/FFprobe 8.1.2 已验证可调用；新机器如果没有 FFmpeg，不得由开发任务自动下载二进制文件，应由用户在 Windows 手动安装可信发行版，然后选择一种配置方式：

- 将 `ffmpeg.exe` 和 `ffprobe.exe` 加入 PATH；
- 设置 `FFMPEG_BINARY` 与 `FFPROBE_BINARY` 为两个可执行文件的绝对路径；
- 或由用户手动放入 `backend/.ffmpeg/bin/`。

安装后分别运行 `ffmpeg -version`、`ffprobe -version`，或直接运行所配置的绝对路径确认版本。

### 前端脚本

仓库使用 `package-lock.json` 锁定前端依赖。安装和验证：

```powershell
cd frontend
npm.cmd ci --cache .\vite-cache\npm --prefer-offline --no-audit --no-fund
npm.cmd run typecheck
npm.cmd test
npm.cmd run build
npm.cmd run dev
```

`typecheck` 使用完整的 `tsc --noEmit`，没有关闭 TypeScript 检查。生产构建同样先执行 `tsc --noEmit`，再使用 Vite `--configLoader runner`，避免生成 `tsconfig.tsbuildinfo` 或写入 `node_modules/.vite-temp`。`vite-cache/`、`dist/` 和 `node_modules/` 均已被 Git 忽略。

### 测试

后端完整测试：

```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

前端现有测试由 `frontend/scripts/run-tests.mjs` 使用已锁定的 esbuild 打包到操作系统临时目录后逐个执行，结束时删除临时输出：

```powershell
cd frontend
npm.cmd test
```

当前实际结果将在每个阶段完成后重新验证。最近一次基线覆盖上传绑定、裁剪、抽帧、用户 ROI、二维轨迹、CPU 运镜分类、确定性教学、持久化恢复和失败边界；生产构建仍可能报告主 chunk 超过 500kB 的非阻断警告。具体通过数量以本阶段最终报告为准。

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
