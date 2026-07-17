import type { Roi } from "../types/analysis";

export interface DisplayRect {
  left: number;
  top: number;
  width: number;
  height: number;
}

function clamp(value: number) {
  return Math.min(1, Math.max(0, value));
}

export function displayPointToNormalized(clientX: number, clientY: number, rect: DisplayRect) {
  if (rect.width <= 0 || rect.height <= 0) throw new Error("ROI 显示区域尺寸无效。");
  return {
    x: clamp((clientX - rect.left) / rect.width),
    y: clamp((clientY - rect.top) / rect.height),
  };
}

export function normalizedRoiFromPoints(start: { x: number; y: number }, end: { x: number; y: number }): Roi {
  return {
    x: Math.min(start.x, end.x),
    y: Math.min(start.y, end.y),
    width: Math.abs(end.x - start.x),
    height: Math.abs(end.y - start.y),
  };
}

export function validateNormalizedRoi(roi: Roi | null, imageWidth: number, imageHeight: number): string {
  if (!roi) return "请先在真实首帧上框选主体。";
  const values = [roi.x, roi.y, roi.width, roi.height];
  if (!values.every(Number.isFinite)) return "ROI 坐标必须是有限数值。";
  if (roi.x < 0 || roi.y < 0 || roi.width <= 0 || roi.height <= 0 || roi.x + roi.width > 1 || roi.y + roi.height > 1) {
    return "ROI 必须完整位于画面内。";
  }
  if (roi.width * imageWidth < 8 || roi.height * imageHeight < 8) return "ROI 的原图像素宽高必须至少为 8。";
  return "";
}
