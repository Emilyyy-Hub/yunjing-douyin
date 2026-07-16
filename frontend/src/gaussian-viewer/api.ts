import type { PublicGaussianSampleManifest } from "./types";

const SCENE_ID_PATTERN = /^[a-z0-9][a-z0-9_-]{0,63}$/;

export async function fetchPublicGaussianSample(
  sceneId: string,
  signal?: AbortSignal,
): Promise<PublicGaussianSampleManifest> {
  if (!SCENE_ID_PATTERN.test(sceneId)) {
    throw new Error("公开 Gaussian 样例 ID 无效。");
  }
  const response = await fetch(`/api/gaussian/samples/${encodeURIComponent(sceneId)}`, { signal });
  if (!response.ok) {
    let message = response.status === 404 ? "公开 Gaussian 样例尚未配置。" : "公开 Gaussian 样例 manifest 加载失败。";
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) message = payload.detail;
    } catch {
      // Preserve the safe default message.
    }
    throw new Error(message);
  }
  return response.json() as Promise<PublicGaussianSampleManifest>;
}
