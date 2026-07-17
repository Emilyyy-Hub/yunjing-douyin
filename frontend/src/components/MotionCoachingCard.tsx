import type { MotionCoaching } from "../types/analysis";

const MOTION_LABELS: Record<string, string> = {
  push_in: "推镜头",
  pull_out: "拉镜头",
  lateral_follow: "横移跟拍",
  static_camera: "固定机位",
};

function nestedNumber(value: Record<string, unknown>, group: string, key: string) {
  const section = value[group];
  if (!section || typeof section !== "object") return null;
  const number = (section as Record<string, unknown>)[key];
  return typeof number === "number" ? number : null;
}

export function MotionCoachingCard({ coaching }: { coaching: MotionCoaching }) {
  if (coaching.status === "coaching_unavailable") {
    return (
      <section className="panel coaching-card">
        <div className="scene-header">
          <div><div className="section-title">CPU 规则教学</div><p className="hint">真实信号不足，未使用 Mock 教学补齐。</p></div>
          <span className="mode-badge user_video_real">教学不可用</span>
        </div>
        <div className="message warning">{coaching.reason_code}：{coaching.explanation}</div>
        <p><strong>缺失信号：</strong>{coaching.missing_signals.join("、") || "无可验证信号"}</p>
        <p><strong>建议操作：</strong>{coaching.suggested_action}</p>
        {coaching.warnings.map((item) => <p className="hint" key={item}>{item}</p>)}
      </section>
    );
  }
  const evidence = coaching.evidence;
  const centerDx = nestedNumber(evidence, "subject_center_displacement", "dx");
  const centerDy = nestedNumber(evidence, "subject_center_displacement", "dy");
  const areaRatio = nestedNumber(evidence, "subject_scale", "area_ratio");
  const backgroundX = nestedNumber(evidence, "background_motion", "horizontal_translation");
  const backgroundY = nestedNumber(evidence, "background_motion", "vertical_translation");
  const backgroundScale = nestedNumber(evidence, "background_motion", "log_scale_change");
  const meanSpeed = nestedNumber(evidence, "speed_and_acceleration", "mean_subject_speed");
  const meanAcceleration = nestedNumber(evidence, "speed_and_acceleration", "mean_absolute_acceleration");
  const jitter = typeof evidence.residual_jitter === "number" ? evidence.residual_jitter : null;
  const speedSummary = typeof coaching.speed_and_rhythm === "string" ? coaching.speed_and_rhythm : coaching.speed_and_rhythm.summary;
  const scaleSummary = typeof coaching.subject_scale_change === "number" ? coaching.subject_scale_change.toFixed(4) : coaching.subject_scale_change;
  return (
    <section className="panel coaching-card">
      <div className="scene-header">
        <div>
          <div className="section-title">{coaching.provenance.is_mock ? "目标运镜教学" : "CPU 规则教学"}</div>
          <p className="hint">{coaching.provenance.is_mock ? "根据 Mock 运镜类型、首帧 ROI 和路线生成的确定性教学内容。" : "由真实二维运动信号驱动的确定性规则教学，每项建议均可追溯。"}</p>
        </div>
        {coaching.provenance.is_mock ? <span className="mode-badge mock">Mock 参考</span> : <span className="mode-badge user_video_real">数据驱动规则教学</span>}
      </div>
      <dl className="coaching-grid">
        <div><dt>运镜类型</dt><dd>{MOTION_LABELS[coaching.motion_type] ?? coaching.motion_type}</dd></div>
        <div><dt>规则置信度</dt><dd>{Math.round(coaching.confidence * 100)}%</dd></div>
        <div><dt>主体尺度变化</dt><dd>{scaleSummary}</dd></div>
        <div><dt>移动方向</dt><dd>{coaching.movement_direction}</dd></div>
        <div><dt>构图目标</dt><dd>{coaching.composition_target.description}</dd></div>
      </dl>
      <div className="info-block"><h3>速度与节奏</h3><p>{speedSummary}</p></div>
      <div className="info-block"><h3>可执行拍摄步骤</h3><ol>{coaching.shooting_steps.map((step) => <li key={step}>{step}</li>)}</ol></div>
      <div className="info-block"><h3>常见错误</h3><ul>{coaching.common_mistakes.map((item) => <li key={item}>{item}</li>)}</ul></div>
      <div className="info-block"><h3>设备建议</h3><ul>{coaching.equipment_tips.map((item) => <li key={item}>{item}</li>)}</ul></div>
      {!coaching.provenance.is_mock ? (
        <div className="info-block">
          <h3>教学依据 evidence</h3>
          <dl className="coaching-grid">
            <div><dt>主体中心位移</dt><dd>dx={centerDx?.toFixed(4) ?? "-"}, dy={centerDy?.toFixed(4) ?? "-"}</dd></div>
            <div><dt>主体面积比例</dt><dd>{areaRatio?.toFixed(4) ?? "-"}</dd></div>
            <div><dt>背景二维趋势</dt><dd>x={backgroundX?.toFixed(4) ?? "-"}, y={backgroundY?.toFixed(4) ?? "-"}, scale={backgroundScale?.toFixed(4) ?? "-"}</dd></div>
            <div><dt>速度/加速度</dt><dd>{meanSpeed?.toFixed(4) ?? "-"} / {meanAcceleration?.toFixed(4) ?? "-"}</dd></div>
            <div><dt>残差抖动</dt><dd>{jitter?.toFixed(6) ?? "-"}</dd></div>
            <div><dt>规则置信度</dt><dd>{coaching.confidence.toFixed(4)}</dd></div>
          </dl>
        </div>
      ) : null}
      {coaching.safety_notes.map((item) => <div className="message warning" key={item}>{item}</div>)}
      {coaching.warnings.map((item) => <p className="hint" key={item}>{item}</p>)}
    </section>
  );
}
