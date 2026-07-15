import * as React from "react";
import type { Roi } from "../types/analysis";

interface SubjectSelectorProps {
  roi: Roi | null;
  onChange: (roi: Roi) => void;
}

interface DragState {
  startX: number;
  startY: number;
  currentX: number;
  currentY: number;
}

function clamp(value: number) {
  return Math.min(1, Math.max(0, value));
}

export function SubjectSelector({ roi, onChange }: SubjectSelectorProps) {
  const [drag, setDrag] = React.useState<DragState | null>(null);
  const overlayRef = React.useRef<HTMLDivElement | null>(null);

  function getPoint(event: React.PointerEvent<HTMLDivElement>) {
    const rect = overlayRef.current!.getBoundingClientRect();
    return {
      x: clamp((event.clientX - rect.left) / rect.width),
      y: clamp((event.clientY - rect.top) / rect.height)
    };
  }

  function startDrag(event: React.PointerEvent<HTMLDivElement>) {
    const point = getPoint(event);
    event.currentTarget.setPointerCapture(event.pointerId);
    setDrag({ startX: point.x, startY: point.y, currentX: point.x, currentY: point.y });
  }

  function moveDrag(event: React.PointerEvent<HTMLDivElement>) {
    if (!drag) return;
    const point = getPoint(event);
    setDrag((current) =>
      current ? { ...current, currentX: point.x, currentY: point.y } : current
    );
  }

  function endDrag(event: React.PointerEvent<HTMLDivElement>) {
    if (!drag) return;
    const point = getPoint(event);
    const x = Math.min(drag.startX, point.x);
    const y = Math.min(drag.startY, point.y);
    const width = Math.abs(point.x - drag.startX);
    const height = Math.abs(point.y - drag.startY);
    setDrag(null);

    if (width < 0.03 || height < 0.03) return;
    onChange({ x, y, width, height });
  }

  const activeRect = drag
    ? {
        x: Math.min(drag.startX, drag.currentX),
        y: Math.min(drag.startY, drag.currentY),
        width: Math.abs(drag.currentX - drag.startX),
        height: Math.abs(drag.currentY - drag.startY)
      }
    : roi;

  return (
    <div
      ref={overlayRef}
      className="roi-overlay"
      onPointerDown={startDrag}
      onPointerMove={moveDrag}
      onPointerUp={endDrag}
      onPointerCancel={() => setDrag(null)}
      title="拖拽框选人物或主体"
    >
      {activeRect ? (
        <div
          className="roi-box"
          style={{
            left: `${activeRect.x * 100}%`,
            top: `${activeRect.y * 100}%`,
            width: `${activeRect.width * 100}%`,
            height: `${activeRect.height * 100}%`
          }}
        />
      ) : (
        <div className="roi-empty">在画面上拖拽框选主体</div>
      )}
    </div>
  );
}
