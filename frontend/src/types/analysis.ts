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

export type AnalysisTaskStatus = "pending" | "running" | "awaiting_input" | "succeeded" | "failed" | "cancelled";
export type AnalysisTaskType = "motion_analysis" | "practice_scoring";

export type AnalysisTaskStage =
  | "created"
  | "queued"
  | "validating_video"
  | "probing_video"
  | "clipping_video"
  | "extracting_frames"
  | "awaiting_roi"
  | "validating_roi"
  | "tracking_subject"
  | "tracking_completed"
  | "analyzing_motion"
  | "motion_analysis_completed"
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
  | "internal_error"
  | "video_not_found"
  | "video_invalid"
  | "clip_invalid"
  | "ffmpeg_unavailable"
  | "ffprobe_unavailable"
  | "clipping_failed"
  | "frame_extraction_failed"
  | "output_unavailable"
  | "roi_invalid"
  | "roi_conflict"
  | "tracker_unavailable"
  | "tracking_failed"
  | "motion_analysis_failed";

export interface AnalysisTaskError {
  code: AnalysisTaskErrorCode;
  message: string;
  stage: AnalysisTaskStage;
  retryable: boolean;
  details?: Record<string, unknown>;
}

export interface CreateAnalysisTaskRequest {
  task_type?: AnalysisTaskType;
  video_id?: string;
  scene_id?: string;
  reference_analysis_id?: string;
  practice_video_id?: string;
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
  task_type?: AnalysisTaskType;
  video_id?: string | null;
  roi?: Roi | null;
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
  errors?: Array<Record<string, unknown>>;
  generated_at: string;
}

export interface VideoPreprocessingResult {
  video_id: string;
  source_video: { url: string };
  selected_clip: { start_time: number; end_time: number; duration: number; url: string };
  video_metadata: { duration: number; width: number; height: number; fps: number; codec?: string | null };
  extracted_frames: string[];
  first_frame: string;
  frame_count: number;
  frame_interval?: number;
  processing_status: "awaiting_roi" | "tracking_completed" | "motion_analysis_completed" | "analysis_unavailable";
  provenance: Record<string, unknown>;
  warnings: string[];
  errors: Array<Record<string, unknown>>;
}

export interface SubmitSubjectRoiRequest extends Roi {
  video_id: string;
  frame_index: 0;
  coordinate_space: "normalized_top_left";
}

export interface RoiTrackSample {
  frame_index: number;
  timestamp: number;
  bbox: Roi | null;
  tracking_status: "tracked" | "lost" | "invalid";
}

export interface TrackingSummary {
  status: "tracking_completed" | "analysis_unavailable";
  reason_code: "insufficient_tracking_coverage" | null;
  total_frame_count: number;
  tracked_frame_count: number;
  lost_frame_count: number;
  tracking_coverage: number;
  minimum_tracking_coverage: number;
  longest_lost_run: number;
  tracker_name: string;
  opencv_version: string;
}

export interface SubjectTrackingOutput {
  selected_roi: SubmitSubjectRoiRequest & { analysis_id: string };
  roi_track: RoiTrackSample[];
  tracking_summary: TrackingSummary;
  processing_status: "tracking_completed" | "analysis_unavailable";
  tracking_provenance: Record<string, unknown>;
}

export type CpuMotionType = "push_in" | "pull_out" | "lateral_follow" | "static_camera" | "unavailable";

export interface CpuMotionAnalysis {
  status: "ready" | "analysis_unavailable";
  reason_code: string | null;
  motion_type: CpuMotionType;
  confidence: number;
  confidence_semantics: "rule_signal_consistency_not_ml_probability";
  subject_scale_change?: number;
  background_scale_change?: number;
  background_translation?: { x: number; y: number };
  movement_direction?: string;
  subject_path: PathPoint[];
  camera_path: PathPoint[];
  provenance: Record<string, unknown>;
  warnings: string[];
}

export interface MotionCoachingReady {
  status: "ready";
  motion_type: ShotType | Exclude<CpuMotionType, "unavailable">;
  confidence: number;
  subject_route: PathPoint[];
  camera_route: PathPoint[];
  composition_target: {
    center_x: number;
    center_y: number;
    tolerance_x: number;
    tolerance_y: number;
    description: string;
  };
  subject_scale_change: "increase" | "decrease" | "stable" | number;
  movement_direction: string;
  speed_and_rhythm: string | {
    duration_seconds: number;
    mean_subject_speed: number;
    peak_subject_speed: number;
    mean_absolute_acceleration: number;
    summary: string;
  };
  shooting_steps: string[];
  common_mistakes: string[];
  equipment_tips: string[];
  safety_notes: string[];
  evidence: Record<string, unknown>;
  provenance: Record<string, unknown>;
  warnings: string[];
}

export interface MotionCoachingUnavailable {
  status: "coaching_unavailable";
  reason_code: string;
  missing_signals: string[];
  explanation: string;
  suggested_action: string;
  motion_type: CpuMotionType;
  confidence: number;
  subject_route: PathPoint[];
  camera_route: PathPoint[];
  provenance: Record<string, unknown>;
  warnings: string[];
}

export type MotionCoaching = MotionCoachingReady | MotionCoachingUnavailable;

export interface PracticeIssueSegment {
  start_time: number;
  end_time: number;
  issue_type: string;
  severity: "low" | "medium" | "high";
  explanation: string;
  evidence?: Record<string, unknown>;
  correction: string;
}

export interface PracticeScoreReady {
  status: "ready";
  reference_analysis_id: string;
  practice_video_id: string;
  stability_score: number;
  subject_centering_score: number;
  subject_scale_score: number;
  movement_direction_score: number;
  rhythm_score: number;
  overall_score: number;
  metric_weights: Record<string, number>;
  scoring_evidence?: Record<string, unknown>;
  issue_segments: PracticeIssueSegment[];
  strengths: string[];
  weaknesses: string[];
  improvement_actions: string[];
  warnings: string[];
  provenance: Record<string, unknown>;
  errors?: Array<Record<string, unknown>>;
}

export interface PracticeScoreUnavailable {
  status: "score_unavailable";
  reason_code: string;
  missing_signals: string[];
  explanation: string;
  suggested_action: string;
  reference_analysis_id: string;
  practice_video_id: string;
  overall_score: null;
  stability_score?: null;
  subject_centering_score?: null;
  subject_scale_score?: null;
  movement_direction_score?: null;
  rhythm_score?: null;
  metric_weights: Record<string, number>;
  scoring_evidence?: Record<string, unknown>;
  issue_segments: [];
  strengths: [];
  weaknesses: [];
  improvement_actions: [];
  warnings: string[];
  provenance: Record<string, unknown>;
  errors?: Array<Record<string, unknown>>;
}

export type PracticeScoring = PracticeScoreReady | PracticeScoreUnavailable;
