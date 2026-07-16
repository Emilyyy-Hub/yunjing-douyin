import assert from "node:assert/strict";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";

import { AnalysisResult } from "../src/components/AnalysisResult";
import { mockAnalysis } from "../src/data/mock-analysis";
import { GaussianSplatViewer } from "../src/gaussian-viewer/GaussianSplatViewer";
import { validatePublicGaussianManifest } from "../src/gaussian-viewer/manifest";
import { createViewerDisposer } from "../src/gaussian-viewer/viewerAdapter";


const validManifest = {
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
  model_url: "https://example.invalid/sample.ksplat",
  is_real_training: false,
  is_user_video: false,
  is_current_upload_result: false,
  vggt_real_inference_enabled: false,
  user_video_3dgs_training_enabled: false,
};

assert.equal(validatePublicGaussianManifest(null).status, "unconfigured");
assert.equal(
  validatePublicGaussianManifest({ ...validManifest, data_mode: undefined }).status,
  "failed",
);
assert.equal(
  validatePublicGaussianManifest({ ...validManifest, format: "obj" }).status,
  "unsupported",
);
assert.equal(
  validatePublicGaussianManifest({ ...validManifest, is_user_video: true }).status,
  "failed",
);
assert.equal(validatePublicGaussianManifest(validManifest).valid, true);

const markup = renderToStaticMarkup(<GaussianSplatViewer manifest={null} />);
assert.match(markup, /未配置/);
assert.match(markup, /当前上传结果/);
assert.match(markup, /VGGT 真实推理/);

const resultMarkup = renderToStaticMarkup(
  <AnalysisResult result={mockAnalysis.result} onReset={() => undefined} />,
);
assert.match(resultMarkup, /三维路线演示/);
assert.match(resultMarkup, /Gaussian Splat Viewer/);
assert.match(resultMarkup, /路线来自 Mock 数据文件/);

const cleanupCalls = {
  disconnect: 0,
  stop: 0,
  viewerDispose: 0,
  setAnimationLoop: 0,
  rendererDispose: 0,
  forceContextLoss: 0,
  remove: 0,
};
const dispose = createViewerDisposer(
  {
    stop: () => cleanupCalls.stop++,
    dispose: async () => {
      cleanupCalls.viewerDispose++;
    },
  },
  {
    domElement: { remove: () => cleanupCalls.remove++ },
    setAnimationLoop: () => cleanupCalls.setAnimationLoop++,
    dispose: () => cleanupCalls.rendererDispose++,
    forceContextLoss: () => cleanupCalls.forceContextLoss++,
  },
  { disconnect: () => cleanupCalls.disconnect++ },
);

async function verifyCleanup() {
  await dispose();
  await dispose();
  assert.deepEqual(cleanupCalls, {
    disconnect: 1,
    stop: 1,
    viewerDispose: 1,
    setAnimationLoop: 1,
    rendererDispose: 1,
    forceContextLoss: 1,
    remove: 1,
  });
  console.log("Gaussian Viewer boundary tests passed.");
}

void verifyCleanup();
