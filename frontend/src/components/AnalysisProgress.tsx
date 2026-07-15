interface AnalysisProgressProps {
  stage: string;
  progress: number;
}

export function AnalysisProgress({ stage, progress }: AnalysisProgressProps) {
  return (
    <div className="panel progress-panel">
      <div className="section-title">Mock 分析中</div>
      <div className="progress-bar" aria-label="分析进度">
        <div style={{ width: `${progress}%` }} />
      </div>
      <div className="progress-copy">
        <strong>{progress}%</strong>
        <span>{stage}</span>
      </div>
    </div>
  );
}
