import * as THREE from "three";
import type { GaussianViewerResource, PublicGaussianSampleManifest } from "./types";

interface ViewerControls {
  target: THREE.Vector3;
  update(): void;
}

interface ViewerInstance {
  controls: ViewerControls | null;
  addSplatScene(
    path: string,
    options: {
      showLoadingUI: boolean;
      progressiveLoad: boolean;
      onProgress: (percentage: number) => void;
    },
  ): PromiseLike<void>;
  start(): void;
  stop(): void;
  forceRenderNextFrame(): void;
  dispose(): Promise<void>;
}

interface ViewerConstructor {
  new (options: Record<string, unknown>): ViewerInstance;
}

interface RendererCleanupHandle {
  domElement: { remove(): void };
  setAnimationLoop(callback: null): void;
  dispose(): void;
  forceContextLoss(): void;
}

export function createViewerDisposer(
  viewer: Pick<ViewerInstance, "stop" | "dispose">,
  renderer: RendererCleanupHandle,
  resizeObserver: Pick<ResizeObserver, "disconnect">,
) {
  let disposed = false;
  return async () => {
    if (disposed) return;
    disposed = true;
    resizeObserver.disconnect();
    viewer.stop();
    try {
      await viewer.dispose();
    } finally {
      renderer.setAnimationLoop(null);
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    }
  };
}

const INITIAL_CAMERA_POSITION = new THREE.Vector3(0, 1.5, 5);
const INITIAL_CAMERA_TARGET = new THREE.Vector3(0, 0, 0);

export async function createGaussianViewer(
  rootElement: HTMLElement,
  manifest: PublicGaussianSampleManifest,
  onProgress: (percentage: number) => void,
  onResourceCreated: (resource: GaussianViewerResource) => void,
): Promise<GaussianViewerResource> {
  const module = (await import("@mkkellogg/gaussian-splats-3d")) as unknown as {
    Viewer: ViewerConstructor;
  };
  const width = Math.max(rootElement.clientWidth, 1);
  const height = Math.max(rootElement.clientHeight, 1);
  const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setSize(width, height, false);
  rootElement.appendChild(renderer.domElement);

  const camera = new THREE.PerspectiveCamera(65, width / height, 0.1, 1000);
  camera.position.copy(INITIAL_CAMERA_POSITION);
  camera.lookAt(INITIAL_CAMERA_TARGET);

  const viewer = new module.Viewer({
    rootElement,
    renderer,
    camera,
    selfDrivenMode: true,
    useBuiltInControls: true,
    sharedMemoryForWorkers: false,
    cameraUp: [0, 1, 0],
    initialCameraPosition: INITIAL_CAMERA_POSITION.toArray(),
    initialCameraLookAt: INITIAL_CAMERA_TARGET.toArray(),
  });

  const resizeObserver = new ResizeObserver(() => {
    const nextWidth = Math.max(rootElement.clientWidth, 1);
    const nextHeight = Math.max(rootElement.clientHeight, 1);
    renderer.setSize(nextWidth, nextHeight, false);
    camera.aspect = nextWidth / nextHeight;
    camera.updateProjectionMatrix();
    viewer.forceRenderNextFrame();
  });
  resizeObserver.observe(rootElement);

  let disposed = false;
  const disposeHandles = createViewerDisposer(viewer, renderer, resizeObserver);
  const dispose = async () => {
    if (disposed) return;
    disposed = true;
    await disposeHandles();
  };

  const resource: GaussianViewerResource = {
    modelUrl: manifest.model_url,
    resetView() {
      camera.position.copy(INITIAL_CAMERA_POSITION);
      camera.lookAt(INITIAL_CAMERA_TARGET);
      if (viewer.controls) {
        viewer.controls.target.copy(INITIAL_CAMERA_TARGET);
        viewer.controls.update();
      }
      viewer.forceRenderNextFrame();
    },
    dispose,
  };
  onResourceCreated(resource);

  try {
    await viewer.addSplatScene(manifest.model_url, {
      showLoadingUI: false,
      progressiveLoad: false,
      onProgress: (percentage) => onProgress(Math.max(0, Math.min(100, Math.round(percentage)))),
    });
    if (disposed) throw new Error("Viewer 已在加载完成前释放。");
    viewer.start();
  } catch (error) {
    await dispose();
    throw error;
  }

  return resource;
}
