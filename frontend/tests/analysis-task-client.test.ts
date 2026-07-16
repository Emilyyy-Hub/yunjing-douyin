import assert from "node:assert/strict";
import {
  createAnalysisTask,
  getAnalysisResult,
  getSavedAnalysisId,
  pollAnalysisTask,
  resumeSavedAnalysisTask,
} from "../src/api/client";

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

const responses: unknown[] = [
  { analysis_id: "analysis_0123456789abcdef01234567", status: "pending" },
  {
    analysis_id: "analysis_0123456789abcdef01234567",
    status: "succeeded",
    stage: "completed",
    progress: 100,
    data_mode: "mock",
    result_status: "ready",
    warnings: [],
    error: null,
    updated_at: "2026-01-01T00:00:00Z",
  },
  {
    schema_version: "1.0",
    analysis_id: "analysis_0123456789abcdef01234567",
    result_status: "ready",
    data_mode: "mock",
    requested_outputs: ["analysis_result"],
    outputs: { analysis_result: {} },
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
  },
  {
    analysis_id: "analysis_0123456789abcdef01234567",
    status: "succeeded",
    stage: "completed",
    progress: 100,
    data_mode: "mock",
    result_status: "ready",
    warnings: [],
    error: null,
    updated_at: "2026-01-01T00:00:00Z",
  },
];

const requests: Array<{ url: string; method: string }> = [];
globalThis.fetch = async (input, init) => {
  requests.push({ url: String(input), method: init?.method ?? "GET" });
  return new Response(JSON.stringify(responses.shift()), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
};

async function main() {
  const created = await createAnalysisTask({ video_id: "video_0123456789ab", data_mode: "mock" });
  assert.equal(getSavedAnalysisId(), created.analysis_id);

  const completed = await pollAnalysisTask(created.analysis_id, { intervalMs: 200 });
  assert.equal(completed.status, "succeeded");

  const result = await getAnalysisResult(created.analysis_id);
  assert.equal(result.provenance.is_real_inference, false);

  const resumed = await resumeSavedAnalysisTask({ intervalMs: 200 });
  assert.equal(resumed?.analysis_id, created.analysis_id);
  assert.deepEqual(requests.map((request) => request.method), ["POST", "GET", "GET", "GET"]);
  assert.equal(requests.filter((request) => request.method === "POST").length, 1, "resume must not create another task");

  console.log("Analysis task client boundary tests passed.");
}

void main();
