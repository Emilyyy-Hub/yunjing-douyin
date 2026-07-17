import { getAnalysisMode } from "../data/analysis-modes";
import { extractCameraMotionResult, extractCpuMotionAnalysis, extractGaussianResult, extractMotionCoaching, extractSubjectTracking, extractVideoPreprocessing } from "../data/task-results";
import { GaussianSplatViewer } from "../gaussian-viewer/GaussianSplatViewer";
import type { AnalysisResultManifest, FrontendAnalysisDataMode, SubmitSubjectRoiRequest } from "../types/analysis";
import { AnalysisResult } from "./AnalysisResult";
import { MotionCoachingCard } from "./MotionCoachingCard";
import { PracticeScoringPanel } from "./PracticeScoringPanel";
import { VideoPreprocessingResult } from "./VideoPreprocessingResult";
import { CpuMotionAnalysisResult } from "./CpuMotionAnalysisResult";

interface TaskResultViewProps {
  manifest: AnalysisResultManifest;
  roiError?: string;
  onSubmitRoi?: (analysisId: string, request: SubmitSubjectRoiRequest) => Promise<void>;
  onReset: () => void;
}

export function TaskResultView({ manifest, roiError = "", onSubmitRoi = async () => undefined, onReset }: TaskResultViewProps) {
  const displayMode: FrontendAnalysisDataMode = manifest.data_mode === "offline_real_sample"
    ? "user_video_real"
    : manifest.data_mode;
  const mode = getAnalysisMode(displayMode);
  const motionResult = extractCameraMotionResult(manifest);
  const gaussianManifest = extractGaussianResult(manifest);
  const coaching = extractMotionCoaching(manifest);
  const preprocessing = extractVideoPreprocessing(manifest);
  const tracking = extractSubjectTracking(manifest);
  const cpuMotion = extractCpuMotionAnalysis(manifest);

  return (
    <section className="task-result">
      <div className="panel provenance-panel">
        <div className="scene-header">
          <div>
            <div className="section-title">结果来源与真实性</div>
            <p className="hint">{mode.sourceDescription}</p>
          </div>
          <span className={`mode-badge ${displayMode}`}>{mode.badge}</span>
        </div>
        <dl className="gaussian-truth-grid">
          <div><dt>数据模式</dt><dd>{manifest.data_mode}</dd></div>
          <div><dt>结果状态</dt><dd>{manifest.result_status}</dd></div>
          <div><dt>数据来源</dt><dd>{manifest.provenance.source}</dd></div>
          <div><dt>真实推理</dt><dd>{manifest.provenance.is_real_inference ? "是" : "否"}</dd></div>
          <div><dt>真实训练</dt><dd>{manifest.provenance.is_real_training ? "是" : "否"}</dd></div>
          <div><dt>属于用户视频</dt><dd>{manifest.provenance.is_user_video ? "是" : "否"}</dd></div>
          <div><dt>当前上传结果</dt><dd>{manifest.provenance.is_current_upload_result ? "是" : "否"}</dd></div>
        </dl>
        {manifest.result_status === "partial" ? <div className="message warning">结果为 partial，仅展示 manifest 中实际可用的部分。</div> : null}
        {manifest.warnings.map((warning) => <div className="message warning" key={warning}>{warning}</div>)}
      </div>

      {cpuMotion ? (
        <>
          <CpuMotionAnalysisResult result={cpuMotion} onReset={onReset} />
          {coaching ? <MotionCoachingCard coaching={coaching} /> : (
            <div className="panel viewer-unavailable"><div className="section-title">CPU 规则教学</div><p>当前真实结果没有通过验证的 coaching 输出，且未回退 Mock。</p></div>
          )}
          {coaching?.status === "ready" ? <PracticeScoringPanel referenceAnalysisId={manifest.analysis_id} /> : null}
        </>
      ) : preprocessing ? (
        <VideoPreprocessingResult result={preprocessing} analysisId={manifest.analysis_id} tracking={tracking} submitError={roiError} onSubmitRoi={onSubmitRoi} onReset={onReset} />
      ) : motionResult ? (
        <>
          <AnalysisResult
            result={motionResult}
            title={`${mode.badge} · Camera Motion 结果`}
            gaussianManifest={gaussianManifest}
            gaussianAvailabilityMessage={
              manifest.data_mode === "public_sample"
                ? "结果中没有 ready 且 URL 匹配的合法 Gaussian 资源，Viewer 未加载。"
                : "当前模式没有可用的 Gaussian 结果，Viewer 未加载。"
            }
            onReset={onReset}
          />
          {coaching ? <MotionCoachingCard coaching={coaching} /> : (
            <div className="panel viewer-unavailable"><div className="section-title">目标运镜教学</div><p>当前结果没有可验证的 coaching 输出。</p></div>
          )}
        </>
      ) : (
        <div className="result-layout">
          <div className="panel viewer-unavailable">
            <div className="section-title">Camera Motion Viewer</div>
            <p>结果 manifest 中没有可验证的 analysis_result，未加载 Camera Motion Viewer。</p>
            <button type="button" className="primary-button" onClick={onReset}>重新创建任务</button>
          </div>
          <div className="result-viewers">
            {gaussianManifest ? <GaussianSplatViewer manifest={gaussianManifest} /> : (
              <section className="panel viewer-unavailable">
                <div className="section-title">Gaussian Splat Viewer</div>
                <p>没有 ready 的合法 Gaussian 资源，Viewer 未加载。</p>
              </section>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
