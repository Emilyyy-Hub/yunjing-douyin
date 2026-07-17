import assert from "node:assert/strict";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { AnalysisModeSelector } from "../src/components/AnalysisModeSelector";
import { AnalysisProgress } from "../src/components/AnalysisProgress";
import { TaskResultView } from "../src/components/TaskResultView";
import { buildAnalysisTaskRequest } from "../src/data/analysis-modes";
import { mockAnalysis } from "../src/data/mock-analysis";
import { extractCameraMotionResult, extractGaussianResult } from "../src/data/task-results";
import type { AnalysisResultManifest, AnalysisTaskStatusResponse } from "../src/types/analysis";

const roi = { x: 0.1, y: 0.2, width: 0.3, height: 0.4 };
const commonInput = {
  videoId: "video_0123456789ab",
  sceneId: "",
  startTime: 0,
  endTime: 4,
  roi,
  question: "How was this shot?",
};

assert.equal(buildAnalysisTaskRequest({ ...commonInput, mode: "mock" }).data_mode, "mock");
assert.deepEqual(buildAnalysisTaskRequest({ ...commonInput, mode: "user_video_real", roi: null }), {
  video_id: commonInput.videoId,
  start_time: commonInput.startTime,
  end_time: commonInput.endTime,
  data_mode: "user_video_real",
  requested_outputs: ["video_preprocessing", "motion_analysis", "subject_path", "camera_path", "coaching"],
});
assert.deepEqual(
  buildAnalysisTaskRequest({ ...commonInput, mode: "public_sample", sceneId: " approved-scene " }),
  { scene_id: "approved-scene", data_mode: "public_sample", requested_outputs: ["gaussian_model"] },
);
assert.throws(
  () => buildAnalysisTaskRequest({ ...commonInput, mode: "public_sample" }),
  /scene_id/,
);

const selectorMarkup = renderToStaticMarkup(
  <AnalysisModeSelector
    mode="public_sample"
    sceneId=""
    onModeChange={() => undefined}
    onSceneIdChange={() => undefined}
  />,
);
assert.match(selectorMarkup, /Mock 演示模式/);
assert.match(selectorMarkup, /公开样例模式/);
assert.match(selectorMarkup, /用户 CPU 分析模式/);
assert.match(selectorMarkup, /sample_unavailable/);

const failedTask: AnalysisTaskStatusResponse = {
  analysis_id: "analysis_0123456789abcdef01234567",
  status: "failed",
  stage: "analyzing_camera",
  progress: 20,
  data_mode: "user_video_real",
  result_status: "unavailable",
  warnings: [],
  error: {
    code: "runtime_unavailable",
    message: "真实计算环境尚未启用。",
    stage: "analyzing_camera",
    retryable: false,
  },
  updated_at: "2026-01-01T00:00:00Z",
};
const progressMarkup = renderToStaticMarkup(
  <AnalysisProgress
    mode="user_video_real"
    task={failedTask}
    error={failedTask.error}
    message=""
    restored
    polling={false}
    onRetryQuery={() => undefined}
    onReset={() => undefined}
  />,
);
assert.match(progressMarkup, /runtime_unavailable/);
assert.match(progressMarkup, /20%/);
assert.match(progressMarkup, /恢复查询/);
assert.doesNotMatch(progressMarkup, /Mock 演示数据/);

for (const code of [
  "input_unavailable",
  "runtime_unavailable",
  "sample_unavailable",
  "schema_invalid",
  "convention_unverified",
  "result_not_ready",
  "task_not_found",
  "task_interrupted",
  "internal_error",
  "video_not_found",
  "video_invalid",
  "clip_invalid",
  "ffmpeg_unavailable",
  "ffprobe_unavailable",
  "clipping_failed",
  "frame_extraction_failed",
  "output_unavailable",
] as const) {
  const errorMarkup = renderToStaticMarkup(
    <AnalysisProgress
      mode="user_video_real"
      task={{ ...failedTask, error: { ...failedTask.error!, code } }}
      error={{ ...failedTask.error!, code }}
      message=""
      restored={false}
      polling={false}
      onRetryQuery={() => undefined}
      onReset={() => undefined}
    />,
  );
  assert.match(errorMarkup, new RegExp(code));
  assert.doesNotMatch(errorMarkup, /scene-canvas|gaussian-viewer-canvas/);
}

const mockManifest: AnalysisResultManifest = {
  schema_version: "1.0",
  analysis_id: "analysis_0123456789abcdef01234567",
  result_status: "ready",
  data_mode: "mock",
  requested_outputs: ["analysis_result"],
  outputs: { analysis_result: mockAnalysis.result },
  artifacts: [],
  provenance: {
    source: "built_in_mock_analysis",
    data_mode: "mock",
    is_real_inference: false,
    is_real_training: false,
    is_user_video: false,
    is_current_upload_result: false,
  },
  warnings: [],
  generated_at: "2026-01-01T00:00:00Z",
};
assert.ok(extractCameraMotionResult(mockManifest));
assert.equal(extractGaussianResult(mockManifest), null);
const mockResultMarkup = renderToStaticMarkup(<TaskResultView manifest={mockManifest} onReset={() => undefined} />);
assert.match(mockResultMarkup, /built_in_mock_analysis/);
assert.match(mockResultMarkup, /mode-badge mock/);
assert.match(mockResultMarkup, /scene-canvas/);
assert.match(mockResultMarkup, /Gaussian Splat Viewer/);
assert.doesNotMatch(mockResultMarkup, /gaussian-viewer-canvas/);

const partialManifest: AnalysisResultManifest = {
  ...mockManifest,
  result_status: "partial",
  outputs: {},
};
const partialMarkup = renderToStaticMarkup(<TaskResultView manifest={partialManifest} onReset={() => undefined} />);
assert.match(partialMarkup, /partial/);
assert.doesNotMatch(partialMarkup, /scene-canvas/);
assert.doesNotMatch(partialMarkup, /gaussian-viewer-canvas/);

const preprocessingManifest: AnalysisResultManifest = {
  ...mockManifest,
  data_mode: "user_video_real",
  requested_outputs: ["video_preprocessing"],
  outputs: {
    video_preprocessing: {
      video_id: "video_0123456789ab",
      source_video: { url: "/uploads/video_0123456789ab.mp4" },
      selected_clip: { start_time: 0, end_time: 4, duration: 4, url: "/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/selected_clip.mp4" },
      video_metadata: { duration: 5, width: 160, height: 120, fps: 10, codec: "mpeg4" },
      extracted_frames: ["/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/frames/frame_0001.jpg"],
      first_frame: "/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/frames/frame_0001.jpg",
      frame_count: 1,
      processing_status: "awaiting_roi",
      provenance: { roi_tracking_performed: false, opencv_motion_analysis_performed: false },
      warnings: [],
      errors: [],
    },
  },
  provenance: {
    source: "ffmpeg_user_video_preprocessing",
    data_mode: "user_video_real",
    is_real_inference: false,
    is_real_training: false,
    is_user_video: true,
    is_current_upload_result: true,
  },
};
const preprocessingMarkup = renderToStaticMarkup(<TaskResultView manifest={preprocessingManifest} onReset={() => undefined} />);
assert.match(preprocessingMarkup, /真实视频预处理完成/);
assert.match(preprocessingMarkup, /awaiting_roi/);
assert.match(preprocessingMarkup, /frame_0001.jpg/);
assert.doesNotMatch(preprocessingMarkup, /scene-canvas|gaussian-viewer-canvas/);

const gaussianSample = {
  schema_version: "1.0",
  scene_id: "licensed-sample",
  status: "completed",
  provider: "external_public_sample",
  data_mode: "public_sample",
  source: "licensed-test-fixture",
  source_url: "https://example.invalid/source",
  asset_license: "test-only",
  redistribution_allowed: false,
  data_nature: "external_pre_generated_gaussian",
  format: "ksplat",
  file_size_bytes: 1,
  model_url: "/api/gaussian/samples/licensed-sample/model.ksplat",
  is_real_training: false,
  is_user_video: false,
  is_current_upload_result: false,
  vggt_real_inference_enabled: false,
  user_video_3dgs_training_enabled: false,
};
const publicManifest: AnalysisResultManifest = {
  ...mockManifest,
  data_mode: "public_sample",
  outputs: { gaussian_sample: gaussianSample },
  artifacts: [{ name: "gaussian_model", status: "ready", url: gaussianSample.model_url }],
  provenance: {
    source: "licensed-test-fixture",
    data_mode: "public_sample",
    is_real_inference: false,
    is_real_training: false,
    is_user_video: false,
    is_current_upload_result: false,
  },
};
assert.ok(extractGaussianResult(publicManifest));
const publicMarkup = renderToStaticMarkup(<TaskResultView manifest={publicManifest} onReset={() => undefined} />);
assert.match(publicMarkup, /公开预生成样例/);
assert.match(publicMarkup, /gaussian-viewer-canvas/);

console.log("Frontend data mode boundary tests passed.");
