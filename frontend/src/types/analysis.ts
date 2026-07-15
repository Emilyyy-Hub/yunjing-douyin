export type AnalysisStatus = "processing" | "completed" | "failed";

export type ShotType = "推镜头" | "拉镜头" | "横移跟拍" | "固定机位";

export interface Roi {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface PathPoint {
  t: number;
  x: number;
  y: number;
  z: number;
}

export interface AnalysisResult {
  shot_type: ShotType;
  confidence: number;
  subject_path: PathPoint[];
  camera_path: PathPoint[];
  tips: string[];
  safety_warning: string;
  subject_instruction: string;
  camera_instruction: string;
  composition: string;
  device_advice: string;
}

export interface CompletedAnalysisResponse {
  analysis_id: string;
  status: "completed";
  result: AnalysisResult;
}

export interface ProcessingAnalysisResponse {
  analysis_id: string;
  status: "processing";
  progress: number;
  stage: string;
}

export interface FailedAnalysisResponse {
  analysis_id: string;
  status: "failed";
  message: string;
}

export type AnalysisResponse =
  | CompletedAnalysisResponse
  | ProcessingAnalysisResponse
  | FailedAnalysisResponse;

export interface VideoUploadResponse {
  video_id: string;
  duration: number;
  preview_url: string;
}
