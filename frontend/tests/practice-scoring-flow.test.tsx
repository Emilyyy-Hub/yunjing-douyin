import assert from "node:assert/strict";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";

import {
  createPracticeScoringTask,
  getSavedAnalysisId,
  getSavedPracticeAnalysisId,
  saveAnalysisId,
} from "../src/api/client";
import { PracticeScoreReport } from "../src/components/PracticeScoreReport";
import { extractPracticeScoring } from "../src/data/task-results";
import type { AnalysisResultManifest, PracticeScoreReady, PracticeScoreUnavailable } from "../src/types/analysis";

const storage = new Map<string, string>();
Object.assign(globalThis, {
  window: {
    setTimeout,
    clearTimeout,
    localStorage: {
      getItem: (key: string) => storage.get(key) ?? null,
      setItem: (key: string, value: string) => storage.set(key, value),
      removeItem: (key: string) => storage.delete(key),
    },
  },
});

const referenceId = "analysis_0123456789abcdef01234567";
const practiceId = "analysis_abcdefabcdefabcdefabcdef";
saveAnalysisId(referenceId);
let createdBody: Record<string, unknown> | null = null;
globalThis.fetch = async (_input, init) => {
  createdBody = JSON.parse(String(init?.body)) as Record<string, unknown>;
  return new Response(JSON.stringify({ analysis_id: practiceId, status: "pending" }), {
    status: 202,
    headers: { "Content-Type": "application/json" },
  });
};

async function main() {
  await createPracticeScoringTask({
    task_type: "practice_scoring",
    reference_analysis_id: referenceId,
    practice_video_id: "video_abcdefabcdef",
    start_time: 0,
    end_time: 4,
    data_mode: "user_video_real",
    requested_outputs: ["practice_scoring"],
  });
  assert.equal(getSavedAnalysisId(), referenceId, "practice creation must preserve the reference analysis id");
  assert.equal(getSavedPracticeAnalysisId(), practiceId, "practice task must use a separate refresh key");
  assert.equal(createdBody?.reference_analysis_id, referenceId);
  assert.equal(createdBody?.practice_video_id, "video_abcdefabcdef");
  assert.equal("roi" in (createdBody ?? {}), false, "practice ROI must be submitted only after real preprocessing");

  const ready: PracticeScoreReady = {
    status: "ready",
    reference_analysis_id: referenceId,
    practice_video_id: "video_abcdefabcdef",
    stability_score: 80,
    subject_centering_score: 70,
    subject_scale_score: 60,
    movement_direction_score: 90,
    rhythm_score: 50,
    overall_score: 72.5,
    metric_weights: { stability_score: 0.25, subject_centering_score: 0.2, subject_scale_score: 0.2, movement_direction_score: 0.2, rhythm_score: 0.15 },
    issue_segments: [{ start_time: 1, end_time: 1.4, issue_type: "rhythm", severity: "medium", explanation: "速度变化偏大。", correction: "分阶段练习。" }],
    strengths: ["移动方向表现稳定。"],
    weaknesses: ["节奏需要加强。"],
    improvement_actions: ["分阶段练习。"],
    warnings: ["二维规则评分。"],
    provenance: { uses_practice_video_signals: true, is_real_inference: false },
  };
  const manifest = {
    schema_version: "1.0",
    analysis_id: practiceId,
    result_status: "ready",
    data_mode: "user_video_real",
    requested_outputs: ["practice_scoring"],
    outputs: { practice_scoring: ready, reference_analysis_id: referenceId, practice_video_id: "video_abcdefabcdef" },
    artifacts: [],
    provenance: { source: "cpu_rule_based_practice_scoring", data_mode: "user_video_real", is_real_inference: false, is_real_training: false, is_user_video: true, is_current_upload_result: true },
    warnings: [],
    errors: [],
    generated_at: "2026-07-17T00:00:00Z",
  } satisfies AnalysisResultManifest;
  assert.equal(extractPracticeScoring(manifest)?.status, "ready");
  const markup = renderToStaticMarkup(<PracticeScoreReport scoring={ready} />);
  assert.match(markup, /72.5/);
  assert.match(markup, /1.0s–1.4s/);
  assert.match(markup, /二维规则评分/);

  const unavailable: PracticeScoreUnavailable = {
    status: "score_unavailable",
    reason_code: "required_signals_unavailable",
    missing_signals: ["practice_roi_track_coverage"],
    explanation: "必要信号不可用。",
    suggested_action: "重新框选。",
    reference_analysis_id: referenceId,
    practice_video_id: "video_abcdefabcdef",
    overall_score: null,
    metric_weights: ready.metric_weights,
    issue_segments: [], strengths: [], weaknesses: [], improvement_actions: [], warnings: [], provenance: {},
  };
  const unavailableMarkup = renderToStaticMarkup(<PracticeScoreReport scoring={unavailable} />);
  assert.match(unavailableMarkup, /score_unavailable|required_signals_unavailable/);
  assert.doesNotMatch(unavailableMarkup, /总分/);
  console.log("Practice scoring frontend tests passed.");
}

void main();
