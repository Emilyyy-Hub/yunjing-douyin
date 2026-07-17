import type { VideoPreprocessingResult as VideoPreprocessingData } from "../types/analysis";

interface VideoPreprocessingResultProps {
  result: VideoPreprocessingData;
  onReset: () => void;
}

export function VideoPreprocessingResult({ result, onReset }: VideoPreprocessingResultProps) {
  return (
    <section className="panel preprocessing-result">
      <div className="section-title">真实视频预处理完成</div>
      <div className="message success">已完成 FFmpeg 裁剪和真实帧序列抽取。下一步需要在首帧初始化人物 ROI。</div>
      <img className="preprocessing-first-frame" src={result.first_frame} alt="所选片段的真实首帧" />
      <dl className="gaussian-truth-grid">
        <div><dt>video_id</dt><dd>{result.video_id}</dd></div>
        <div><dt>处理状态</dt><dd>{result.processing_status}</dd></div>
        <div><dt>片段范围</dt><dd>{result.selected_clip.start_time}s – {result.selected_clip.end_time}s</dd></div>
        <div><dt>抽取帧数</dt><dd>{result.frame_count}</dd></div>
        <div><dt>分辨率</dt><dd>{result.video_metadata.width} × {result.video_metadata.height}</dd></div>
        <div><dt>帧率</dt><dd>{result.video_metadata.fps} fps</dd></div>
      </dl>
      <p className="hint">当前未进行人物跟踪、运镜分类、教学生成、练习评分或三维重建。</p>
      <button type="button" className="primary-button" onClick={onReset}>返回并准备 ROI</button>
    </section>
  );
}
