import type { AnalysisResult as AnalysisResultType } from "../types/analysis";
import { GaussianSplatViewer } from "../gaussian-viewer/GaussianSplatViewer";
import type { PublicGaussianSampleManifest } from "../gaussian-viewer/types";
import { MotionScene3D } from "./MotionScene3D";

interface AnalysisResultProps {
  result: AnalysisResultType;
  onReset: () => void;
  title?: string;
  gaussianManifest?: PublicGaussianSampleManifest | null;
  gaussianAvailabilityMessage?: string;
}

function formatPath(path: AnalysisResultType["subject_path"]) {
  return path.map((point) => `t=${point.t}s: (${point.x}, ${point.y}, ${point.z})`).join(" -> ");
}

export function AnalysisResult({
  result,
  onReset,
  title = "分析结果",
  gaussianManifest = null,
  gaussianAvailabilityMessage = "Gaussian 结果不可用，因此未创建 Viewer。",
}: AnalysisResultProps) {
  return (
    <div className="result-layout">
      <div className="panel result-summary">
        <div className="section-title">{title}</div>
        <div className="shot-row">
          <div>
            <span className="label">运镜类型</span>
            <strong>{result.shot_type}</strong>
          </div>
          <div>
            <span className="label">置信度</span>
            <strong>{Math.round(result.confidence * 100)}%</strong>
          </div>
        </div>
        <div className="info-block">
          <h3>人物路线</h3>
          <p>{result.subject_instruction}</p>
          <code>{formatPath(result.subject_path)}</code>
        </div>
        <div className="info-block">
          <h3>摄影机路线</h3>
          <p>{result.camera_instruction}</p>
          <code>{formatPath(result.camera_path)}</code>
        </div>
        <div className="info-block">
          <h3>手机拍摄步骤</h3>
          <ul>
            {result.tips.map((tip) => (
              <li key={tip}>{tip}</li>
            ))}
          </ul>
        </div>
        <div className="info-block">
          <h3>构图建议</h3>
          <p>{result.composition}</p>
        </div>
        <div className="info-block">
          <h3>设备建议</h3>
          <p>{result.device_advice}</p>
        </div>
        <div className="message warning">{result.safety_warning}</div>
        <button type="button" className="primary-button" onClick={onReset}>
          重新分析
        </button>
      </div>
      <div className="result-viewers">
        <MotionScene3D subjectPath={result.subject_path} cameraPath={result.camera_path} />
        {gaussianManifest ? (
          <GaussianSplatViewer manifest={gaussianManifest} />
        ) : (
          <section className="panel viewer-unavailable">
            <div className="section-title">Gaussian Splat Viewer</div>
            <p>{gaussianAvailabilityMessage}</p>
          </section>
        )}
      </div>
    </div>
  );
}
