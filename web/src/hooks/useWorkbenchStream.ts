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
  onInterrupt?: (threadId: string) => void;
  onEvidenceReady?: (threadId: string) => void;
}

export function useWorkbenchStream({
  userId,
  onInterrupt,
  onEvidenceReady,
}: UseWorkbenchStreamOptions) {
  const queryClient = useQueryClient();
  const [runsByThread, setRunsByThread] = useState<
    Record<string, LiveRunState>
  >({});
  const controllersRef = useRef<Map<string, AbortController>>(new Map());
  const callbacksRef = useRef({ onInterrupt, onEvidenceReady });

  useEffect(() => {
    callbacksRef.current = { onInterrupt, onEvidenceReady };
  }, [onEvidenceReady, onInterrupt]);

  const invalidateWorkbench = useCallback(
    async (threadId: string, runUserId: string) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["thread", threadId] }),
        queryClient.invalidateQueries({ queryKey: ["threads", runUserId] }),
        queryClient.invalidateQueries({ queryKey: ["datasets"] }),
        queryClient.invalidateQueries({ queryKey: ["templates", runUserId] }),
      ]);
    },
    [queryClient],
  );

  const stopRun = useCallback((threadId: string) => {
    const controller = controllersRef.current.get(threadId);
    if (controller !== undefined) {
      controller.abort();
      controllersRef.current.delete(threadId);
    }
  }, []);

  const clearThreadRun = useCallback(
    (threadId: string) => {
      stopRun(threadId);
      setRunsByThread((prev) => {
        if (!(threadId in prev)) {
          return prev;
        }
        const next = { ...prev };
        delete next[threadId];
        return next;
      });
    },
    [stopRun],
  );

  const clearAllRuns = useCallback(() => {
    for (const controller of controllersRef.current.values()) {
      controller.abort();
    }
    controllersRef.current.clear();
    setRunsByThread({});
  }, []);

  useEffect(() => {
    const controllers = controllersRef.current;
    return () => {
      for (const controller of controllers.values()) {
        controller.abort();
      }
      controllers.clear();
    };
  }, []);

  const executeStream = useCallback(
    async (
      threadId: string,
      action: "runs" | "resume",
      payload: RunRequest | ResumeRequest,
      initial: LiveRunState,
    ) => {
      // Only abort an existing stream on this exact thread; never disrupt sibling threads.
      stopRun(threadId);
      const controller = new AbortController();
      controllersRef.current.set(threadId, controller);

      setRunsByThread((prev) => ({ ...prev, [threadId]: initial }));

      try {
        const terminal = await streamPostSSE(
          `/api/threads/${encodeURIComponent(threadId)}/${action}`,
          payload,
          (event) => {
            setRunsByThread((prev) => {
              const current = prev[threadId];
              if (current === undefined) {
                return prev;
              }
              return { ...prev, [threadId]: reduceLiveRun(current, event) };
            });
            if (
              event.event === "critic" &&
              event.data.ae_comparison !== null
            ) {
              callbacksRef.current.onEvidenceReady?.(threadId);
            }
          },
          controller.signal,
        );

        await invalidateWorkbench(threadId, payload.user_id || userId);
        if (terminal === "interrupt") {
          callbacksRef.current.onInterrupt?.(threadId);
        }
        const threadQueryState = queryClient.getQueryState(["thread", threadId]);
        if (
          terminal === "done" &&
          controllersRef.current.get(threadId) === controller &&
          threadQueryState?.status !== "error"
        ) {
          setRunsByThread((prev) => {
            if (!(threadId in prev)) {
              return prev;
            }
            const next = { ...prev };
            delete next[threadId];
            return next;
          });
        }
      } catch (err) {
        if (controller.signal.aborted) {
          setRunsByThread((prev) => {
            const current = prev[threadId];
            if (current === undefined) {
              return prev;
            }
            return {
              ...prev,
              [threadId]: {
                ...current,
                phase: "cancelled",
                activeNode: null,
              },
            };
          });
          await invalidateWorkbench(threadId, payload.user_id || userId);
          return;
        }
        const detail =
          err instanceof ApiError
            ? err.message
            : err instanceof Error
              ? err.message
              : "流式请求发生未知错误。";
        setRunsByThread((prev) => {
          const current = prev[threadId];
          if (current === undefined) {
            return prev;
          }
          return {
            ...prev,
            [threadId]: {
              ...current,
              phase: "error",
              activeNode: null,
              errorDetail: detail,
            },
          };
        });
        await invalidateWorkbench(threadId, payload.user_id || userId);
      } finally {
        if (controllersRef.current.get(threadId) === controller) {
          controllersRef.current.delete(threadId);
        }
      }
    },
    [invalidateWorkbench, stopRun, userId],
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
    runsByThread,
    startRun,
    resumeRun,
    stopRun,
    clearThreadRun,
    clearAllRuns,
  };
}
