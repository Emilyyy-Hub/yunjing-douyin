import * as React from "react";
import { SubjectSelector } from "./SubjectSelector";
import type { Roi } from "../types/analysis";

interface VideoPlayerProps {
  videoUrl: string;
  duration: number;
  roi: Roi | null;
  onDuration: (duration: number) => void;
  onRoiChange: (roi: Roi) => void;
  requireRoiBeforePlayback?: boolean;
}

export function VideoPlayer({ videoUrl, duration, roi, onDuration, onRoiChange, requireRoiBeforePlayback = false }: VideoPlayerProps) {
  const videoRef = React.useRef<HTMLVideoElement | null>(null);
  const [isPlaying, setIsPlaying] = React.useState(false);

  async function togglePlay() {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      await video.play();
      setIsPlaying(true);
    } else {
      video.pause();
      setIsPlaying(false);
    }
  }

  return (
    <div className="panel">
      <div className="section-title">视频预览与主体框选</div>
      <div className="video-shell">
        <video
          ref={videoRef}
          src={videoUrl}
          onLoadedMetadata={(event) => onDuration(event.currentTarget.duration)}
          onPause={() => setIsPlaying(false)}
          onPlay={() => setIsPlaying(true)}
          playsInline
        />
        <SubjectSelector roi={roi} onChange={onRoiChange} />
      </div>
      <div className="video-actions">
        <button type="button" className="secondary-button" onClick={togglePlay} disabled={requireRoiBeforePlayback && !roi}>
          {isPlaying ? "暂停" : "播放"}
        </button>
        {requireRoiBeforePlayback && !roi ? <span>请先在首帧框选人物，再播放检查视频。</span> : null}
        <span>视频时长：{duration ? `${duration.toFixed(1)} 秒` : "读取中"}</span>
      </div>
    </div>
  );
}
