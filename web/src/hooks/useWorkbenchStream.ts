import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError } from "../lib/api.ts";
import { streamPostSSE } from "../lib/sse.ts";
import {
  createInitialLiveRun,
  reduceLiveRun,
  type LiveRunState,
} from "../lib/streamReducer.ts";
import type { ResumeRequest, RunRequest } from "../types/api.ts";

interface UseWorkbenchStreamOptions {
  userId: string;
  onInterrupt?: () => void;
  onEvidenceReady?: () => void;
}

export function useWorkbenchStream({
  userId,
  onInterrupt,
  onEvidenceReady,
}: UseWorkbenchStreamOptions) {
  const queryClient = useQueryClient();
  const [liveRun, setLiveRun] = useState<LiveRunState | null>(null);
  const controllerRef = useRef<AbortController | null>(null);

  const isRunning = liveRun?.phase === "running";

  const invalidateWorkbench = useCallback(
    async (threadId: string) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["thread", threadId] }),
        queryClient.invalidateQueries({ queryKey: ["threads", userId] }),
        queryClient.invalidateQueries({ queryKey: ["datasets"] }),
        queryClient.invalidateQueries({ queryKey: ["templates", userId] }),
      ]);
    },
    [queryClient, userId],
  );

  const stopRun = useCallback(() => {
    if (controllerRef.current !== null) {
      controllerRef.current.abort();
      controllerRef.current = null;
    }
  }, []);

  const clearLiveRun = useCallback(() => {
    stopRun();
    setLiveRun(null);
  }, [stopRun]);

  useEffect(() => {
    return () => {
      controllerRef.current?.abort();
    };
  }, []);

  const executeStream = useCallback(
    async (
      threadId: string,
      action: "runs" | "resume",
      payload: RunRequest | ResumeRequest,
      initial: LiveRunState,
    ) => {
      stopRun();
      const controller = new AbortController();
      controllerRef.current = controller;
      setLiveRun(initial);

      try {
        const terminal = await streamPostSSE(
          `/api/threads/${encodeURIComponent(threadId)}/${action}`,
          payload,
          (event) => {
            setLiveRun((prev) =>
              prev === null ? prev : reduceLiveRun(prev, event),
            );
            if (
              event.event === "critic" &&
              event.data.ae_comparison !== null
            ) {
              onEvidenceReady?.();
            }
          },
          controller.signal,
        );

        await invalidateWorkbench(threadId);
        if (terminal === "interrupt") {
          onInterrupt?.();
        }
        if (terminal === "done") {
          setLiveRun(null);
        }
      } catch (err) {
        if (controller.signal.aborted) {
          setLiveRun((prev) =>
            prev === null
              ? null
              : {
                  ...prev,
                  phase: "cancelled",
                  activeNode: null,
                },
          );
          await invalidateWorkbench(threadId);
          return;
        }
        const detail =
          err instanceof ApiError
            ? err.message
            : err instanceof Error
              ? err.message
              : "流式请求发生未知错误。";
        setLiveRun((prev) =>
          prev === null
            ? null
            : {
                ...prev,
                phase: "error",
                activeNode: null,
                errorDetail: detail,
              },
        );
        await invalidateWorkbench(threadId);
      } finally {
        if (controllerRef.current === controller) {
          controllerRef.current = null;
        }
      }
    },
    [invalidateWorkbench, onEvidenceReady, onInterrupt, stopRun],
  );

  const startRun = useCallback(
    async (threadId: string, request: RunRequest) => {
      const initial = createInitialLiveRun(
        request.message,
        request.dataset_id ?? null,
      );
      await executeStream(threadId, "runs", request, initial);
    },
    [executeStream],
  );

  const resumeRun = useCallback(
    async (threadId: string, request: ResumeRequest) => {
      const initial: LiveRunState = {
        ...createInitialLiveRun(null, null),
        phase: "running",
        activeNode: "提交审批并重算性质",
      };
      await executeStream(threadId, "resume", request, initial);
    },
    [executeStream],
  );

  return {
    liveRun,
    isRunning,
    startRun,
    resumeRun,
    stopRun,
    clearLiveRun,
  };
}
