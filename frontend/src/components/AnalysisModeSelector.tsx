import { ANALYSIS_MODES, getAnalysisMode } from "../data/analysis-modes";
import type { FrontendAnalysisDataMode } from "../types/analysis";

interface AnalysisModeSelectorProps {
  mode: FrontendAnalysisDataMode;
  sceneId: string;
  disabled?: boolean;
  onModeChange: (mode: FrontendAnalysisDataMode) => void;
  onSceneIdChange: (sceneId: string) => void;
}

export function AnalysisModeSelector({
  mode,
  sceneId,
  disabled = false,
  onModeChange,
  onSceneIdChange,
}: AnalysisModeSelectorProps) {
  const selected = getAnalysisMode(mode);
  return (
    <div className="panel compact-panel mode-selector">
      <div className="scene-header">
        <div className="section-title">分析数据模式</div>
        <span className={`mode-badge ${mode}`}>{selected.badge}</span>
      </div>
      <div className="mode-options" role="radiogroup" aria-label="分析数据模式">
        {ANALYSIS_MODES.map((item) => (
          <label key={item.value} className={mode === item.value ? "mode-option selected" : "mode-option"}>
            <input
              type="radio"
              name="analysis-mode"
              value={item.value}
              checked={mode === item.value}
              disabled={disabled}
              onChange={() => onModeChange(item.value)}
            />
            <span><strong>{item.label}</strong><small>{item.description}</small></span>
          </label>
        ))}
      </div>
      {mode === "public_sample" ? (
        <>
          <label className="scene-id-field">
            已批准样例 scene_id
            <input
              type="text"
              value={sceneId}
              disabled={disabled}
              placeholder="当前没有预设样例"
              onChange={(event) => onSceneIdChange(event.target.value)}
            />
          </label>
          {!sceneId.trim() ? (
            <div className="message warning" role="status">
              <strong>sample_unavailable</strong>：当前没有预设或自动回退的公开 Gaussian 样例。
            </div>
          ) : null}
        </>
      ) : null}
      <p className="hint">{selected.sourceDescription}</p>
      <div className="truth-inline">
        <span>真实推理：否</span>
        <span>真实训练：否</span>
      </div>
    </div>
  );
}
