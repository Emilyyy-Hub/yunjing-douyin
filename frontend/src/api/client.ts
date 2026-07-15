import type { VideoUploadResponse } from "../types/analysis";

export async function uploadVideo(file: File): Promise<VideoUploadResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch("/api/videos", {
    method: "POST",
    body: formData
  });

  if (!response.ok) {
    let message = "视频上传失败，请稍后重试。";
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) message = payload.detail;
    } catch {
      // Keep the default user-facing message.
    }
    throw new Error(message);
  }

  return response.json() as Promise<VideoUploadResponse>;
}
