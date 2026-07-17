import * as React from "react";
import { AnalysisModeSelector } from "./components/AnalysisModeSelector";
import { AnalysisProgress } from "./components/AnalysisProgress";
import { QuestionInput } from "./components/QuestionInput";
import { TaskResultView } from "./components/TaskResultView";
import { VideoPlayer } from "./components/VideoPlayer";
import { getTrimError, VideoTrimmer } from "./components/VideoTrimmer";
import { VideoUploader } from "./components/VideoUploader";
import { buildAnalysisTaskRequest, getAnalysisMode } from "./data/analysis-modes";
import { useAnalysisTaskFlow } from "./hooks/useAnalysisTaskFlow";
import type { FrontendAnalysisDataMode, Roi, VideoUploadResponse } from "./types/analysis";

const defaultQuestion = "这个镜头怎么拍？我只有手机。";

function formatRoi(roi: Roi | null) {
  if (!roi) return "尚未框选主体";
  return JSON.stringify(
    {
      x: Number(roi.x.toFixed(3)),
      y: Number(roi.y.toFixed(3)),
      width: Number(roi.width.toFixed(3)),
      height: Number(roi.height.toFixed(3)),
    },
    null,
    2,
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
  const [mode, setMode] = React.useState<FrontendAnalysisDataMode>("mock");
  const [sceneId, setSceneId] = React.useState("");
  const taskFlow = useAnalysisTaskFlow();

  React.useEffect(() => {
    void taskFlow.resume();
  }, [taskFlow.resume]);

  React.useEffect(() => {
    const restoredMode = taskFlow.result?.data_mode ?? taskFlow.task?.data_mode;
    if (restoredMode === "mock" || restoredMode === "public_sample" || restoredMode === "user_video_real") {
      setMode(restoredMode);
    } else if (restoredMode === "offline_real_sample") {
      setMode("user_video_real");
    }
  }, [taskFlow.result?.data_mode, taskFlow.task?.data_mode]);

  function handleVideoSelected(file: File, response: VideoUploadResponse) {
    setVideoFile(file);
    setVideoId(response.video_id);
    setVideoUrl(response.preview_url);
    setDuration(response.duration);
    setStartTime(0);
    setEndTime(Math.min(4, Math.max(0, Number(response.duration.toFixed(1)))));
    setRoi(null);
    taskFlow.reset();
    setMessage(`视频上传成功：${response.video_id}。请预览并框选主体。`);
  }

  function handleDuration(nextDuration: number) {
    setDuration(nextDuration);
    setEndTime(Math.min(4, Math.max(0, Number(nextDuration.toFixed(1)))));
  }

  function validateBeforeAnalysis() {
    if (mode === "public_sample") {
      if (!sceneId.trim()) return "请输入已完成许可审核的公开样例 scene_id；当前没有预设样例。";
      return "";
    }
    if (!videoFile || !videoUrl || !videoId) return "请先上传一个 MP4 视频。";
    const trimError = getTrimError(duration, startTime, endTime);
    if (trimError) return trimError;
    if (mode === "mock" && !roi) return "请在视频画面上拖拽框选人物或主体。";
    if (mode === "mock" && !question.trim()) return "请填写想要提问的内容。";
    return "";
  }

  function startAnalysis() {
    const validationError = validateBeforeAnalysis();
    if (validationError) {
      setMessage(validationError);
      return;
    }
    try {
      const request = buildAnalysisTaskRequest({ mode, videoId, sceneId, startTime, endTime, roi, question });
      setMessage("");
      void taskFlow.start(request);
    } catch (requestError) {
      setMessage(requestError instanceof Error ? requestError.message : "无法创建分析任务。");
    }
  }

  function resetForAnotherAnalysis() {
    taskFlow.reset();
    setMessage("可以调整片段、ROI、问题或数据模式后重新创建任务。");
  }

  function changeMode(nextMode: FrontendAnalysisDataMode) {
    taskFlow.reset();
    setMode(nextMode);
    setMessage("");
  }

  const modeDefinition = getAnalysisMode(mode);
  const showResult = Boolean(taskFlow.result);
  const showTask = !showResult && Boolean(taskFlow.polling || taskFlow.task || taskFlow.requestError || taskFlow.message);
  const showSetup = !showResult && !showTask;

  return (
    <main className="app">
      <section className="hero">
        <div>
          <p className="eyebrow">视觉 + 语音多模态创作训练助手</p>
          <h1>同款运镜教练</h1>
          <p className="hero-copy">
            上传一段短视频并选择数据模式。所有任务状态和进度均来自后端；Mock、公开样例与
            用户真实模式不会互相伪装或静默回退。
          </p>
        </div>
        <VideoUploader onVideoSelected={handleVideoSelected} onError={setMessage} />
      </section>

      {message ? <div className="global-message">{message}</div> : null}

      <div className="active-mode-strip">
        <span className={`mode-badge ${mode}`}>{modeDefinition.badge}</span>
        <span>{modeDefinition.sourceDescription}</span>
      </div>

      {showSetup ? (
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
                <p>Mock 和用户真实模式需要上传 MP4；公开样例模式只查询已批准 scene_id。</p>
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
            <AnalysisModeSelector
              mode={mode}
              sceneId={sceneId}
              onModeChange={changeMode}
              onSceneIdChange={setSceneId}
            />
            <div className="panel compact-panel">
              <div className="section-title">当前 ROI 数据</div>
              <pre className="roi-data">{formatRoi(roi)}</pre>
              {videoId ? <p className="hint">当前 video_id：{videoId}</p> : null}
            </div>
            {mode !== "public_sample" ? <QuestionInput question={question} onChange={setQuestion} onMessage={setMessage} /> : null}
            <button type="button" className="primary-button wide-button" onClick={startAnalysis}>
              创建{modeDefinition.label}任务
            </button>
          </div>
        </section>
      ) : null}

      {showTask ? (
        <AnalysisProgress
          mode={mode}
          task={taskFlow.task}
          error={taskFlow.requestError ?? taskFlow.task?.error ?? null}
          message={taskFlow.message}
          restored={taskFlow.restored}
          polling={taskFlow.polling}
          onRetryQuery={() => { void taskFlow.retryQuery(); }}
          onReset={resetForAnotherAnalysis}
        />
      ) : null}

      {taskFlow.result ? <TaskResultView manifest={taskFlow.result} roiError={taskFlow.requestError?.message ?? taskFlow.message} onSubmitRoi={taskFlow.submitRoi} onReset={resetForAnotherAnalysis} /> : null}
    </main>
  );
}
