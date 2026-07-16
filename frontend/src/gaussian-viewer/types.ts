export const SUPPORTED_GAUSSIAN_FORMATS = ["ply", "splat", "ksplat"] as const;

export type GaussianFormat = (typeof SUPPORTED_GAUSSIAN_FORMATS)[number];

export type GaussianDataMode =
  | "mock"
  | "public_sample"
  | "offline_real_sample"
  | "user_video_real";

export interface GaussianViewerConfig {
  autoLoad: false;
  sampleUrl: null;
}

export interface PublicGaussianSampleManifest {
  schema_version: string;
  scene_id: string;
  status: "completed";
  provider: string;
  data_mode: "public_sample";
  source: string;
  source_url: string;
  asset_license: string;
  redistribution_allowed: boolean;
  data_nature: "external_pre_generated_gaussian";
  format: GaussianFormat;
  file_size_bytes: number;
  model_url: string;
  is_real_training: false;
  is_user_video: false;
  is_current_upload_result: false;
  vggt_real_inference_enabled: false;
  user_video_3dgs_training_enabled: false;
}

export interface GaussianViewerResource {
  readonly modelUrl: string;
  resetView(): void;
  dispose(): Promise<void>;
}

export type GaussianViewerStatus =
  | "unconfigured"
  | "ready"
  | "loading"
  | "success"
  | "failed"
  | "unsupported";

export type ManifestValidationResult =
  | { valid: true; manifest: PublicGaussianSampleManifest }
  | { valid: false; status: "unconfigured" | "failed" | "unsupported"; message: string };
