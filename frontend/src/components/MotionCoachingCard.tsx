import type { MotionCoaching } from "../types/analysis";

export function MotionCoachingCard({ coaching }: { coaching: MotionCoaching }) {
  return (
    <section className="panel coaching-card">
      <div className="scene-header">
        <div>
          <div className="section-title">目标运镜教学</div>
          <p className="hint">根据当前运镜类型、首帧 ROI 和路线生成的确定性教学内容。</p>
        </div>
        {coaching.provenance.is_mock ? <span className="mode-badge mock">Mock 参考</span> : <span className="mode-badge">规则教学</span>}
      </div>
      <dl className="coaching-grid">
        <div><dt>运镜类型</dt><dd>{coaching.motion_type}</dd></div>
        <div><dt>主体大小</dt><dd>{coaching.subject_scale_change}</dd></div>
        <div><dt>移动方向</dt><dd>{coaching.movement_direction}</dd></div>
        <div><dt>构图目标</dt><dd>{coaching.composition_target.description}</dd></div>
      </dl>
      <div className="info-block"><h3>速度与节奏</h3><p>{coaching.speed_and_rhythm}</p></div>
      <div className="info-block"><h3>可执行拍摄步骤</h3><ol>{coaching.shooting_steps.map((step) => <li key={step}>{step}</li>)}</ol></div>
      <div className="info-block"><h3>常见错误</h3><ul>{coaching.common_mistakes.map((item) => <li key={item}>{item}</li>)}</ul></div>
      <div className="info-block"><h3>设备建议</h3><ul>{coaching.equipment_tips.map((item) => <li key={item}>{item}</li>)}</ul></div>
      {coaching.safety_notes.map((item) => <div className="message warning" key={item}>{item}</div>)}
      {coaching.warnings.map((item) => <p className="hint" key={item}>{item}</p>)}
    </section>
  );
}
