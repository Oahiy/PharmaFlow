import {
  QueryClient,
  QueryClientProvider,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";

import { ChatPane } from "./components/chat/ChatPane.tsx";
import { ErrorBoundary } from "./components/layout/ErrorBoundary.tsx";
import { TopBar } from "./components/layout/TopBar.tsx";
import { Sidebar, type SidebarTab } from "./components/sidebar/Sidebar.tsx";
import {
  WorkspacePane,
  type WorkspaceTab,
} from "./components/workspace/WorkspacePane.tsx";
import { useTheme } from "./hooks/useTheme.ts";
import { useWorkbenchStream } from "./hooks/useWorkbenchStream.ts";
import { api } from "./lib/api.ts";
import { extractChemistryWorkspace } from "./lib/molecules.ts";
import { buildSessionMarkdownReport } from "./lib/reportExport.ts";
import type { ApprovalDecision, TemplateUpsertRequest } from "./types/api.ts";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

const USER_STORAGE_KEY = "pharmaflow_user_id";

function readInitialUserId(): string {
  const params = new URLSearchParams(window.location.search);
  const fromQuery = params.get("user_id");
  if (fromQuery) {
    return fromQuery;
  }
  return window.localStorage.getItem(USER_STORAGE_KEY) || "default";
}

function readInitialThreadId(): string | null {
  return new URLSearchParams(window.location.search).get("thread_id");
}

function syncUrlParams(userId: string, threadId: string | null) {
  const url = new URL(window.location.href);
  url.searchParams.set("user_id", userId);
  if (threadId !== null) {
    url.searchParams.set("thread_id", threadId);
  } else {
    url.searchParams.delete("thread_id");
  }
  window.history.replaceState(null, "", url.toString());
}

function WorkbenchShell() {
  const client = useQueryClient();
  const { theme, toggleTheme } = useTheme();

  const [userId, setUserId] = useState<string>(readInitialUserId);
  const [activeThreadId, setActiveThreadId] = useState<string | null>(
    readInitialThreadId,
  );
  const [sidebarTab, setSidebarTab] = useState<SidebarTab>("threads");
  const [workspaceTab, setWorkspaceTab] = useState<WorkspaceTab>("evidence");
  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);

  const [draftsByThread, setDraftsByThread] = useState<Record<string, string>>(
    {},
  );
  const [datasetsByThread, setDatasetsByThread] = useState<
    Record<string, string | null>
  >({});
  const [previewDatasetId, setPreviewDatasetId] = useState<string | null>(
    "candidates",
  );
  const [selectedCitation, setSelectedCitation] = useState<string | null>(null);
  const [maxSteps, setMaxSteps] = useState(10);
  const activeThreadIdRef = useRef<string | null>(activeThreadId);

  useEffect(() => {
    activeThreadIdRef.current = activeThreadId;
  }, [activeThreadId]);

  useEffect(() => {
    window.localStorage.setItem(USER_STORAGE_KEY, userId);
    syncUrlParams(userId, activeThreadId);
  }, [activeThreadId, userId]);

  const handleOpenApproval = useCallback(() => {
    setRightOpen(true);
    setWorkspaceTab("approval");
  }, []);

  const handleStreamInterrupt = useCallback((threadId: string) => {
    if (activeThreadIdRef.current === threadId) {
      setRightOpen(true);
      setWorkspaceTab("approval");
    }
  }, []);

  const handleEvidenceReady = useCallback((threadId: string) => {
    if (activeThreadIdRef.current === threadId) {
      setRightOpen(true);
      setWorkspaceTab("evidence");
    }
  }, []);

  const {
    runsByThread,
    startRun,
    resumeRun,
    stopRun,
    clearThreadRun,
    clearAllRuns,
  } = useWorkbenchStream({
    userId,
    onInterrupt: handleStreamInterrupt,
    onEvidenceReady: handleEvidenceReady,
  });

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: () => api.health(),
    refetchInterval: 30_000,
    retry: false,
  });

  const threadsQuery = useQuery({
    queryKey: ["threads", userId],
    queryFn: () => api.listThreads(userId),
  });

  const datasetsQuery = useQuery({
    queryKey: ["datasets"],
    queryFn: () => api.listDatasets(),
  });

  const templatesQuery = useQuery({
    queryKey: ["templates", userId],
    queryFn: () => api.listTemplates(userId),
  });

  const activeThreadQuery = useQuery({
    queryKey: ["thread", activeThreadId],
    queryFn: () => api.getThread(activeThreadId as string),
    enabled: activeThreadId !== null,
  });

  const createThreadMutation = useMutation({
    mutationFn: () => api.createThread({ user_id: userId }),
    onSuccess: async (created) => {
      setActiveThreadId(created.thread_id);
      setSelectedCitation(null);
      await client.invalidateQueries({ queryKey: ["threads", userId] });
    },
  });

  useEffect(() => {
    const handleGlobalKeyDown = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey) {
        return;
      }
      const key = e.key.toLowerCase();
      if (!e.shiftKey && key === "b") {
        e.preventDefault();
        setLeftOpen((v) => !v);
      } else if (!e.shiftKey && key === "i") {
        e.preventDefault();
        setRightOpen((v) => !v);
      } else if (e.shiftKey && key === "o") {
        e.preventDefault();
        if (!createThreadMutation.isPending) {
          createThreadMutation.mutate();
        }
      }
    };
    window.addEventListener("keydown", handleGlobalKeyDown);
    return () => window.removeEventListener("keydown", handleGlobalKeyDown);
  }, [createThreadMutation]);

  const renameThreadMutation = useMutation({
    mutationFn: ({ threadId, title }: { threadId: string; title: string }) =>
      api.renameThread(threadId, { user_id: userId, title }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["threads", userId] });
    },
  });

  const draft =
    activeThreadId !== null ? draftsByThread[activeThreadId] ?? "" : "";
  const selectedDatasetId =
    activeThreadId !== null ? datasetsByThread[activeThreadId] ?? null : null;

  const setDraftForActive = useCallback((value: string) => {
    const threadId = activeThreadIdRef.current;
    if (threadId === null) {
      return;
    }
    setDraftsByThread((prev) => ({ ...prev, [threadId]: value }));
  }, []);

  const setDatasetForActive = useCallback((datasetId: string | null) => {
    const threadId = activeThreadIdRef.current;
    if (threadId === null) {
      return;
    }
    setDatasetsByThread((prev) => ({ ...prev, [threadId]: datasetId }));
  }, []);

  const clearThreadInputs = useCallback((threadId: string) => {
    setDraftsByThread((prev) => {
      if (!(threadId in prev)) {
        return prev;
      }
      const next = { ...prev };
      delete next[threadId];
      return next;
    });
    setDatasetsByThread((prev) => {
      if (!(threadId in prev)) {
        return prev;
      }
      const next = { ...prev };
      delete next[threadId];
      return next;
    });
  }, []);

  const deleteThreadMutation = useMutation({
    mutationFn: (threadId: string) => api.deleteThread(threadId, userId),
    onSuccess: async (_, deletedId) => {
      clearThreadRun(deletedId);
      clearThreadInputs(deletedId);
      if (activeThreadId === deletedId) {
        setActiveThreadId(null);
      }
      await client.invalidateQueries({ queryKey: ["threads", userId] });
    },
  });

  const uploadDatasetMutation = useMutation({
    mutationFn: (file: File) => api.uploadDataset(file),
    onSuccess: async (uploaded) => {
      setDatasetForActive(uploaded.dataset_id);
      setPreviewDatasetId(uploaded.dataset_id);
      setRightOpen(true);
      setWorkspaceTab("dataset");
      await client.invalidateQueries({ queryKey: ["datasets"] });
    },
  });

  const saveTemplateMutation = useMutation({
    mutationFn: ({
      target,
      body,
    }: {
      target: string;
      body: TemplateUpsertRequest;
    }) => api.upsertTemplate(userId, target, body),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["templates", userId] });
    },
  });

  const deleteTemplateMutation = useMutation({
    mutationFn: (target: string) => api.deleteTemplate(userId, target),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["templates", userId] });
    },
  });

  const rawThreads = threadsQuery.data?.threads ?? [];
  const threads = useMemo(
    () =>
      rawThreads.map((item) => {
        const live = runsByThread[item.thread_id];
        if (!live) {
          return item;
        }
        if (live.phase === "running") {
          return { ...item, status: "running" as const };
        }
        if (live.phase === "awaiting_approval") {
          return { ...item, status: "awaiting_approval" as const };
        }
        if (live.phase === "error") {
          return { ...item, status: "error" as const };
        }
        return item;
      }),
    [rawThreads, runsByThread],
  );
  const datasets = datasetsQuery.data?.datasets ?? [];
  const templates = templatesQuery.data?.templates ?? [];

  const liveRun =
    activeThreadId !== null ? runsByThread[activeThreadId] ?? null : null;
  const isRunning = liveRun?.phase === "running";

  // Select the most recent thread when landing without a thread_id, or create one.
  useEffect(() => {
    if (activeThreadId !== null || !threadsQuery.isSuccess) {
      return;
    }
    if (threads.length > 0) {
      setActiveThreadId(threads[0].thread_id);
      return;
    }
    if (!createThreadMutation.isPending && !createThreadMutation.isError) {
      createThreadMutation.mutate();
    }
  }, [
    activeThreadId,
    createThreadMutation,
    threads,
    threadsQuery.isSuccess,
  ]);

  const activeThreadMeta = useMemo(
    () => threads.find((item) => item.thread_id === activeThreadId) ?? null,
    [activeThreadId, threads],
  );

  const effectiveApproval =
    liveRun?.pendingApproval ?? activeThreadQuery.data?.pending_approval ?? null;
  const effectiveAeComparison =
    liveRun?.aeComparison ?? activeThreadQuery.data?.ae_comparison ?? null;
  const effectiveStatus = isRunning
    ? "running"
    : effectiveApproval !== null
      ? "awaiting_approval"
      : (activeThreadMeta?.status ?? null);

  const handleSelectThread = (threadId: string) => {
    if (threadId === activeThreadId) {
      return;
    }
    setSelectedCitation(null);
    setActiveThreadId(threadId);
  };

  const handleChangeUser = (nextUserId: string) => {
    if (nextUserId === userId) {
      return;
    }
    clearAllRuns();
    setDraftsByThread({});
    setDatasetsByThread({});
    setUserId(nextUserId);
    setActiveThreadId(null);
    setSelectedCitation(null);
  };

  const handleSend = async () => {
    const message = draft.trim();
    if (!message || isRunning) {
      return;
    }
    let threadId = activeThreadId;
    if (threadId === null) {
      const created = await createThreadMutation.mutateAsync();
      threadId = created.thread_id;
    }
    const datasetId = selectedDatasetId;
    setDraftsByThread((prev) => ({ ...prev, [threadId]: "" }));
    await startRun(threadId, {
      message,
      dataset_id: datasetId,
      max_steps: maxSteps,
      user_id: userId,
    });
  };

  const handleSubmitApproval = async (decision: ApprovalDecision) => {
    if (activeThreadId === null || isRunning) {
      return;
    }
    await resumeRun(activeThreadId, {
      user_id: userId,
      decision,
    });
  };

  const handleExportReport = () => {
    if (activeThreadId === null || !activeThreadQuery.data) {
      return;
    }
    const messages = activeThreadQuery.data.messages;
    const analogComparisons = activeThreadQuery.data.analog_comparisons ?? [];
    const markdown = buildSessionMarkdownReport({
      title: activeThreadMeta?.title ?? "PharmaFlow 分析报告",
      threadId: activeThreadId,
      userId,
      messages,
      aeComparison: effectiveAeComparison,
      analogComparisons,
      chemistry: extractChemistryWorkspace(messages, analogComparisons, liveRun),
    });
    const blob = new Blob([markdown], { type: "text/markdown;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `pharmaflow-report-${activeThreadId.slice(0, 8)}.md`;
    link.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      <TopBar
        threadTitle={activeThreadMeta?.title ?? (activeThreadId ? "新会话" : null)}
        threadStatus={effectiveStatus}
        canRename={activeThreadMeta !== null}
        onRename={async (title) => {
          if (activeThreadId !== null) {
            await renameThreadMutation.mutateAsync({
              threadId: activeThreadId,
              title,
            });
          }
        }}
        userId={userId}
        onChangeUserId={handleChangeUser}
        apiHealthy={
          healthQuery.isLoading ? null : healthQuery.isSuccess
        }
        theme={theme}
        onToggleTheme={toggleTheme}
        leftOpen={leftOpen}
        onToggleLeft={() => setLeftOpen((v) => !v)}
        rightOpen={rightOpen}
        onToggleRight={() => setRightOpen((v) => !v)}
        canExport={
          activeThreadId !== null &&
          (activeThreadQuery.data?.messages.length ?? 0) > 0
        }
        onExportReport={handleExportReport}
        pendingApprovalCount={effectiveApproval === null ? 0 : 1}
      />

      <div className="min-h-0 flex-1">
        <PanelGroup
          direction="horizontal"
          autoSaveId="pharmaflow-workbench-panels"
        >
          {leftOpen && (
            <>
              <Panel
                id="sidebar"
                defaultSize={22}
                minSize={16}
                maxSize={34}
                order={1}
              >
                <Sidebar
                  activeTab={sidebarTab}
                  onTabChange={setSidebarTab}
                  threads={threads}
                  activeThreadId={activeThreadId}
                  threadsLoading={threadsQuery.isLoading}
                  threadsError={
                    threadsQuery.error instanceof Error
                      ? threadsQuery.error.message
                      : null
                  }
                  creatingThread={createThreadMutation.isPending}
                  onCreateThread={async () => {
                    await createThreadMutation.mutateAsync();
                  }}
                  onSelectThread={handleSelectThread}
                  onRenameThread={async (threadId, title) => {
                    await renameThreadMutation.mutateAsync({ threadId, title });
                  }}
                  onDeleteThread={async (threadId) => {
                    await deleteThreadMutation.mutateAsync(threadId);
                  }}
                  datasets={datasets}
                  selectedDatasetId={selectedDatasetId}
                  previewDatasetId={previewDatasetId}
                  uploadingDataset={uploadDatasetMutation.isPending}
                  uploadError={
                    uploadDatasetMutation.error instanceof Error
                      ? uploadDatasetMutation.error.message
                      : null
                  }
                  onUploadFile={async (file) => {
                    await uploadDatasetMutation.mutateAsync(file);
                  }}
                  onSelectDatasetForChat={setDatasetForActive}
                  onPreviewDataset={(datasetId) => {
                    setPreviewDatasetId(datasetId);
                    setRightOpen(true);
                    setWorkspaceTab("dataset");
                  }}
                  templates={templates}
                  templatesLoading={templatesQuery.isLoading}
                  templatesError={
                    templatesQuery.error instanceof Error
                      ? templatesQuery.error.message
                      : null
                  }
                  savingTemplate={saveTemplateMutation.isPending}
                  saveTemplateError={
                    saveTemplateMutation.error instanceof Error
                      ? saveTemplateMutation.error.message
                      : null
                  }
                  onSaveTemplate={async (target, body) => {
                    await saveTemplateMutation.mutateAsync({ target, body });
                  }}
                  onDeleteTemplate={async (target) => {
                    await deleteTemplateMutation.mutateAsync(target);
                  }}
                />
              </Panel>
              <PanelResizeHandle className="group relative flex w-1.5 items-center justify-center bg-transparent outline-none">
                <div className="h-full w-px bg-[var(--border-default)] transition-colors group-hover:bg-[var(--accent)]/50 group-data-[resize-handle-active]:bg-[var(--accent)]" />
              </PanelResizeHandle>
            </>
          )}

          <Panel
            id="chat"
            defaultSize={rightOpen ? 46 : 78}
            minSize={30}
            order={2}
          >
            <ChatPane
              threadId={activeThreadId}
              threadState={activeThreadQuery.data}
              threadLoading={activeThreadQuery.isLoading}
              threadError={
                activeThreadQuery.error instanceof Error
                  ? activeThreadQuery.error.message
                  : null
              }
              liveRun={liveRun}
              isRunning={isRunning}
              draft={draft}
              onDraftChange={setDraftForActive}
              selectedDatasetId={selectedDatasetId}
              onSelectDataset={setDatasetForActive}
              maxSteps={maxSteps}
              onChangeMaxSteps={setMaxSteps}
              onSend={() => void handleSend()}
              onStop={() => {
                if (activeThreadId !== null) {
                  stopRun(activeThreadId);
                }
              }}
              onSelectCitation={(citationId) => {
                setSelectedCitation(citationId);
                setRightOpen(true);
                setWorkspaceTab("evidence");
              }}
              onOpenApproval={handleOpenApproval}
            />
          </Panel>

          {rightOpen && (
            <>
              <PanelResizeHandle className="group relative flex w-1.5 items-center justify-center bg-transparent outline-none">
                <div className="h-full w-px bg-[var(--border-default)] transition-colors group-hover:bg-[var(--accent)]/50 group-data-[resize-handle-active]:bg-[var(--accent)]" />
              </PanelResizeHandle>
              <Panel
                id="workspace"
                defaultSize={32}
                minSize={22}
                maxSize={48}
                order={3}
              >
                <WorkspacePane
                  threadId={activeThreadId}
                  activeTab={workspaceTab}
                  onTabChange={setWorkspaceTab}
                  messages={activeThreadQuery.data?.messages ?? []}
                  liveRun={liveRun}
                  aeComparison={effectiveAeComparison}
                  selectedCitation={selectedCitation}
                  onClearCitation={() => setSelectedCitation(null)}
                  analogComparisons={
                    activeThreadQuery.data?.analog_comparisons ?? []
                  }
                  pendingApproval={effectiveApproval}
                  submittingApproval={isRunning}
                  approvalError={
                    liveRun?.phase === "error" ? liveRun.errorDetail : null
                  }
                  onSubmitApproval={handleSubmitApproval}
                  previewDatasetId={previewDatasetId}
                  selectedDatasetId={selectedDatasetId}
                  onSelectDatasetForChat={setDatasetForActive}
                  onPreviewDataset={(datasetId) => {
                    setPreviewDatasetId(datasetId);
                    setWorkspaceTab("dataset");
                  }}
                />
              </Panel>
            </>
          )}
        </PanelGroup>
      </div>
    </div>
  );
}

export function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <WorkbenchShell />
      </QueryClientProvider>
    </ErrorBoundary>
  );
}

export default App;
