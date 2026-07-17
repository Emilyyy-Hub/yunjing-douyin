
# 同款运镜教练

同款运镜教练是一个视觉 + 语音多模态创作训练助手。第一版聚焦最小可交互 MVP：让用户上传或选择短视频，框选主体，提出“这个镜头怎么拍”的问题，并获得基础运镜类型、人物路线、摄影机路线、轻量 3D 演示和手机拍摄步骤。

## 项目定位

本项目帮助短视频创作者从“看懂好看的镜头”进一步理解：

- 这个镜头属于什么基础运镜类型；
- 人物如何移动；
- 摄影者或手机如何移动；
- 只有手机时如何完成类似拍摄；
- 如何用安全、可执行的方式练习。

第一版只输出教学意义上的“可执行近似路线”，不追求厘米级真实相机轨迹，也不提供一键复刻原视频能力。

## MVP 核心闭环

```text
上传或选择视频
  -> 选择 3～10 秒片段
  -> 在第一帧框选人物或主体
  -> 语音或文字提问
  -> 系统分析基础运镜类型
  -> 返回人物路线和摄影机路线
  -> Three.js 播放轻量 3D 动画
  -> 显示手机拍摄步骤和安全提示
```

## 第一版范围

必须包含：

- 本地 MP4 上传或内置样例视频，二者至少支持一种，具体取舍待确认；
- 视频预览、播放、暂停、时长显示和第一帧获取；
- 3～10 秒片段选择；
- 第一帧主体矩形框选，使用 0～1 比例坐标；
- 文字提问，并保留语音输入入口；
- 四类基础运镜识别：推镜头、拉镜头、横移跟拍、固定机位；
- 分析进度展示；
- `subject_path` 和 `camera_path` 路线数据；
- Three.js 路线动画；
- 手机拍摄步骤、构图建议和安全提示；
- Mock 模式，用于保证演示闭环稳定。

暂不包含：

- 抖音链接解析、抖音账号登录或真实抖音接口；
- 用户账号、数据库、支付、排行榜、社区和训练营；
- 真人三维建模、厘米级相机轨迹恢复、完整 SLAM；
- VGGT、COLMAP、MASt3R-SLAM、SAM2、CoTracker 等复杂模型的第一版强依赖；
- 外貌、身材、颜值、性别气质评价；
- 自动一键复刻原视频；
- 高并发和复杂云部署。

## 文档索引

- [docs/PRD.md](docs/PRD.md)：产品需求、目标用户、功能范围和边界。
- [docs/MVP.md](docs/MVP.md)：第一版 MVP 闭环、验收标准和不做事项。
- [docs/USER_FLOW.md](docs/USER_FLOW.md)：首页、视频设置、提问、结果页的用户流程。
- [docs/API_CONTRACT.md](docs/API_CONTRACT.md)：视频上传与分析接口契约。
- [docs/TASKS.md](docs/TASKS.md)：按依赖和优先级排列的开发任务。
- [docs/3DGS_SCAFFOLD.md](docs/3DGS_SCAFFOLD.md)：3DGS 工程接口、真实输入验证和 manifest 边界。
- [docs/3DGS_VIEWER.md](docs/3DGS_VIEWER.md)：Gaussian Viewer 接入、公开样例真实性边界和验证状态。
- [docs/SCENE_PACKAGE_CONTRACT.md](docs/SCENE_PACKAGE_CONTRACT.md)：VGGT → Canonical Scene Package → 3DGS Adapter RC1 数据契约。
- [docs/OPENCV_THREEJS_ADAPTER.md](docs/OPENCV_THREEJS_ADAPTER.md)：Canonical OpenCV 相机到 Three.js 显示世界的坐标与轨迹转换。
- [docs/PRACTICE_SCORING.md](docs/PRACTICE_SCORING.md)：CPU 目标运镜教学、练习 ROI 跟踪、固定权重评分和不可评分边界。
- [AGENTS.md](AGENTS.md)：Codex 后续开发规则、边界和禁止事项。

## 当前阶段

当前仅完成第一阶段：开发文档与结构确认。不编写前端、后端或算法代码，不安装依赖，不接入第三方模型。

# yunjing-douyin

## 增强工程边界状态

仓库当前还包含 FFmpeg 抽帧、受保护的 VGGT 接入骨架、3DGS Provider
骨架、Gaussian Splat Viewer，以及候选冻结的
`VGGT → Canonical Scene Package → 3DGS Adapter` RC1 数据契约。这些工程
边界不代表本机已经完成真实 VGGT 推理或用户视频 3DGS 训练。契约说明见
[`docs/SCENE_PACKAGE_CONTRACT.md`](docs/SCENE_PACKAGE_CONTRACT.md)。

后端还提供基于原子 JSON 文件的最小分析任务状态与结果接口。当前只有
Mock Executor 能完成任务；公开样例未配置，真实 Executor 未启用，二者均会
返回明确失败状态且不会静默回退 Mock。接口见 [`docs/API_CONTRACT.md`](docs/API_CONTRACT.md)。

前端现已统一通过该任务接口创建、轮询和恢复查询，并明确区分 Mock 演示、
公开预生成样例和用户真实计算三种模式。页面刷新只恢复已保存的
`analysis_id`，不会重复创建任务；Viewer 只加载结果 manifest 中实际标记为
可用且通过校验的资源。该接入不代表真实 VGGT 或用户视频 3DGS 已启用。

