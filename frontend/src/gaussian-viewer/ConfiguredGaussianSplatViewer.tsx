import * as React from "react";
import { fetchPublicGaussianSample } from "./api";
import { GaussianSplatViewer } from "./GaussianSplatViewer";
import type { PublicGaussianSampleManifest } from "./types";


const CONFIGURED_SCENE_ID = import.meta.env?.VITE_GAUSSIAN_SAMPLE_ID?.trim() ?? "";

export function ConfiguredGaussianSplatViewer() {
  const [manifest, setManifest] = React.useState<PublicGaussianSampleManifest | null>(null);
  const [configurationError, setConfigurationError] = React.useState("");

  React.useEffect(() => {
    if (!CONFIGURED_SCENE_ID) return undefined;
    const controller = new AbortController();
    setConfigurationError("");
    fetchPublicGaussianSample(CONFIGURED_SCENE_ID, controller.signal)
      .then(setManifest)
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setManifest(null);
        setConfigurationError(error instanceof Error ? error.message : "公开 Gaussian 样例配置读取失败。");
      });
    return () => controller.abort();
  }, []);

  return (
    <div className="configured-gaussian-viewer">
      {configurationError ? <div className="message warning">{configurationError}</div> : null}
      <GaussianSplatViewer manifest={manifest} />
    </div>
  );
}
