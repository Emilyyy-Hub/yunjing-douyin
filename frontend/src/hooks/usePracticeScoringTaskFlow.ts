import * as React from "react";
import {
  AnalysisApiError,
  clearSavedPracticeAnalysisId,
  createPracticeScoringTask,
  getAnalysisResult,
  getSavedPracticeAnalysisId,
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

interface PracticeFlowState {
  task: AnalysisTaskStatusResponse | null;
  result: AnalysisResultManifest | null;
  requestError: AnalysisTaskError | null;
  message: string;
  restored: boolean;
  polling: boolean;
}

const INITIAL_STATE: PracticeFlowState = {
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

function errorState(error: unknown) {
  if (error instanceof AnalysisApiError) return { requestError: error.detail, message: error.message };
  return { requestError: null, message: error instanceof Error ? error.message : "练习评分任务请求失败。" };
}

export function usePracticeScoringTaskFlow(referenceAnalysisId: string) {
  const [state, setState] = React.useState<PracticeFlowState>(INITIAL_STATE);
  const controllerRef = React.useRef<AbortController | null>(null);

  const stop = React.useCallback(() => {
    controllerRef.current?.abort();
    controllerRef.current = null;
  }, []);

  const query = React.useCallback(async (analysisId: string, restored: boolean) => {
    stop();
    const controller = new AbortController();
    controllerRef.current = controller;
    setState((current) => ({ ...current, requestError: null, message: "", restored, polling: true }));
    try {
      const task = await pollAnalysisTask(analysisId, {
        signal: controller.signal,
        timeoutMs: 120_000,
        onUpdate: (update) => setState((current) => ({ ...current, task: update, restored, polling: true })),
      });
      if (controller.signal.aborted) return;
      if (task.status === "succeeded" || task.status === "awaiting_input") {
        const result = await getAnalysisResult(analysisId, controller.signal);
        const resultReference = result.outputs.reference_analysis_id;
        if (resultReference !== referenceAnalysisId) {
          clearSavedPracticeAnalysisId();
          setState({ ...INITIAL_STATE, message: "已保存的练习任务不属于当前参考运镜。" });
          return;
        }
        setState({ task, result, requestError: null, message: "", restored, polling: false });
      } else {
        setState({ task, result: null, requestError: task.error, message: task.error?.message ?? "练习评分任务未成功完成。", restored, polling: false });
      }
    } catch (error) {
      if (!isAbort(error)) setState((current) => ({ ...current, ...errorState(error), polling: false }));
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
    }
  }, [referenceAnalysisId, stop]);

  const start = React.useCallback(async (request: CreateAnalysisTaskRequest) => {
    stop();
    const controller = new AbortController();
    controllerRef.current = controller;
    setState({ ...INITIAL_STATE, polling: true });
    try {
      const created = await createPracticeScoringTask(request, controller.signal);
      if (!controller.signal.aborted) await query(created.analysis_id, false);
    } catch (error) {
      if (!isAbort(error)) setState({ ...INITIAL_STATE, ...errorState(error) });
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
    }
  }, [query, stop]);

  const resume = React.useCallback(async () => {
    const analysisId = getSavedPracticeAnalysisId();
    if (!analysisId) return;
    await query(analysisId, true);
  }, [query]);

  const reset = React.useCallback(() => {
    stop();
    clearSavedPracticeAnalysisId();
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
      await query(analysisId, false);
    } catch (error) {
      if (!isAbort(error)) setState((current) => ({ ...current, ...errorState(error), polling: false }));
    } finally {
      if (controllerRef.current === controller) controllerRef.current = null;
    }
  }, [query, stop]);

  React.useEffect(() => () => stop(), [stop]);
  return { ...state, start, resume, submitRoi, retry: () => state.task && query(state.task.analysis_id, state.restored), reset, stop };
}
