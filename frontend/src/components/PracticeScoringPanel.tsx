import * as React from "react";
import { extractPracticeScoring, extractSubjectTracking, extractVideoPreprocessing } from "../data/task-results";
import { usePracticeScoringTaskFlow } from "../hooks/usePracticeScoringTaskFlow";
import type { VideoUploadResponse } from "../types/analysis";
import { AnalysisProgress } from "./AnalysisProgress";
import { PracticeScoreReport } from "./PracticeScoreReport";
import { VideoPreprocessingResult } from "./VideoPreprocessingResult";
import { VideoUploader } from "./VideoUploader";

export function PracticeScoringPanel({ referenceAnalysisId }: { referenceAnalysisId: string }) {
  const [practiceVideoId, setPracticeVideoId] = React.useState("");
  const [duration, setDuration] = React.useState(0);
  const [message, setMessage] = React.useState("");
  const flow = usePracticeScoringTaskFlow(referenceAnalysisId);

  React.useEffect(() => { void flow.resume(); }, [flow.resume]);

  function handleSelected(_file: File, response: VideoUploadResponse) {
    setPracticeVideoId(response.video_id);
    setDuration(response.duration);
    setMessage("练习视频上传成功。请先创建任务，完成真实预处理后再在抽取的首帧上框选主体 ROI。");
    flow.reset();
  }

  function startScoring() {
    if (!practiceVideoId) { setMessage("请先上传练习 MP4 视频。"); return; }
    if (duration < 3) { setMessage("练习视频必须至少 3 秒。"); return; }
    setMessage("");
    void flow.start({
      task_type: "practice_scoring",
      reference_analysis_id: referenceAnalysisId,
      practice_video_id: practiceVideoId,
      start_time: 0,
      end_time: Math.min(10, Number(duration.toFixed(3))),
      data_mode: "user_video_real",
      requested_outputs: ["practice_scoring"],
    });
  }

  const scoring = flow.result ? extractPracticeScoring(flow.result) : null;
  const preprocessing = flow.result ? extractVideoPreprocessing(flow.result) : null;
  const tracking = flow.result ? extractSubjectTracking(flow.result) : null;
  return (
    <section className="practice-flow">
      <div className="panel practice-heading">
        <div className="section-title">上传练习视频并评分</div>
        <p>当前真实 CPU 参考结果通过 reference_analysis_id 绑定。练习片段先完成真实预处理，再用首帧 ROI 初始化 OpenCV 跟踪。</p>
        <p className="hint">这是确定性的二维 CPU OpenCV + 规则评分，不运行 VGGT、3DGS，也不恢复真实三维摄影机位姿。</p>
      </div>
      {scoring ? (
        <>
          <PracticeScoreReport scoring={scoring} />
          <button type="button" className="secondary-button practice-retry" onClick={flow.reset}>再练一次</button>
        </>
      ) : preprocessing && flow.task?.status === "awaiting_input" ? (
        <VideoPreprocessingResult
          result={preprocessing}
          analysisId={flow.task.analysis_id}
          tracking={tracking}
          submitError={flow.requestError?.message ?? flow.message}
          onSubmitRoi={flow.submitRoi}
          onReset={flow.reset}
        />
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
            hint="仅支持 MP4；视频只用于本次本地 CPU 规则评分任务。"
            onVideoSelected={handleSelected}
            onError={setMessage}
          />
          {message ? <div className="message warning">{message}</div> : null}
          {practiceVideoId ? <button type="button" className="primary-button" onClick={startScoring}>创建练习评分任务</button> : null}
        </div>
      )}
    </section>
  );
}
