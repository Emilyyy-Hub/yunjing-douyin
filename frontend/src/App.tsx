import * as React from "react";
import { AnalysisProgress } from "./components/AnalysisProgress";
import { AnalysisResult } from "./components/AnalysisResult";
import { QuestionInput } from "./components/QuestionInput";
import { VideoPlayer } from "./components/VideoPlayer";
import { getTrimError, VideoTrimmer } from "./components/VideoTrimmer";
import { VideoUploader } from "./components/VideoUploader";
import { analysisStages, mockAnalysis } from "./data/mock-analysis";
import type { AnalysisResult as AnalysisResultType, Roi, VideoUploadResponse } from "./types/analysis";

type Step = "setup" | "analyzing" | "result";

const defaultQuestion = "这个镜头怎么拍？我只有手机。";

function formatRoi(roi: Roi | null) {
  if (!roi) return "尚未框选主体";
  return JSON.stringify(
    {
      x: Number(roi.x.toFixed(3)),
      y: Number(roi.y.toFixed(3)),
      width: Number(roi.width.toFixed(3)),
      height: Number(roi.height.toFixed(3))
    },
    null,
    2
  );
}

export default function App() {
  const [videoFile, setVideoFile] = React.useState<File | null>(null);
  const [videoId, setVideoId] = React.useState("");
  const [videoUrl, setVideoUrl] = React.useState("");
  const [duration, setDuration] = React.useState(0);
  const [startTime, setStartTime] = React.useState(0);
  const [endTime, setEndTime] = React.useState(4);
  const [roi, setRoi] = React.useState<Roi | null>(null);
  const [question, setQuestion] = React.useState(defaultQuestion);
  const [message, setMessage] = React.useState("");
  const [step, setStep] = React.useState<Step>("setup");
  const [progress, setProgress] = React.useState(0);
  const [stage, setStage] = React.useState("");
  const [result, setResult] = React.useState<AnalysisResultType | null>(null);

  function handleVideoSelected(file: File, response: VideoUploadResponse) {
    setVideoFile(file);
    setVideoId(response.video_id);
    setVideoUrl(response.preview_url);
    setDuration(response.duration);
    setStartTime(0);
    setEndTime(Math.min(4, Math.max(0, Number(response.duration.toFixed(1)))));
    setRoi(null);
    setResult(null);
    setStep("setup");
    setMessage(`视频上传成功：${response.video_id}。请预览并框选主体。`);
  }

  function handleDuration(nextDuration: number) {
    setDuration(nextDuration);
    setEndTime(Math.min(4, Math.max(0, Number(nextDuration.toFixed(1)))));
  }

  function validateBeforeAnalysis() {
    if (!videoFile || !videoUrl || !videoId) return "请先上传一个 MP4 视频。";
    const trimError = getTrimError(duration, startTime, endTime);
    if (trimError) return trimError;
    if (!roi) return "请在视频画面上拖拽框选人物或主体。";
    if (!question.trim()) return "请填写想要提问的内容。";
    return "";
  }

  function startMockAnalysis() {
    const error = validateBeforeAnalysis();
    if (error) {
      setMessage(error);
      return;
    }

    setStep("analyzing");
    setResult(null);
    setMessage("");
    setProgress(0);
    setStage(analysisStages[0]);

    let index = 0;
    const interval = window.setInterval(() => {
      index += 1;
      const nextProgress = Math.min(100, Math.round((index / analysisStages.length) * 100));
      setProgress(nextProgress);
      setStage(analysisStages[Math.min(index, analysisStages.length - 1)]);

      if (index >= analysisStages.length) {
        window.clearInterval(interval);
        setTimeout(() => {
          setResult(mockAnalysis.result);
          setStep("result");
        }, 350);
      }
    }, 620);
  }

  function resetForAnotherAnalysis() {
    setStep("setup");
    setProgress(0);
    setStage("");
    setResult(null);
    setMessage("可以调整片段、ROI 或问题后重新分析。");
  }

  return (
    <main className="app">
      <section className="hero">
        <div>
          <p className="eyebrow">视觉 + 语音多模态创作训练助手</p>
          <h1>同款运镜教练</h1>
          <p className="hero-copy">
            上传一段短视频，框选主体并提问，原型会用 Mock 数据演示基础运镜判断、人物路线、
            摄影机路线和手机拍摄步骤。
          </p>
        </div>
        <VideoUploader onVideoSelected={handleVideoSelected} onError={setMessage} />
      </section>

      {message ? <div className="global-message">{message}</div> : null}

      {step === "setup" ? (
        <section className="workflow">
          <div className="left-stack">
            {videoUrl ? (
              <VideoPlayer
                videoUrl={videoUrl}
                duration={duration}
                roi={roi}
                onDuration={handleDuration}
                onRoiChange={setRoi}
              />
            ) : (
              <div className="panel empty-panel">
                <div className="section-title">等待上传视频</div>
                <p>选择 MP4 文件后，这里会显示浏览器内视频预览和主体框选区域。</p>
              </div>
            )}
            <VideoTrimmer
              duration={duration}
              startTime={startTime}
              endTime={endTime}
              onStartChange={setStartTime}
              onEndChange={setEndTime}
            />
          </div>

          <div className="right-stack">
            <div className="panel compact-panel">
              <div className="section-title">当前 ROI 数据</div>
              <pre className="roi-data">{formatRoi(roi)}</pre>
              {videoId ? <p className="hint">当前 video_id：{videoId}</p> : null}
            </div>
            <QuestionInput question={question} onChange={setQuestion} onMessage={setMessage} />
            <button type="button" className="primary-button wide-button" onClick={startMockAnalysis}>
              开始分析
            </button>
          </div>
        </section>
      ) : null}

      {step === "analyzing" ? <AnalysisProgress stage={stage} progress={progress} /> : null}

      {step === "result" && result ? (
        <AnalysisResult result={result} onReset={resetForAnotherAnalysis} />
      ) : null}
    </main>
  );
}
