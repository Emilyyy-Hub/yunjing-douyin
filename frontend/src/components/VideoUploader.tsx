import * as React from "react";
import { uploadVideo } from "../api/client";
import type { VideoUploadResponse } from "../types/analysis";

interface VideoUploaderProps {
  onVideoSelected: (file: File, response: VideoUploadResponse) => void;
  onError: (message: string) => void;
  label?: string;
  hint?: string;
}

const MAX_FILE_SIZE_MB = 200;

export function VideoUploader({
  onVideoSelected,
  onError,
  label = "上传本地视频",
  hint = "支持 MP4，文件会保存到本地 FastAPI 服务。",
}: VideoUploaderProps) {
  const [uploading, setUploading] = React.useState(false);

  async function handleChange(event: React.ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file) return;

    if (file.type !== "video/mp4") {
      onError("当前原型仅支持 MP4 视频，请重新选择文件。");
      event.target.value = "";
      return;
    }

    if (file.size > MAX_FILE_SIZE_MB * 1024 * 1024) {
      onError(`视频文件不能超过 ${MAX_FILE_SIZE_MB}MB。`);
      event.target.value = "";
      return;
    }

    onError("");
    setUploading(true);
    try {
      const response = await uploadVideo(file);
      onVideoSelected(file, response);
    } catch (error) {
      onError(error instanceof Error ? error.message : "视频上传失败，请稍后重试。");
      event.target.value = "";
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className="upload-panel">
      <label className="upload-button">
        {uploading ? "上传中..." : label}
        <input type="file" accept="video/mp4" onChange={handleChange} disabled={uploading} />
      </label>
      <p className="hint">{hint}</p>
    </div>
  );
}
