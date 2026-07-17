import { getAnalysisMode } from "../data/analysis-modes";
import type { AnalysisTaskError, AnalysisTaskStatusResponse, FrontendAnalysisDataMode } from "../types/analysis";

interface AnalysisProgressProps {
  mode: FrontendAnalysisDataMode;
  task: AnalysisTaskStatusResponse | null;
  error: AnalysisTaskError | null;
  message: string;
  restored: boolean;
  polling: boolean;
  onRetryQuery: () => void;
  onReset: () => void;
  context?: "analysis" | "practice";
}

const STAGE_LABELS: Record<string, string> = {
  created: "任务已创建",
  queued: "任务已排队",
  validating_video: "正在校验上传视频",
  probing_video: "正在读取真实视频元数据",
  clipping_video: "正在裁剪所选片段",
  extracting_frames: "正在提取视频帧",
  awaiting_roi: "视频预处理完成，等待人物 ROI 初始化",
  validating_roi: "正在校验用户选择的主体 ROI",
  tracking_subject: "正在使用 OpenCV CPU Tracker 逐帧跟踪主体",
  tracking_completed: "二维主体 ROI 跟踪完成",
  analyzing_motion: "正在使用 OpenCV 估计背景运动并进行 CPU 规则分类",
  motion_analysis_completed: "CPU 二维运镜分析完成",
  analyzing_camera: "正在分析相机数据",
  validating_scene_package: "正在验证场景数据",
  converting_coordinates: "正在转换可视化坐标",
  preparing_3dgs_input: "正在准备 3DGS 输入",
  preparing_result: "正在准备结果",
  completed: "任务已完成",
};

export function AnalysisProgress({ mode, task, error, message, restored, polling, onRetryQuery, onReset, context = "analysis" }: AnalysisProgressProps) {
  const definition = getAnalysisMode(mode);
  const progress = task?.progress ?? 0;
  const stage = task ? STAGE_LABELS[task.stage] ?? task.stage : "正在创建任务";
  return (
    <div className="panel progress-panel">
      <div className="scene-header">
        <div className="section-title">{context === "practice" ? "练习评分任务状态" : "后端任务状态"}</div>
        <span className={`mode-badge ${mode}`}>{context === "practice" ? "CPU 规则评分" : definition.badge}</span>
      </div>
      {restored ? <div className="message success">已根据保存的 analysis_id 恢复查询，没有重复创建任务。</div> : null}
      <div className="progress-bar" aria-label="分析进度">
        <div style={{ width: `${progress}%` }} />
      </div>
      <div className="progress-copy">
        <strong>{progress}%</strong>
        <span>{stage}</span>
      </div>
      {task ? <p className="hint">状态：{task.status} · 结果：{task.result_status} · analysis_id：{task.analysis_id}</p> : null}
      {task?.warnings.map((warning) => <div className="message warning" key={warning}>{warning}</div>)}
      {error || message ? (
        <div className="message warning task-error" role="alert">
          <strong>{error?.code ?? "request_error"}</strong>
          <span>{error?.message ?? message}</span>
          {error ? <small>阶段：{STAGE_LABELS[error.stage] ?? error.stage} · 可重试：{error.retryable ? "是" : "否"}</small> : null}
        </div>
      ) : null}
      <div className="scene-controls">
        {(polling || error?.retryable) && task ? (
          <button type="button" className="secondary-button" onClick={onRetryQuery}>重新查询</button>
        ) : null}
        {!polling ? <button type="button" className="secondary-button" onClick={onReset}>返回设置</button> : null}
      </div>
    </div>
  );
}
