import assert from "node:assert/strict";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { TaskResultView } from "../src/components/TaskResultView";
import { extractCpuMotionAnalysis } from "../src/data/task-results";
import type { AnalysisResultManifest } from "../src/types/analysis";

const path = [
  { t: 0, x: 0.5, y: 0.5, z: 0 },
  { t: 0.5, x: 0.52, y: 0.5, z: 0.04 },
];

const manifest: AnalysisResultManifest = {
  schema_version: "1.0",
  analysis_id: "analysis_0123456789abcdef01234567",
  result_status: "ready",
  data_mode: "user_video_real",
  requested_outputs: ["video_preprocessing", "motion_analysis", "subject_path", "camera_path", "coaching"],
  outputs: {
    video_preprocessing: {
      video_id: "video_0123456789ab",
      source_video: { url: "/uploads/video_0123456789ab.mp4" },
      selected_clip: { start_time: 0, end_time: 4, duration: 4, url: "/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/selected_clip.mp4" },
      video_metadata: { duration: 4, width: 320, height: 180, fps: 10 },
      extracted_frames: ["/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/frames/frame_0001.jpg"],
      first_frame: "/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/frames/frame_0001.jpg",
      frame_count: 1,
      processing_status: "motion_analysis_completed",
      provenance: {}, warnings: [], errors: [],
    },
    motion_analysis: {
      status: "ready",
      reason_code: null,
      motion_type: "push_in",
      confidence: 0.73,
      confidence_semantics: "rule_signal_consistency_not_ml_probability",
      subject_scale_change: 0.18,
      background_translation: { x: 0.02, y: 0.001 },
    },
    subject_path: path,
    camera_path: path.map((point) => ({ ...point, x: -point.x })),
    motion_analysis_provenance: {
      source: "user_video",
      analysis_method: "cpu_opencv_rule_based_motion_analysis",
      roi_method: "cpu_opencv_tracker",
      camera_path_is_estimated_2d: true,
      is_mock: false,
    },
    coaching: {
      status: "ready",
      motion_type: "push_in",
      confidence: 0.73,
      subject_route: path,
      camera_route: path.map((point) => ({ ...point, x: -point.x })),
      composition_target: { center_x: 0.51, center_y: 0.5, tolerance_x: 0.08, tolerance_y: 0.08, description: "目标构图" },
      subject_scale_change: 0.18,
      movement_direction: "toward_subject",
      speed_and_rhythm: { duration_seconds: 0.5, mean_subject_speed: 0.04, peak_subject_speed: 0.06, mean_absolute_acceleration: 0.02, summary: "全片 0.5 秒，按真实速度推进。" },
      shooting_steps: ["以真实构图开始。", "按主体尺度增幅向前推进。"],
      common_mistakes: ["主体中心偏离真实目标"],
      equipment_tips: ["使用 1 倍主摄"],
      safety_notes: ["先检查前方路线"],
      evidence: {
        subject_center_displacement: { dx: 0.02, dy: 0.0 },
        subject_scale: { area_ratio: 1.1972 },
        background_motion: { horizontal_translation: 0.02, vertical_translation: 0.001, log_scale_change: 0.05 },
        speed_and_acceleration: { mean_subject_speed: 0.04, mean_absolute_acceleration: 0.02 },
        residual_jitter: 0.001,
        classification: { rule_confidence: 0.73 },
      },
      provenance: { source: "user_video", is_mock: false, coaching_method: "deterministic_rule_based_coaching" },
      warnings: ["二维规则教学。"],
    },
  },
  artifacts: [],
  provenance: {
    source: "ffmpeg_user_video_preprocessing",
    data_mode: "user_video_real",
    is_real_inference: false,
    is_real_training: false,
    is_user_video: true,
    is_current_upload_result: true,
  },
  warnings: ["人物路线和摄影机路线均为归一化二维教学估计，不是真实三维轨迹。"],
  errors: [],
  generated_at: "2026-07-17T00:00:00Z",
};

const extracted = extractCpuMotionAnalysis(manifest);
assert.ok(extracted);
assert.equal(extracted.motion_type, "push_in");
assert.equal(extracted.confidence, 0.73);

const markup = renderToStaticMarkup(<TaskResultView manifest={manifest} onReset={() => undefined} />);
assert.match(markup, /CPU 二维运镜分析/);
assert.match(markup, /推镜头/);
assert.match(markup, /规则一致度/);
assert.match(markup, /二维人物轨迹/);
assert.match(markup, /二维模拟摄影机路线/);
assert.match(markup, /不是三维摄影机位姿恢复/);
assert.match(markup, /scene-canvas/);
assert.match(markup, /CPU 规则教学/);
assert.match(markup, /数据驱动规则教学/);
assert.match(markup, /教学依据 evidence/);
assert.match(markup, /0\.0200/);
assert.match(markup, /按主体尺度增幅向前推进/);
assert.doesNotMatch(markup, /练习视频评分|Gaussian Splat Viewer|Mock 参考/);

const unavailable = {
  ...manifest,
  outputs: {
    ...manifest.outputs,
    motion_analysis: {
      status: "analysis_unavailable",
      reason_code: "ambiguous_motion_signals",
      motion_type: "unavailable",
      confidence: 0.24,
      confidence_semantics: "rule_signal_consistency_not_ml_probability",
    },
    subject_path: [],
    camera_path: [],
    coaching: {
      status: "coaching_unavailable",
      reason_code: "ambiguous_motion_signals",
      missing_signals: ["minimum_rule_confidence"],
      explanation: "真实信号不足。",
      suggested_action: "重新选择片段并框选主体。",
      motion_type: "unavailable",
      confidence: 0.24,
      subject_route: [],
      camera_route: [],
      provenance: { source: "user_video", is_mock: false, coaching_method: "deterministic_rule_based_coaching" },
      warnings: ["二维规则教学。"],
    },
  },
};
const unavailableMarkup = renderToStaticMarkup(<TaskResultView manifest={unavailable} onReset={() => undefined} />);
assert.match(unavailableMarkup, /ambiguous_motion_signals/);
assert.match(unavailableMarkup, /未伪造路线展示/);
assert.match(unavailableMarkup, /教学不可用/);
assert.match(unavailableMarkup, /重新选择片段并框选主体/);
assert.doesNotMatch(unavailableMarkup, /Mock 参考/);
assert.doesNotMatch(unavailableMarkup, /scene-canvas/);

console.log("CPU motion analysis frontend tests passed.");
