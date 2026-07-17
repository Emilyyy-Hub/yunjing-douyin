import type {
  AnalysisResultManifest,
  AnalysisTaskError,
  AnalysisTaskStatusResponse,
  CreateAnalysisTaskRequest,
  CreateAnalysisTaskResponse,
  SubmitSubjectRoiRequest,
  VideoUploadResponse,
} from "../types/analysis";

const SAVED_ANALYSIS_ID_KEY = "yunjing.active-analysis-id";
const SAVED_PRACTICE_ANALYSIS_ID_KEY = "yunjing.active-practice-analysis-id";

export class AnalysisApiError extends Error {
  readonly detail: AnalysisTaskError | null;

  constructor(message: string, detail: AnalysisTaskError | null = null) {
    super(message);
    this.name = "AnalysisApiError";
    this.detail = detail;
  }
}

async function requestJson<T>(input: RequestInfo | URL, init?: RequestInit): Promise<T> {
  const response = await fetch(input, init);
  if (response.ok) return response.json() as Promise<T>;

  let message = `请求失败（HTTP ${response.status}）。`;
  let detail: AnalysisTaskError | null = null;
  try {
    const payload = (await response.json()) as { detail?: string | AnalysisTaskError };
    if (typeof payload.detail === "string") message = payload.detail;
    else if (payload.detail) {
      detail = payload.detail;
      message = payload.detail.message;
    }
  } catch {
    // Keep the safe HTTP-only message; never expose a server stack here.
  }
  throw new AnalysisApiError(message, detail);
}

export async function uploadVideo(file: File): Promise<VideoUploadResponse> {
  const formData = new FormData();
  formData.append("file", file);

  const response = await fetch("/api/videos", {
    method: "POST",
    body: formData
  });

  if (!response.ok) {
    let message = "视频上传失败，请稍后重试。";
    try {
      const payload = (await response.json()) as { detail?: string };
      if (payload.detail) message = payload.detail;
    } catch {
      // Keep the default user-facing message.
    }
    throw new Error(message);
  }

  return response.json() as Promise<VideoUploadResponse>;
}

export async function createAnalysisTask(
  request: CreateAnalysisTaskRequest,
  signal?: AbortSignal,
): Promise<CreateAnalysisTaskResponse> {
  const response = await requestJson<CreateAnalysisTaskResponse>("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
    signal,
  });
  saveAnalysisId(response.analysis_id);
  return response;
}

export async function createPracticeScoringTask(
  request: CreateAnalysisTaskRequest,
  signal?: AbortSignal,
): Promise<CreateAnalysisTaskResponse> {
  const response = await requestJson<CreateAnalysisTaskResponse>("/api/analyze", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
    signal,
  });
  savePracticeAnalysisId(response.analysis_id);
  return response;
}

export function getAnalysisTask(analysisId: string, signal?: AbortSignal): Promise<AnalysisTaskStatusResponse> {
  return requestJson<AnalysisTaskStatusResponse>(`/api/analyze/${encodeURIComponent(analysisId)}`, { signal });
}

export function getAnalysisResult(analysisId: string, signal?: AbortSignal): Promise<AnalysisResultManifest> {
  return requestJson<AnalysisResultManifest>(`/api/analyze/${encodeURIComponent(analysisId)}/result`, { signal });
}

export function submitSubjectRoi(
  analysisId: string,
  request: SubmitSubjectRoiRequest,
  signal?: AbortSignal,
): Promise<AnalysisTaskStatusResponse> {
  return requestJson<AnalysisTaskStatusResponse>(`/api/analyze/${encodeURIComponent(analysisId)}/roi`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
    signal,
  });
}

export interface PollAnalysisTaskOptions {
  intervalMs?: number;
  timeoutMs?: number;
  signal?: AbortSignal;
  onUpdate?: (task: AnalysisTaskStatusResponse) => void;
}

function wait(milliseconds: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    if (signal?.aborted) {
      reject(new DOMException("轮询已取消。", "AbortError"));
      return;
    }
    const handleAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException("轮询已取消。", "AbortError"));
    };
    const timer = window.setTimeout(() => {
      signal?.removeEventListener("abort", handleAbort);
      resolve();
    }, milliseconds);
    signal?.addEventListener("abort", handleAbort, { once: true });
  });
}

export async function pollAnalysisTask(
  analysisId: string,
  options: PollAnalysisTaskOptions = {},
): Promise<AnalysisTaskStatusResponse> {
  const intervalMs = Math.max(200, options.intervalMs ?? 800);
  const timeoutMs = Math.max(intervalMs, options.timeoutMs ?? 60_000);
  const startedAt = Date.now();

  while (true) {
    const task = await getAnalysisTask(analysisId, options.signal);
    if (options.signal?.aborted) throw new DOMException("轮询已取消。", "AbortError");
    options.onUpdate?.(task);
    if (["awaiting_input", "succeeded", "failed", "cancelled"].includes(task.status)) return task;
    if (Date.now() - startedAt >= timeoutMs) throw new AnalysisApiError("任务状态轮询超时。", null);
    await wait(intervalMs, options.signal);
  }
}

export function saveAnalysisId(analysisId: string): void {
  if (typeof window !== "undefined" && window.localStorage) {
    window.localStorage.setItem(SAVED_ANALYSIS_ID_KEY, analysisId);
  }
}

export function getSavedAnalysisId(): string | null {
  if (typeof window === "undefined" || !window.localStorage) return null;
  return window.localStorage.getItem(SAVED_ANALYSIS_ID_KEY);
}

export function clearSavedAnalysisId(): void {
  if (typeof window !== "undefined" && window.localStorage) {
    window.localStorage.removeItem(SAVED_ANALYSIS_ID_KEY);
  }
}

export function savePracticeAnalysisId(analysisId: string): void {
  if (typeof window !== "undefined" && window.localStorage) {
    window.localStorage.setItem(SAVED_PRACTICE_ANALYSIS_ID_KEY, analysisId);
  }
}

export function getSavedPracticeAnalysisId(): string | null {
  if (typeof window === "undefined" || !window.localStorage) return null;
  return window.localStorage.getItem(SAVED_PRACTICE_ANALYSIS_ID_KEY);
}

export function clearSavedPracticeAnalysisId(): void {
  if (typeof window !== "undefined" && window.localStorage) {
    window.localStorage.removeItem(SAVED_PRACTICE_ANALYSIS_ID_KEY);
  }
}

export async function resumeSavedAnalysisTask(
  options: PollAnalysisTaskOptions = {},
): Promise<AnalysisTaskStatusResponse | null> {
  const analysisId = getSavedAnalysisId();
  if (!analysisId) return null;
  return pollAnalysisTask(analysisId, options);
}
