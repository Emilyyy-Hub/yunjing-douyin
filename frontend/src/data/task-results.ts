import { validatePublicGaussianManifest } from "../gaussian-viewer/manifest";
import type { PublicGaussianSampleManifest } from "../gaussian-viewer/types";
import type {
  AnalysisResult,
  AnalysisResultManifest,
  MotionCoaching,
  PathPoint,
  PracticeScoring,
  ShotType,
  VideoPreprocessingResult,
  SubjectTrackingOutput,
  CpuMotionAnalysis,
} from "../types/analysis";

const SHOT_TYPES = new Set<ShotType>(["推镜头", "拉镜头", "横移跟拍", "固定机位"]);

function isPath(value: unknown): value is PathPoint[] {
  return Array.isArray(value) && value.every((point) => {
    if (!point || typeof point !== "object") return false;
    const item = point as Record<string, unknown>;
    return [item.t, item.x, item.y, item.z].every((number) => typeof number === "number" && Number.isFinite(number));
  });
}

export function extractCameraMotionResult(manifest: AnalysisResultManifest): AnalysisResult | null {
  if (!["ready", "partial"].includes(manifest.result_status)) return null;
  const value = manifest.outputs.analysis_result;
  if (!value || typeof value !== "object") return null;
  const result = value as Record<string, unknown>;
  if (
    typeof result.shot_type !== "string"
    || !SHOT_TYPES.has(result.shot_type as ShotType)
    || typeof result.confidence !== "number"
    || result.confidence < 0
    || result.confidence > 1
    || !isPath(result.subject_path)
    || !isPath(result.camera_path)
    || !Array.isArray(result.tips)
    || !result.tips.every((tip) => typeof tip === "string")
    || ![result.safety_warning, result.subject_instruction, result.camera_instruction, result.composition, result.device_advice]
      .every((text) => typeof text === "string")
  ) return null;
  return result as unknown as AnalysisResult;
}

export function extractGaussianResult(manifest: AnalysisResultManifest): PublicGaussianSampleManifest | null {
  if (!["ready", "partial"].includes(manifest.result_status) || manifest.data_mode !== "public_sample") return null;
  const validation = validatePublicGaussianManifest(manifest.outputs.gaussian_sample);
  if (!validation.valid) return null;
  const artifact = manifest.artifacts.find((item) => item.name === "gaussian_model" && item.status === "ready");
  if (!artifact || artifact.url !== validation.manifest.model_url) return null;
  return validation.manifest;
}

export function extractMotionCoaching(manifest: AnalysisResultManifest): MotionCoaching | null {
  const value = manifest.outputs.coaching;
  if (!value || typeof value !== "object") return null;
  const result = value as Record<string, unknown>;
  const provenance = result.provenance as Record<string, unknown> | undefined;
  if (!provenance) return null;
  if (manifest.data_mode === "user_video_real") {
    if (
      provenance.source !== "user_video"
      || provenance.is_mock !== false
      || provenance.coaching_method !== "deterministic_rule_based_coaching"
    ) return null;
  } else if (manifest.data_mode === "mock" && provenance.is_mock !== true) return null;
  if (result.status === "coaching_unavailable") {
    if (
      typeof result.reason_code !== "string"
      || !Array.isArray(result.missing_signals)
      || typeof result.explanation !== "string"
      || typeof result.suggested_action !== "string"
      || !isPath(result.subject_route)
      || !isPath(result.camera_route)
    ) return null;
    return result as unknown as MotionCoaching;
  }
  if (
    result.status !== "ready"
    || typeof result.motion_type !== "string"
    || !Array.isArray(result.shooting_steps)
    || !result.shooting_steps.every((step) => typeof step === "string")
    || !isPath(result.subject_route)
    || !isPath(result.camera_route)
    || !result.composition_target
    || !result.evidence
  ) return null;
  return result as unknown as MotionCoaching;
}

export function extractPracticeScoring(manifest: AnalysisResultManifest): PracticeScoring | null {
  const value = manifest.outputs.practice_scoring as Partial<PracticeScoring> | undefined;
  if (!value || (value.status !== "ready" && value.status !== "score_unavailable")) return null;
  if (typeof value.reference_analysis_id !== "string" || typeof value.practice_video_id !== "string") return null;
  return value as PracticeScoring;
}

export function extractVideoPreprocessing(manifest: AnalysisResultManifest): VideoPreprocessingResult | null {
  const value = manifest.outputs.video_preprocessing;
  if (!value || typeof value !== "object") return null;
  const result = value as Partial<VideoPreprocessingResult>;
  if (
    typeof result.video_id !== "string"
    || !["awaiting_roi", "tracking_completed", "motion_analysis_completed", "analysis_unavailable"].includes(result.processing_status ?? "")
    || typeof result.first_frame !== "string"
    || !result.first_frame.startsWith("/processed/")
    || typeof result.frame_count !== "number"
    || !Array.isArray(result.extracted_frames)
    || result.extracted_frames.length !== result.frame_count
    || !result.extracted_frames.every((url) => typeof url === "string" && url.startsWith("/processed/"))
    || !result.selected_clip
    || !result.video_metadata
  ) return null;
  return result as VideoPreprocessingResult;
}

export function extractSubjectTracking(manifest: AnalysisResultManifest): SubjectTrackingOutput | null {
  const selected = manifest.outputs.selected_roi;
  const track = manifest.outputs.roi_track;
  const summary = manifest.outputs.tracking_summary;
  const processingStatus = manifest.outputs.processing_status;
  const provenance = manifest.outputs.tracking_provenance;
  if (!selected || typeof selected !== "object" || !Array.isArray(track) || !summary || typeof summary !== "object") return null;
  if (processingStatus !== "tracking_completed" && processingStatus !== "analysis_unavailable") return null;
  return {
    selected_roi: selected as SubjectTrackingOutput["selected_roi"],
    roi_track: track as SubjectTrackingOutput["roi_track"],
    tracking_summary: summary as SubjectTrackingOutput["tracking_summary"],
    processing_status: processingStatus,
    tracking_provenance: (provenance && typeof provenance === "object" ? provenance : {}) as Record<string, unknown>,
  };
}

export function extractCpuMotionAnalysis(manifest: AnalysisResultManifest): CpuMotionAnalysis | null {
  if (manifest.data_mode !== "user_video_real") return null;
  const value = manifest.outputs.motion_analysis;
  if (!value || typeof value !== "object") return null;
  const result = value as Record<string, unknown>;
  if (
    !["ready", "analysis_unavailable"].includes(String(result.status))
    || typeof result.motion_type !== "string"
    || typeof result.confidence !== "number"
    || result.confidence < 0
    || result.confidence > 1
    || result.confidence_semantics !== "rule_signal_consistency_not_ml_probability"
  ) return null;
  const subjectPath = manifest.outputs.subject_path;
  const cameraPath = manifest.outputs.camera_path;
  if (!isPath(subjectPath) || !isPath(cameraPath)) {
    if (result.status !== "analysis_unavailable") return null;
  }
  return {
    ...(result as unknown as CpuMotionAnalysis),
    subject_path: isPath(subjectPath) ? subjectPath : [],
    camera_path: isPath(cameraPath) ? cameraPath : [],
    provenance: (manifest.outputs.motion_analysis_provenance ?? {}) as Record<string, unknown>,
    warnings: manifest.warnings,
  };
}
