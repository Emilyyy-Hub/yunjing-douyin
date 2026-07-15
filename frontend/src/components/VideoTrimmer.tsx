interface VideoTrimmerProps {
  duration: number;
  startTime: number;
  endTime: number;
  onStartChange: (value: number) => void;
  onEndChange: (value: number) => void;
}

export function getTrimError(duration: number, startTime: number, endTime: number) {
  if (!duration) return "请先上传视频。";
  if (startTime < 0 || endTime < 0) return "开始和结束时间不能为负数。";
  if (startTime >= endTime) return "结束时间必须大于开始时间。";
  if (endTime > duration) return "结束时间不能超过视频总时长。";
  const clipLength = endTime - startTime;
  if (clipLength < 3 || clipLength > 10) return "片段长度必须控制在 3～10 秒。";
  return "";
}

export function VideoTrimmer({
  duration,
  startTime,
  endTime,
  onStartChange,
  onEndChange
}: VideoTrimmerProps) {
  const error = getTrimError(duration, startTime, endTime);

  return (
    <div className="panel compact-panel">
      <div className="section-title">片段选择</div>
      <div className="field-grid">
        <label>
          开始时间（秒）
          <input
            type="number"
            min="0"
            step="0.1"
            value={startTime}
            onChange={(event) => onStartChange(Number(event.target.value))}
          />
        </label>
        <label>
          结束时间（秒）
          <input
            type="number"
            min="0"
            step="0.1"
            value={endTime}
            onChange={(event) => onEndChange(Number(event.target.value))}
          />
        </label>
      </div>
      <div className={error ? "message error" : "message success"}>
        {error || `已选择 ${(endTime - startTime).toFixed(1)} 秒片段。`}
      </div>
    </div>
  );
}
