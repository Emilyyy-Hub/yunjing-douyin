import * as React from "react";
import { GAUSSIAN_VIEWER_VERSION } from "./config";
import { validatePublicGaussianManifest } from "./manifest";
import type {
  GaussianViewerResource,
  GaussianViewerStatus,
  PublicGaussianSampleManifest,
} from "./types";
import { createGaussianViewer } from "./viewerAdapter";

interface GaussianSplatViewerProps {
  manifest: unknown;
}

const STATUS_LABELS: Record<GaussianViewerStatus, string> = {
  unconfigured: "未配置",
  ready: "等待加载",
  loading: "加载中",
  success: "加载成功",
  failed: "加载失败",
  unsupported: "格式不支持",
};

function truthLabel(value: boolean) {
  return value ? "是" : "否";
}

export function GaussianSplatViewer({ manifest: rawManifest }: GaussianSplatViewerProps) {
  const validation = React.useMemo(() => validatePublicGaussianManifest(rawManifest), [rawManifest]);
  const [status, setStatus] = React.useState<GaussianViewerStatus>(
    validation.valid ? "ready" : validation.status,
  );
  const [message, setMessage] = React.useState(validation.valid ? "点击加载后才会创建 WebGL Viewer。" : validation.message);
  const [progress, setProgress] = React.useState(0);
  const [isFullscreen, setIsFullscreen] = React.useState(false);
  const panelRef = React.useRef<HTMLElement | null>(null);
  const canvasRootRef = React.useRef<HTMLDivElement | null>(null);
  const resourceRef = React.useRef<GaussianViewerResource | null>(null);
  const generationRef = React.useRef(0);
  const loadingUrlRef = React.useRef<string | null>(null);
  const validationKey = validation.valid
    ? `${validation.manifest.scene_id}|${validation.manifest.model_url}|${validation.manifest.format}`
    : `${validation.status}|${validation.message}`;

  const disposeCurrent = React.useCallback(async () => {
    const resource = resourceRef.current;
    resourceRef.current = null;
    loadingUrlRef.current = null;
    if (resource) {
      try {
        await resource.dispose();
      } catch {
        // The adapter's finally block has already released renderer-owned resources.
      }
    }
  }, []);

  React.useEffect(() => {
    generationRef.current += 1;
    void disposeCurrent();
    setProgress(0);
    setStatus(validation.valid ? "ready" : validation.status);
    setMessage(validation.valid ? "点击加载后才会创建 WebGL Viewer。" : validation.message);
  }, [disposeCurrent, validationKey]);

  React.useEffect(() => {
    const handleFullscreenChange = () => {
      setIsFullscreen(document.fullscreenElement === panelRef.current);
    };
    document.addEventListener("fullscreenchange", handleFullscreenChange);
    return () => document.removeEventListener("fullscreenchange", handleFullscreenChange);
  }, []);

  React.useEffect(
    () => () => {
      generationRef.current += 1;
      void disposeCurrent();
    },
    [disposeCurrent],
  );

  async function loadViewer(manifest: PublicGaussianSampleManifest) {
    const root = canvasRootRef.current;
    if (!root || loadingUrlRef.current === manifest.model_url) return;
    if (resourceRef.current?.modelUrl === manifest.model_url) {
      setStatus("success");
      return;
    }

    const generation = generationRef.current + 1;
    generationRef.current = generation;
    loadingUrlRef.current = manifest.model_url;
    setStatus("loading");
    setProgress(0);
    setMessage("正在加载外部预生成 Gaussian 资源……");
    await disposeCurrent();
    loadingUrlRef.current = manifest.model_url;

    try {
      const resource = await createGaussianViewer(
        root,
        manifest,
        (nextProgress) => {
          if (generationRef.current === generation) setProgress(nextProgress);
        },
        (createdResource) => {
          if (generationRef.current === generation) resourceRef.current = createdResource;
          else void createdResource.dispose();
        },
      );
      if (generationRef.current !== generation) {
        await resource.dispose();
        return;
      }
      resourceRef.current = resource;
      loadingUrlRef.current = null;
      setProgress(100);
      setStatus("success");
      setMessage("公开 Gaussian 样例已加载；它不是当前用户视频的重建结果。");
    } catch (error) {
      if (generationRef.current !== generation) return;
      if (resourceRef.current?.modelUrl === manifest.model_url) resourceRef.current = null;
      loadingUrlRef.current = null;
      setStatus("failed");
      setMessage(error instanceof Error ? error.message : "Gaussian Viewer 加载失败。");
    }
  }

  async function handleLoadOrRetry() {
    const latest = validatePublicGaussianManifest(rawManifest);
    if (!latest.valid) {
      setStatus(latest.status);
      setMessage(latest.message);
      return;
    }
    await loadViewer(latest.manifest);
  }

  async function handleFullscreen() {
    const panel = panelRef.current;
    if (!panel) return;
    try {
      if (document.fullscreenElement === panel) await document.exitFullscreen();
      else await panel.requestFullscreen();
    } catch {
      setMessage("浏览器拒绝进入全屏模式。");
    }
  }

  const sample = validation.valid ? validation.manifest : null;
  return (
    <section ref={panelRef} className={`panel gaussian-viewer-panel${isFullscreen ? " fullscreen" : ""}`}>
      <div className="gaussian-viewer-header">
        <div>
          <div className="section-title">Gaussian Splat Viewer</div>
          <p className="hint">独立于 Camera Motion Viewer · Viewer {GAUSSIAN_VIEWER_VERSION}</p>
        </div>
        <span className={`gaussian-status ${status}`}>{STATUS_LABELS[status]}</span>
      </div>

      <div ref={canvasRootRef} className="gaussian-viewer-canvas" aria-label="Gaussian Splat 画布">
        {status !== "success" && status !== "loading" ? <p>{message}</p> : null}
        {status === "loading" ? (
          <div className="gaussian-loading" role="status">
            <span>加载中 {progress}%</span>
            <progress max="100" value={progress} />
          </div>
        ) : null}
      </div>

      <div className="gaussian-viewer-controls">
        {sample && status !== "success" ? (
          <button type="button" className="secondary-button" disabled={status === "loading"} onClick={handleLoadOrRetry}>
            {status === "failed" ? "安全重试" : "加载公开样例"}
          </button>
        ) : null}
        <button type="button" className="secondary-button" disabled={status !== "success"} onClick={() => resourceRef.current?.resetView()}>
          重置视角
        </button>
        <button type="button" className="secondary-button" onClick={handleFullscreen}>
          {isFullscreen ? "退出全屏" : "全屏查看"}
        </button>
      </div>

      {status === "success" ? <p className="hint">左键旋转，滚轮缩放，右键平移。</p> : null}
      <dl className="gaussian-truth-grid">
        <div><dt>数据模式</dt><dd>{sample ? "公开样例" : "未配置"}</dd></div>
        <div><dt>数据性质</dt><dd>{sample ? "外部预生成 Gaussian 资源" : "无资源"}</dd></div>
        <div><dt>Gaussian 格式</dt><dd>{sample?.format.toUpperCase() ?? "未配置"}</dd></div>
        <div><dt>资产许可</dt><dd>{sample?.asset_license ?? "尚未审核"}</dd></div>
        <div><dt>允许重新分发</dt><dd>{truthLabel(sample?.redistribution_allowed ?? false)}</dd></div>
        <div><dt>当前系统训练</dt><dd>{truthLabel(sample?.is_real_training ?? false)}</dd></div>
        <div><dt>属于用户视频</dt><dd>{truthLabel(sample?.is_user_video ?? false)}</dd></div>
        <div><dt>当前上传结果</dt><dd>{truthLabel(sample?.is_current_upload_result ?? false)}</dd></div>
        <div><dt>VGGT 真实推理</dt><dd>{sample?.vggt_real_inference_enabled ? "已启用" : "未启用"}</dd></div>
        <div><dt>用户视频 3DGS 训练</dt><dd>{sample?.user_video_3dgs_training_enabled ? "已启用" : "未启用"}</dd></div>
        <div><dt>来源</dt><dd>{sample?.source ?? "尚未配置"}</dd></div>
      </dl>
    </section>
  );
}
