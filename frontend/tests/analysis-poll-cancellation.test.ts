import assert from "node:assert/strict";

import { pollAnalysisTask } from "../src/api/client";

Object.assign(globalThis, {
  window: { setTimeout, clearTimeout },
});

let fetchCount = 0;
globalThis.fetch = async () => {
  fetchCount += 1;
  return new Response(JSON.stringify({
    analysis_id: "analysis_0123456789abcdef01234567",
    status: "running",
    stage: "extracting_frames",
    progress: 10,
    data_mode: "mock",
    result_status: "unavailable",
    warnings: [],
    error: null,
    updated_at: "2026-01-01T00:00:00Z",
  }), { status: 200, headers: { "Content-Type": "application/json" } });
};

async function main() {
  const controller = new AbortController();
  const polling = pollAnalysisTask("analysis_0123456789abcdef01234567", {
    intervalMs: 200,
    signal: controller.signal,
  });
  setTimeout(() => controller.abort(), 20);
  await assert.rejects(polling, (error: unknown) => error instanceof DOMException && error.name === "AbortError");
  await new Promise((resolve) => setTimeout(resolve, 250));
  assert.equal(fetchCount, 1, "aborted polling must not issue another status request");
  console.log("Analysis polling cancellation tests passed.");
}

void main();
