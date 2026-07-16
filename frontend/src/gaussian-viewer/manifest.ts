import {
  SUPPORTED_GAUSSIAN_FORMATS,
  type GaussianFormat,
  type ManifestValidationResult,
  type PublicGaussianSampleManifest,
} from "./types";

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isSafeUrl(value: unknown, allowRelative = false): value is string {
  if (typeof value !== "string" || !value.trim()) return false;
  const candidate = value.trim();
  if (allowRelative && candidate.startsWith("/") && !candidate.startsWith("//")) {
    return !candidate.includes("\\") && !candidate.split("/").includes("..");
  }
  try {
    const url = new URL(candidate);
    return url.protocol === "https:" && !url.username && !url.password;
  } catch {
    return false;
  }
}

function hasGaussianExtension(url: string, format: GaussianFormat) {
  try {
    const pathname = new URL(url, "https://relative.invalid").pathname;
    return pathname.toLowerCase().endsWith(`.${format}`);
  } catch {
    return false;
  }
}

export function validatePublicGaussianManifest(value: unknown): ManifestValidationResult {
  if (value === null || value === undefined) {
    return {
      valid: false,
      status: "unconfigured",
      message: "尚未配置经过许可审核的 Gaussian 样例。",
    };
  }
  if (!isRecord(value)) {
    return { valid: false, status: "failed", message: "Gaussian manifest 不是有效对象。" };
  }
  if (!("data_mode" in value)) {
    return { valid: false, status: "failed", message: "Gaussian manifest 缺少 data_mode。" };
  }
  if (typeof value.format !== "string" || !SUPPORTED_GAUSSIAN_FORMATS.includes(value.format as GaussianFormat)) {
    return { valid: false, status: "unsupported", message: "Gaussian 文件格式不受支持。" };
  }

  const requiredStrings = [
    "schema_version",
    "scene_id",
    "provider",
    "source",
    "asset_license",
  ] as const;
  if (requiredStrings.some((key) => typeof value[key] !== "string" || !value[key].trim())) {
    return { valid: false, status: "failed", message: "Gaussian manifest 缺少必要来源信息。" };
  }
  if (
    value.status !== "completed" ||
    value.data_mode !== "public_sample" ||
    value.data_nature !== "external_pre_generated_gaussian"
  ) {
    return { valid: false, status: "failed", message: "Gaussian manifest 的状态或数据模式无效。" };
  }
  if (
    value.is_real_training !== false ||
    value.is_user_video !== false ||
    value.is_current_upload_result !== false ||
    value.vggt_real_inference_enabled !== false ||
    value.user_video_3dgs_training_enabled !== false
  ) {
    return { valid: false, status: "failed", message: "公开样例包含不真实的用户视频或训练标识。" };
  }
  if (
    typeof value.redistribution_allowed !== "boolean" ||
    typeof value.file_size_bytes !== "number" ||
    !Number.isFinite(value.file_size_bytes) ||
    value.file_size_bytes <= 0 ||
    !isSafeUrl(value.source_url) ||
    !isSafeUrl(value.model_url, true)
  ) {
    return { valid: false, status: "failed", message: "Gaussian manifest 的许可、大小或 URL 无效。" };
  }

  const format = value.format as GaussianFormat;
  if (!hasGaussianExtension(value.model_url, format)) {
    return { valid: false, status: "unsupported", message: "模型 URL 后缀与 Gaussian 格式不一致。" };
  }
  return { valid: true, manifest: value as unknown as PublicGaussianSampleManifest };
}
