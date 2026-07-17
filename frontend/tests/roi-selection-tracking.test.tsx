import assert from "node:assert/strict";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { pollAnalysisTask, submitSubjectRoi } from "../src/api/client";
import { VideoPreprocessingResult } from "../src/components/VideoPreprocessingResult";
import { displayPointToNormalized, normalizedRoiFromPoints, validateNormalizedRoi } from "../src/data/roi-selection";
import type { SubjectTrackingOutput, VideoPreprocessingResult as PreprocessingData } from "../src/types/analysis";

Object.assign(globalThis, { window: { setTimeout, clearTimeout } });

const start = displayPointToNormalized(200, 100, { left: 100, top: 50, width: 400, height: 200 });
const end = displayPointToNormalized(500, 250, { left: 100, top: 50, width: 400, height: 200 });
assert.deepEqual(start, { x: 0.25, y: 0.25 });
assert.deepEqual(end, { x: 1, y: 1 });
assert.deepEqual(normalizedRoiFromPoints(start, end), { x: 0.25, y: 0.25, width: 0.75, height: 0.75 });
assert.equal(validateNormalizedRoi({ x: 0.1, y: 0.2, width: 0.3, height: 0.4 }, 320, 180), "");
assert.match(validateNormalizedRoi({ x: 0.1, y: 0.2, width: 0.01, height: 0.01 }, 320, 180), /至少为 8/);

const preprocessing: PreprocessingData = {
  video_id: "video_0123456789ab",
  source_video: { url: "/uploads/video_0123456789ab.mp4" },
  selected_clip: { start_time: 0, end_time: 4, duration: 4, url: "/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/selected_clip.mp4" },
  video_metadata: { duration: 5, width: 320, height: 180, fps: 10, codec: "mpeg4" },
  extracted_frames: ["/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/frames/frame_0001.jpg"],
  first_frame: "/processed/tasks/analysis_0123456789abcdef01234567/preprocessing/frames/frame_0001.jpg",
  frame_count: 1,
  frame_interval: 0.5,
  processing_status: "awaiting_roi",
  provenance: {},
  warnings: [],
  errors: [],
};
const awaitingMarkup = renderToStaticMarkup(
  <VideoPreprocessingResult result={preprocessing} analysisId="analysis_0123456789abcdef01234567" tracking={null} submitError="" onSubmitRoi={async () => undefined} onReset={() => undefined} />,
);
assert.match(awaitingMarkup, /真实首帧/);
assert.match(awaitingMarkup, /开始跟踪/);
assert.match(awaitingMarkup, /roi-overlay/);

const tracking: SubjectTrackingOutput = {
  selected_roi: { analysis_id: "analysis_0123456789abcdef01234567", video_id: preprocessing.video_id, frame_index: 0, coordinate_space: "normalized_top_left", x: 0.1, y: 0.2, width: 0.3, height: 0.4 },
  roi_track: [{ frame_index: 0, timestamp: 0, bbox: { x: 0.1, y: 0.2, width: 0.3, height: 0.4 }, tracking_status: "tracked" }],
  tracking_summary: { status: "tracking_completed", reason_code: null, total_frame_count: 1, tracked_frame_count: 1, lost_frame_count: 0, tracking_coverage: 1, minimum_tracking_coverage: 0.7, longest_lost_run: 0, tracker_name: "MIL", opencv_version: "4.12.0" },
  processing_status: "tracking_completed",
  tracking_provenance: { is_mock: false },
};
const completedMarkup = renderToStaticMarkup(
  <VideoPreprocessingResult result={{ ...preprocessing, processing_status: "tracking_completed" }} analysisId="analysis_0123456789abcdef01234567" tracking={tracking} submitError="" onSubmitRoi={async () => undefined} onReset={() => undefined} />,
);
assert.match(completedMarkup, /100.0%/);
assert.match(completedMarkup, /MIL/);
assert.doesNotMatch(completedMarkup, /开始跟踪/);

const requests: Array<{ url: string; body?: string }> = [];
globalThis.fetch = async (input, init) => {
  requests.push({ url: String(input), body: typeof init?.body === "string" ? init.body : undefined });
  return new Response(JSON.stringify({
    analysis_id: "analysis_0123456789abcdef01234567",
    status: init?.method === "POST" ? "running" : "awaiting_input",
    stage: init?.method === "POST" ? "validating_roi" : "awaiting_roi",
    progress: init?.method === "POST" ? 55 : 50,
    data_mode: "user_video_real",
    task_type: "motion_analysis",
    video_id: preprocessing.video_id,
    roi: null,
    result_status: "ready",
    warnings: [],
    error: null,
    updated_at: "2026-01-01T00:00:00Z",
  }), { status: 200, headers: { "Content-Type": "application/json" } });
};
async function main() {
  await submitSubjectRoi("analysis_0123456789abcdef01234567", tracking.selected_roi);
  const paused = await pollAnalysisTask("analysis_0123456789abcdef01234567", { intervalMs: 200 });
  assert.equal(paused.status, "awaiting_input");
  assert.equal(requests.length, 2, "awaiting_input must stop polling without another timer request");
  assert.match(requests[0].url, /\/roi$/);
  assert.equal(JSON.parse(requests[0].body ?? "{}").coordinate_space, "normalized_top_left");
  console.log("ROI selection and tracking frontend tests passed.");
}

void main();
