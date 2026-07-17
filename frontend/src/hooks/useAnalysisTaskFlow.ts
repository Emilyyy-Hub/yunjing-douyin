import * as React from "react";
import {
  AnalysisApiError,
  clearSavedAnalysisId,
  createAnalysisTask,
  getAnalysisResult,
  getSavedAnalysisId,
  pollAnalysisTask,
  submitSubjectRoi,
} from "../api/client";
import type {
  AnalysisResultManifest,
  AnalysisTaskError,
  AnalysisTaskStatusResponse,
  CreateAnalysisTaskRequest,
  SubmitSubjectRoiRequest,
} from "../types/analysis";

interface FlowState {
  task: AnalysisTaskStatusResponse | null;
  result: AnalysisResultManifest | null;
  requestError: AnalysisTaskError | null;
  message: string;
  restored: boolean;
  polling: boolean;
}

const INITIAL_STATE: FlowState = {
  task: null,
  result: null,
  requestError: null,
  message: "",
  restored: false,
  polling: false,
};

function isAbort(error: unknown) {
  return error instanceof DOMException && error.name === "AbortError";
}

function apiError(error: unknown): Pick<FlowState, "requestError" | "message"> {
  if (error instanceof AnalysisApiError) return { requestError: error.detail, message: error.message };
  return { requestError: null, message: error instanceof Error ? error.message : "任务请求失败。" };
}

export function useAnalysisTaskFlow() {
  const [state, setState] = React.useState<FlowState>(INITIAL_STATE);
  const controllerRef = React.useRef<AbortController | null>(null);

  const stop = React.useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
  }, []);

  const queryUntilTerminal = React.useCallback(async (analysisId: string, restored: boolean) => {
    stop();
    const controller = new AbortController();
    controllerRef.current = controller;
    setState((current) => ({ ...current, result: null, requestError: null, message: "", restored, polling: true }));
    try {
      const task = await pollAnalysisTask(analysisId, {
        signal: controller.signal,
        timeoutMs: 120_000,
        onUpdate: (update) => setState((current) => ({ ...current, task: update, restored, polling: true })),
      });
      if (controller.signal.aborted) return;
      if (task.status === "succeeded" || task.status === "awaiting_input") {
        try {
          const result = await getAnalysisResult(analysisId, controller.signal);
          if (!controller.signal.aborted) {
            setState({ task, result, requestError: null, message: "", restored, polling: false });
          }
        } catch (error) {
          if (!isAbort(error)) setState((current) => ({ ...current, task, result: null, ...apiError(error), polling: false }));
        }
      } else {
        setState((current) => ({
          ...current,
          task,
          result: null,
          requestError: task.error,
          message: task.error?.message ?? (task.status === "cancelled" ? "任务已取消。" : "任务未成功完成。"),
          polling: false,
        }));
      }
    } catch (error) {
      if (!isAbort(error)) setState((current) => ({ ...current, ...apiError(error), polling: false }));
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
    }
  }, [stop]);

  const start = React.useCallback(async (request: CreateAnalysisTaskRequest) => {
    stop();
    const controller = new AbortController();
    controllerRef.current = controller;
    setState({ ...INITIAL_STATE, polling: true });
    try {
      const created = await createAnalysisTask(request, controller.signal);
      if (controller.signal.aborted) return;
      await queryUntilTerminal(created.analysis_id, false);
    } catch (error) {
      if (!isAbort(error)) setState({ ...INITIAL_STATE, ...apiError(error), polling: false });
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
    }
  }, [queryUntilTerminal, stop]);

  const resume = React.useCallback(async () => {
    const analysisId = getSavedAnalysisId();
    if (!analysisId) return false;
    await queryUntilTerminal(analysisId, true);
    return true;
  }, [queryUntilTerminal]);

  const reset = React.useCallback(() => {
    stop();
    clearSavedAnalysisId();
    setState(INITIAL_STATE);
  }, [stop]);

  const submitRoi = React.useCallback(async (analysisId: string, request: SubmitSubjectRoiRequest) => {
    stop();
    const controller = new AbortController();
    controllerRef.current = controller;
    setState((current) => ({ ...current, requestError: null, message: "", polling: true }));
    try {
      const task = await submitSubjectRoi(analysisId, request, controller.signal);
      if (controller.signal.aborted) return;
      setState((current) => ({ ...current, task, result: null, polling: true }));
      await queryUntilTerminal(analysisId, false);
    } catch (error) {
      if (!isAbort(error)) setState((current) => ({ ...current, ...apiError(error), polling: false }));
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
    }
  }, [queryUntilTerminal, stop]);

  React.useEffect(() => () => stop(), [stop]);

  return { ...state, start, resume, submitRoi, retryQuery: () => state.task && queryUntilTerminal(state.task.analysis_id, state.restored), reset, stop };
}
