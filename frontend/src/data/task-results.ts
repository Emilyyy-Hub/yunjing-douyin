import { validatePublicGaussianManifest } from "../gaussian-viewer/manifest";
import type { PublicGaussianSampleManifest } from "../gaussian-viewer/types";
import type { AnalysisResult, AnalysisResultManifest, PathPoint, ShotType } from "../types/analysis";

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
