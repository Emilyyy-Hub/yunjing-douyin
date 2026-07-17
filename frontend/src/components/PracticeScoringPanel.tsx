import * as React from "react";
import { extractPracticeScoring } from "../data/task-results";
import { usePracticeScoringTaskFlow } from "../hooks/usePracticeScoringTaskFlow";
import type { Roi, VideoUploadResponse } from "../types/analysis";
import { AnalysisProgress } from "./AnalysisProgress";
import { PracticeScoreReport } from "./PracticeScoreReport";
import { VideoPlayer } from "./VideoPlayer";
import { VideoUploader } from "./VideoUploader";

export function PracticeScoringPanel({ referenceAnalysisId }: { referenceAnalysisId: string }) {
  const [practiceVideoId, setPracticeVideoId] = React.useState("");
  const [videoUrl, setVideoUrl] = React.useState("");
  const [duration, setDuration] = React.useState(0);
  const [roi, setRoi] = React.useState<Roi | null>(null);
  const [message, setMessage] = React.useState("");
  const flow = usePracticeScoringTaskFlow(referenceAnalysisId);

  React.useEffect(() => { void flow.resume(); }, [flow.resume]);

  function handleSelected(_file: File, response: VideoUploadResponse) {
    setPracticeVideoId(response.video_id);
    setVideoUrl(response.preview_url);
    setDuration(response.duration);
    setRoi(null);
    setMessage("练习视频上传成功，请在首帧框选人物。评分使用该视频自身信号。");
    flow.reset();
  }

  function startScoring() {
    if (!practiceVideoId || !videoUrl) { setMessage("请先上传练习 MP4 视频。"); return; }
    if (duration < 3) { setMessage("练习视频必须至少 3 秒。"); return; }
    if (!roi) { setMessage("请在练习视频首帧框选人物 ROI。"); return; }
    setMessage("");
    void flow.start({
      task_type: "practice_scoring",
      reference_analysis_id: referenceAnalysisId,
      practice_video_id: practiceVideoId,
      start_time: 0,
      end_time: Math.min(10, Number(duration.toFixed(3))),
      roi,
      data_mode: "user_video_real",
      requested_outputs: ["practice_scoring"],
    });
  }

  const scoring = flow.result ? extractPracticeScoring(flow.result) : null;
  return (
    <section className="practice-flow">
      <div className="panel practice-heading">
        <div className="section-title">上传练习视频并评分</div>
        <p>选择当前运镜结果作为参考，上传自己拍摄的 3～10 秒练习片段。首帧 ROI 会初始化 CPU OpenCV 跟踪。</p>
        <p className="hint">评分是二维规则分析，不运行 VGGT、3DGS 或真实三维摄影机恢复。</p>
      </div>
      {scoring ? (
        <>
          <PracticeScoreReport scoring={scoring} />
          <button type="button" className="secondary-button practice-retry" onClick={flow.reset}>再练一次</button>
        </>
      ) : flow.polling || flow.task || flow.requestError ? (
        <AnalysisProgress
          mode="user_video_real"
          task={flow.task}
          error={flow.requestError ?? flow.task?.error ?? null}
          message={flow.message}
          restored={flow.restored}
          polling={flow.polling}
          onRetryQuery={() => { void flow.retry(); }}
          onReset={flow.reset}
          context="practice"
        />
      ) : (
        <div className="practice-setup">
          <VideoUploader
            label="上传练习视频"
            hint="支持 MP4；视频仅用于本次本地 CPU 规则评分。"
            onVideoSelected={handleSelected}
            onError={setMessage}
          />
          {videoUrl ? <VideoPlayer videoUrl={videoUrl} duration={duration} roi={roi} onDuration={setDuration} onRoiChange={setRoi} requireRoiBeforePlayback /> : null}
          {message ? <div className="message warning">{message}</div> : null}
          {videoUrl ? <button type="button" className="primary-button" onClick={startScoring}>创建练习评分任务</button> : null}
        </div>
      )}
    </section>
  );
}
