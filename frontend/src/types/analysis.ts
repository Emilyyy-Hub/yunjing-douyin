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

export type AnalysisTaskStatus = "pending" | "running" | "succeeded" | "failed" | "cancelled";

export type AnalysisTaskStage =
  | "created"
  | "queued"
  | "extracting_frames"
  | "analyzing_camera"
  | "validating_scene_package"
  | "converting_coordinates"
  | "preparing_3dgs_input"
  | "preparing_result"
  | "completed";

export type AnalysisResultStatus = "unavailable" | "partial" | "ready" | "invalid";
export type AnalysisDataMode = "mock" | "public_sample" | "offline_real_sample" | "user_video_real";
export type FrontendAnalysisDataMode = Extract<AnalysisDataMode, "mock" | "public_sample" | "user_video_real">;

export type AnalysisTaskErrorCode =
  | "input_unavailable"
  | "runtime_unavailable"
  | "sample_unavailable"
  | "schema_invalid"
  | "convention_unverified"
  | "result_not_ready"
  | "task_not_found"
  | "task_interrupted"
  | "internal_error";

export interface AnalysisTaskError {
  code: AnalysisTaskErrorCode;
  message: string;
  stage: AnalysisTaskStage;
  retryable: boolean;
}

export interface CreateAnalysisTaskRequest {
  video_id?: string;
  scene_id?: string;
  start_time?: number;
  end_time?: number;
  roi?: Roi;
  question?: string;
  data_mode?: AnalysisDataMode;
  requested_outputs?: string[];
}

export interface CreateAnalysisTaskResponse {
  analysis_id: string;
  status: "pending";
}

export interface AnalysisTaskStatusResponse {
  analysis_id: string;
  status: AnalysisTaskStatus;
  stage: AnalysisTaskStage;
  progress: number;
  data_mode: AnalysisDataMode;
  result_status: AnalysisResultStatus;
  warnings: string[];
  error: AnalysisTaskError | null;
  updated_at: string;
}

export interface AnalysisTaskProvenance {
  source: string;
  data_mode: AnalysisDataMode;
  is_real_inference: boolean;
  is_real_training: boolean;
  is_user_video: boolean;
  is_current_upload_result: boolean;
}

export interface AnalysisResultArtifact {
  name: string;
  status: AnalysisResultStatus;
  url: string;
}

export interface AnalysisResultManifest {
  schema_version: "1.0";
  analysis_id: string;
  result_status: "ready" | "partial";
  data_mode: AnalysisDataMode;
  requested_outputs: string[];
  outputs: Record<string, unknown>;
  artifacts: AnalysisResultArtifact[];
  provenance: AnalysisTaskProvenance;
  warnings: string[];
  generated_at: string;
}
