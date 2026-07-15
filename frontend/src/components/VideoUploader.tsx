import * as React from "react";

interface VideoUploaderProps {
  onVideoSelected: (file: File, url: string) => void;
  onError: (message: string) => void;
}

const MAX_FILE_SIZE_MB = 200;

export function VideoUploader({ onVideoSelected, onError }: VideoUploaderProps) {
  function handleChange(event: React.ChangeEvent<HTMLInputElement>) {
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
    onVideoSelected(file, URL.createObjectURL(file));
  }

  return (
    <div className="upload-panel">
      <label className="upload-button">
        上传本地视频
        <input type="file" accept="video/mp4" onChange={handleChange} />
      </label>
      <p className="hint">支持 MP4，当前 Mock 原型限制单个文件不超过 {MAX_FILE_SIZE_MB}MB。</p>
    </div>
  );
}
