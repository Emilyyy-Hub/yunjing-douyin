import type { CpuMotionAnalysis } from "../types/analysis";
import { MotionScene3D } from "./MotionScene3D";

const MOTION_LABELS: Record<CpuMotionAnalysis["motion_type"], string> = {
  push_in: "推镜头",
  pull_out: "拉镜头",
  lateral_follow: "横移跟拍",
  static_camera: "固定机位",
  unavailable: "无法可靠分类",
};

interface Props {
  result: CpuMotionAnalysis;
  onReset: () => void;
}

export function CpuMotionAnalysisResult({ result, onReset }: Props) {
  const ready = result.status === "ready" && result.subject_path.length > 1 && result.camera_path.length > 1;
  return (
    <div className="result-layout">
      <section className="panel result-summary">
        <div className="section-title">CPU 二维运镜分析</div>
        <div className={ready ? "message success" : "message warning"}>
          {ready ? "已使用用户视频、用户 ROI 与 OpenCV 背景运动信号完成规则分类。" : `分析不可用：${result.reason_code ?? "信号不足"}`}
        </div>
        <div className="shot-row">
          <div><span className="label">运镜类型</span><strong>{MOTION_LABELS[result.motion_type]}</strong></div>
          <div><span className="label">规则一致度</span><strong>{Math.round(result.confidence * 100)}%</strong></div>
        </div>
        <dl className="gaussian-truth-grid">
          <div><dt>数据来源</dt><dd>{String(result.provenance.source ?? "user_video")}</dd></div>
          <div><dt>分析方法</dt><dd>{String(result.provenance.analysis_method ?? "cpu_opencv_rule_based_motion_analysis")}</dd></div>
          <div><dt>ROI 方法</dt><dd>{String(result.provenance.roi_method ?? "cpu_opencv_tracker")}</dd></div>
          <div><dt>摄影机路线</dt><dd>二维反向全局运动估计</dd></div>
          {typeof result.subject_scale_change === "number" ? <div><dt>主体尺度变化</dt><dd>{result.subject_scale_change.toFixed(4)}</dd></div> : null}
          {result.background_translation ? <div><dt>背景累计平移</dt><dd>x={result.background_translation.x.toFixed(4)}, y={result.background_translation.y.toFixed(4)}</dd></div> : null}
        </dl>
        <p className="hint">一致度来自规则信号的一致性，不是机器学习概率。Viewer 的 z 轴仅用于显示 ROI 尺度/画面缩放代理，不代表深度。</p>
        {result.warnings.map((warning) => <div className="message warning" key={warning}>{warning}</div>)}
        <button type="button" className="primary-button" onClick={onReset}>返回设置</button>
      </section>
      <div className="result-viewers">
        {ready ? (
          <MotionScene3D
            subjectPath={result.subject_path}
            cameraPath={result.camera_path}
            title="二维轨迹教学视图"
            hint="真实用户视频的二维归一化信号；这不是三维摄影机位姿恢复。"
            subjectLabel="二维人物轨迹"
            cameraLabel="二维模拟摄影机路线"
          />
        ) : (
          <section className="panel viewer-unavailable">
            <div className="section-title">Camera Motion Viewer</div>
            <p>真实信号不足或分类存在歧义，因此未伪造路线展示。</p>
          </section>
        )}
      </div>
    </div>
  );
}
