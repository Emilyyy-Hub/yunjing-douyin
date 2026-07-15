import { VoiceInput } from "./VoiceInput";

interface QuestionInputProps {
  question: string;
  onChange: (value: string) => void;
  onMessage: (message: string) => void;
}

export function QuestionInput({ question, onChange, onMessage }: QuestionInputProps) {
  return (
    <div className="panel compact-panel">
      <div className="section-title">你的问题</div>
      <div className="question-row">
        <textarea
          value={question}
          onChange={(event) => onChange(event.target.value)}
          placeholder="例如：这个镜头怎么拍？我只有手机，没有稳定器。"
          rows={4}
        />
        <VoiceInput
          onMessage={onMessage}
          onTranscript={(text) => {
            onChange(text);
            onMessage("已将语音识别结果填入文本框。");
          }}
        />
      </div>
      <p className="hint">本阶段不调用任何真实语音 API，仅使用浏览器内置 SpeechRecognition 能力。</p>
    </div>
  );
}
