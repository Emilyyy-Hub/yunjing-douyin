import type { PracticeScoring } from "../types/analysis";

const METRICS = [
  ["stability_score", "稳定度"],
  ["subject_centering_score", "主体构图"],
  ["subject_scale_score", "主体大小"],
  ["movement_direction_score", "移动方向"],
  ["rhythm_score", "节奏"],
] as const;

export function PracticeScoreReport({ scoring }: { scoring: PracticeScoring }) {
  if (scoring.status === "score_unavailable") {
    return (
      <section className="panel practice-report">
        <div className="section-title">练习评分暂不可用</div>
        <div className="message warning"><strong>{scoring.reason_code}</strong><br />{scoring.explanation}</div>
        <p>缺少信号：{scoring.missing_signals.join("、")}</p>
        <p>{scoring.suggested_action}</p>
        {scoring.warnings.map((warning) => <p className="hint" key={warning}>{warning}</p>)}
      </section>
    );
  }
  return (
    <section className="panel practice-report">
      <div className="scene-header">
        <div><div className="section-title">练习评分报告</div><p className="hint">CPU OpenCV + 二维 ROI/背景光流规则评分</p></div>
        <strong className="overall-score">{scoring.overall_score.toFixed(1)}</strong>
      </div>
      <div className="metric-grid">
        {METRICS.map(([key, label]) => (
          <div key={key}><span>{label}</span><strong>{scoring[key].toFixed(1)}</strong><small>权重 {Math.round(scoring.metric_weights[key] * 100)}%</small></div>
        ))}
      </div>
      <div className="info-block"><h3>做得好的地方</h3>{scoring.strengths.length ? <ul>{scoring.strengths.map((item) => <li key={item}>{item}</li>)}</ul> : <p>暂无达到优势阈值的指标。</p>}</div>
      <div className="info-block"><h3>需要改进</h3>{scoring.weaknesses.length ? <ul>{scoring.weaknesses.map((item) => <li key={item}>{item}</li>)}</ul> : <p>五项指标均达到基础目标。</p>}</div>
      <div className="info-block">
        <h3>具体问题时间段</h3>
        {scoring.issue_segments.length ? <div className="issue-list">{scoring.issue_segments.map((issue, index) => (
          <article key={`${issue.issue_type}-${index}`}>
            <strong>{issue.start_time.toFixed(1)}s–{issue.end_time.toFixed(1)}s · {issue.issue_type}</strong>
            <p>{issue.explanation}</p><p>改法：{issue.correction}</p>
          </article>
        ))}</div> : <p>未检测到超过阈值的问题片段。</p>}
      </div>
      <div className="info-block"><h3>下一次练习建议</h3><ol>{scoring.improvement_actions.map((item) => <li key={item}>{item}</li>)}</ol></div>
      {scoring.warnings.map((warning) => <div className="message warning" key={warning}>{warning}</div>)}
    </section>
  );
}
