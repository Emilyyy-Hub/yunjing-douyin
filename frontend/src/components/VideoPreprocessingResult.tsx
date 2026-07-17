import * as React from "react";
import { validateNormalizedRoi } from "../data/roi-selection";
import type { Roi, SubjectTrackingOutput, SubmitSubjectRoiRequest, VideoPreprocessingResult as VideoPreprocessingData } from "../types/analysis";
import { SubjectSelector } from "./SubjectSelector";

interface VideoPreprocessingResultProps {
  result: VideoPreprocessingData;
  analysisId: string;
  tracking: SubjectTrackingOutput | null;
  submitError: string;
  onSubmitRoi: (analysisId: string, request: SubmitSubjectRoiRequest) => Promise<void>;
  onReset: () => void;
}

export function VideoPreprocessingResult({ result, analysisId, tracking, submitError, onSubmitRoi, onReset }: VideoPreprocessingResultProps) {
  const [roi, setRoi] = React.useState<Roi | null>(tracking?.selected_roi ?? null);
  const [localError, setLocalError] = React.useState("");
  const [submitting, setSubmitting] = React.useState(false);
  const awaitingRoi = result.processing_status === "awaiting_roi" && !tracking;

  async function startTracking() {
    const validation = validateNormalizedRoi(roi, result.video_metadata.width, result.video_metadata.height);
    if (validation) {
      setLocalError(validation);
      return;
    }
    setLocalError("");
    setSubmitting(true);
    await onSubmitRoi(analysisId, {
      video_id: result.video_id,
      frame_index: 0,
      coordinate_space: "normalized_top_left",
      ...roi!,
    });
    setSubmitting(false);
  }

  return (
    <section className="panel preprocessing-result">
      <div className="section-title">真实视频预处理完成</div>
      <div className="message success">{awaitingRoi ? "已完成 FFmpeg 预处理。请在真实首帧拖拽框选主体。" : "真实主体跟踪已经结束。"}</div>
      <div className="roi-image-shell">
        <img className="preprocessing-first-frame" src={result.first_frame} alt="所选片段的真实首帧" draggable={false} />
        {awaitingRoi ? <SubjectSelector roi={roi} onChange={(next) => { setRoi(next); setLocalError(""); }} /> : null}
        {!awaitingRoi && roi ? <div className="roi-readonly-box" style={{ left: `${roi.x * 100}%`, top: `${roi.y * 100}%`, width: `${roi.width * 100}%`, height: `${roi.height * 100}%` }} /> : null}
      </div>
      <dl className="gaussian-truth-grid">
        <div><dt>video_id</dt><dd>{result.video_id}</dd></div>
        <div><dt>处理状态</dt><dd>{result.processing_status}</dd></div>
        <div><dt>片段范围</dt><dd>{result.selected_clip.start_time}s – {result.selected_clip.end_time}s</dd></div>
        <div><dt>抽取帧数</dt><dd>{result.frame_count}</dd></div>
        <div><dt>分辨率</dt><dd>{result.video_metadata.width} × {result.video_metadata.height}</dd></div>
        <div><dt>帧率</dt><dd>{result.video_metadata.fps} fps</dd></div>
      </dl>
      {tracking ? (
        <dl className="gaussian-truth-grid">
          <div><dt>Tracker</dt><dd>{tracking.tracking_summary.tracker_name}</dd></div>
          <div><dt>OpenCV</dt><dd>{tracking.tracking_summary.opencv_version}</dd></div>
          <div><dt>跟踪覆盖率</dt><dd>{(tracking.tracking_summary.tracking_coverage * 100).toFixed(1)}%</dd></div>
          <div><dt>跟踪/总帧数</dt><dd>{tracking.tracking_summary.tracked_frame_count}/{tracking.tracking_summary.total_frame_count}</dd></div>
          <div><dt>丢失帧</dt><dd>{tracking.tracking_summary.lost_frame_count}</dd></div>
          <div><dt>最长连续丢失</dt><dd>{tracking.tracking_summary.longest_lost_run}</dd></div>
        </dl>
      ) : null}
      {tracking?.processing_status === "analysis_unavailable" ? <div className="message warning">跟踪覆盖率不足，结果不可用于后续运镜分析。</div> : null}
      {localError || submitError ? <div className="message warning" role="alert">{localError || submitError}</div> : null}
      <p className="hint">当前只生成二维 ROI 轨迹，未进行运镜分类、camera_path 推断、教学生成或三维重建。</p>
      <div className="scene-controls">
        {awaitingRoi ? <button type="button" className="secondary-button" onClick={() => { setRoi(null); setLocalError(""); }}>重新框选</button> : null}
        {awaitingRoi ? <button type="button" className="primary-button" disabled={submitting || !roi} onClick={() => { void startTracking(); }}>{submitting ? "正在提交…" : "开始跟踪"}</button> : null}
        {!awaitingRoi ? <button type="button" className="primary-button" onClick={onReset}>返回设置</button> : null}
      </div>
    </section>
  );
}
