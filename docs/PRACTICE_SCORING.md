# 目标运镜教学与练习评分

## 当前边界

本功能是 CPU 规则分析，不运行 VGGT、COLMAP 或 3DGS，也不从二维视频声称恢复真实三维摄影机位姿。目标运镜可来自现有 Camera Motion 结果；如果参考结果为 Mock，教学内容和页面必须继续明确标记为 Mock。

## 流程

```text
Camera Motion 结果
  -> 规则生成 coaching
  -> 上传练习 MP4
  -> 首帧手工初始化人物 ROI
  -> POST /api/analyze 创建 practice_scoring 任务
  -> FFmpeg 以 0.2 秒间隔抽取 3～10 秒片段
  -> OpenCV MIL Tracker 生成练习视频自身 ROI 轨迹
  -> 背景特征点光流估计全局画面运动
  -> 与参考路线和构图目标比较
  -> 原任务状态/结果 API 返回评分报告
```

`practice_analysis_id` 由前端独立保存在 localStorage。刷新后只恢复查询，不重复创建任务；恢复结果必须仍绑定当前 `reference_analysis_id`。任务进入终态或组件卸载后停止轮询。

## 固定指标与权重

- `stability_score`: 0.25。对背景光流去除 5 个样本的低频趋势后计算高频残差，保留正常横移、推进和跟随趋势。
- `subject_centering_score`: 0.20。比较练习 ROI 中心和参考首帧 ROI 派生的 `composition_target`。
- `subject_scale_score`: 0.20。比较 ROI 面积变化与目标运镜要求的增大、减小或稳定趋势。
- `movement_direction_score`: 0.20。比较参考主体路线与练习 ROI 位移方向；固定路线则惩罚不必要位移。
- `rhythm_score`: 0.15。比较归一化速度曲线的加速、匀速和减速形状。

总分固定为五项分数与上述权重的加权和，保留一位小数。阈值、平滑窗口、最低覆盖率和问题片段合并规则全部位于 `backend/app/practice/scoring.py` 与 `tracking.py` 的命名常量中。

## 不可评分

下列任一条件成立时返回 `status=score_unavailable`，且 `overall_score=null`：

- OpenCV CPU 运行时或 Tracker 不可用；
- 练习片段无法由 FFmpeg 抽帧；
- 未初始化 ROI；
- ROI 跟踪覆盖率低于 65%；
- 背景运动覆盖率低于 50%；
- 缺少参考人物/摄影机路线、构图目标、主体大小目标或速度曲线。

不可用结果不会复制参考 Mock 轨迹，也不会生成固定、随机或部分加权总分。
