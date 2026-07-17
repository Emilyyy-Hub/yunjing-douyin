import type {
  CreateAnalysisTaskRequest,
  FrontendAnalysisDataMode,
  Roi,
} from "../types/analysis";

export interface AnalysisModeDefinition {
  value: FrontendAnalysisDataMode;
  label: string;
  badge: string;
  description: string;
  sourceDescription: string;
  isRealInference: false;
  isRealTraining: false;
}

export const ANALYSIS_MODES: readonly AnalysisModeDefinition[] = [
  {
    value: "mock",
    label: "Mock 演示模式",
    badge: "Mock 演示数据",
    description: "使用后端 Mock Executor 演示任务、路线和结果流程。",
    sourceDescription: "内置教学演示数据，不是当前上传视频的真实视觉推理结果。",
    isRealInference: false,
    isRealTraining: false,
  },
  {
    value: "public_sample",
    label: "公开样例模式",
    badge: "公开预生成样例",
    description: "查询许可已确认的外部预生成 Gaussian 样例。",
    sourceDescription: "不属于当前上传视频；当前仓库没有预设合法样例。",
    isRealInference: false,
    isRealTraining: false,
  },
  {
    value: "user_video_real",
    label: "用户 CPU 分析模式",
    badge: "真实 CPU 二维分析",
    description: "真实处理上传视频，使用用户 ROI、OpenCV 跟踪和可审计规则分析基础运镜。",
    sourceDescription: "使用当前上传视频、用户 ROI 与 CPU OpenCV 二维信号；不是 VGGT、3DGS 或真实三维位姿恢复。",
    isRealInference: false,
    isRealTraining: false,
  },
] as const;

export function getAnalysisMode(mode: FrontendAnalysisDataMode): AnalysisModeDefinition {
  return ANALYSIS_MODES.find((item) => item.value === mode) ?? ANALYSIS_MODES[0];
}

export interface TaskRequestInput {
  mode: FrontendAnalysisDataMode;
  videoId: string;
  sceneId: string;
  startTime: number;
  endTime: number;
  roi: Roi | null;
  question: string;
}

export function buildAnalysisTaskRequest(input: TaskRequestInput): CreateAnalysisTaskRequest {
  if (input.mode === "public_sample") {
    const sceneId = input.sceneId.trim();
    if (!sceneId) throw new Error("请输入已完成许可审核的公开样例 scene_id；当前没有预设样例。");
    return {
      scene_id: sceneId,
      data_mode: "public_sample",
      requested_outputs: ["gaussian_model"],
    };
  }

  if (!input.videoId) throw new Error("请先上传一个 MP4 视频。");
  if (input.mode === "user_video_real") {
    return {
      video_id: input.videoId,
      start_time: input.startTime,
      end_time: input.endTime,
      data_mode: input.mode,
      requested_outputs: ["video_preprocessing", "motion_analysis", "subject_path", "camera_path", "coaching"],
    };
  }
  if (!input.roi) throw new Error("请在视频画面上拖拽框选人物或主体。");
  return {
    video_id: input.videoId,
    start_time: input.startTime,
    end_time: input.endTime,
    roi: input.roi,
    question: input.question,
    data_mode: input.mode,
    requested_outputs: ["analysis_result", "coaching"],
  };
}
