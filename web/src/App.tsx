import {
  QueryClient,
  QueryClientProvider,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useState } from "react";
import { Panel, PanelGroup, PanelResizeHandle } from "react-resizable-panels";

import { ChatPane } from "./components/chat/ChatPane.tsx";
import { TopBar } from "./components/layout/TopBar.tsx";
import { Sidebar, type SidebarTab } from "./components/sidebar/Sidebar.tsx";
import {
  WorkspacePane,
  type WorkspaceTab,
} from "./components/workspace/WorkspacePane.tsx";
import { useTheme } from "./hooks/useTheme.ts";
import { useWorkbenchStream } from "./hooks/useWorkbenchStream.ts";
import { api } from "./lib/api.ts";
import type {
  ArtifactReference,
  TemplateUpsertRequest,
  ToolHistoryMessage,
} from "./types/api.ts";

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

  const [draft, setDraft] = useState("");
  const [selectedDatasetId, setSelectedDatasetId] = useState<string | null>(
    null,
  );
  const [previewDatasetId, setPreviewDatasetId] = useState<string | null>(
    "candidates",
  );
  const [selectedCitation, setSelectedCitation] = useState<string | null>(null);
  const [maxSteps, setMaxSteps] = useState(10);

  useEffect(() => {
    window.localStorage.setItem(USER_STORAGE_KEY, userId);
    syncUrlParams(userId, activeThreadId);
  }, [activeThreadId, userId]);

  const handleOpenApproval = useCallback(() => {
    setRightOpen(true);
    setWorkspaceTab("approval");
  }, []);

  const handleEvidenceReady = useCallback(() => {
    setRightOpen(true);
    setWorkspaceTab("evidence");
  }, []);

  const { liveRun, isRunning, startRun, stopRun, clearLiveRun } =
    useWorkbenchStream({
      userId,
      onInterrupt: handleOpenApproval,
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
      clearLiveRun();
      setActiveThreadId(created.thread_id);
      setSelectedCitation(null);
      await client.invalidateQueries({ queryKey: ["threads", userId] });
    },
  });

  const renameThreadMutation = useMutation({
    mutationFn: ({ threadId, title }: { threadId: string; title: string }) =>
      api.renameThread(threadId, { user_id: userId, title }),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["threads", userId] });
    },
  });

  const deleteThreadMutation = useMutation({
    mutationFn: (threadId: string) => api.deleteThread(threadId, userId),
    onSuccess: async (_, deletedId) => {
      if (activeThreadId === deletedId) {
        clearLiveRun();
        setActiveThreadId(null);
      }
      await client.invalidateQueries({ queryKey: ["threads", userId] });
    },
  });

  const uploadDatasetMutation = useMutation({
    mutationFn: (file: File) => api.uploadDataset(file),
    onSuccess: async (uploaded) => {
      setSelectedDatasetId(uploaded.dataset_id);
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

  const threads = threadsQuery.data?.threads ?? [];
  const datasets = datasetsQuery.data?.datasets ?? [];
  const templates = templatesQuery.data?.templates ?? [];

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

  const threadArtifacts = useMemo(() => {
    const found: ArtifactReference[] = [];
    for (const msg of activeThreadQuery.data?.messages ?? []) {
      if (msg.role === "tool") {
        const toolMsg = msg as ToolHistoryMessage;
        if (toolMsg.files) {
          found.push(...toolMsg.files);
        }
      }
    }
    return found;
  }, [activeThreadQuery.data?.messages]);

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
    clearLiveRun();
    setSelectedCitation(null);
    setActiveThreadId(threadId);
  };

  const handleChangeUser = (nextUserId: string) => {
    if (nextUserId === userId) {
      return;
    }
    clearLiveRun();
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
    setDraft("");
    await startRun(threadId, {
      message,
      dataset_id: selectedDatasetId,
      max_steps: maxSteps,
      user_id: userId,
    });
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
                  onSelectDatasetForChat={setSelectedDatasetId}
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
              <PanelResizeHandle className="w-1 bg-transparent transition hover:bg-[var(--accent)]/40 active:bg-[var(--accent)]" />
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
              onDraftChange={setDraft}
              selectedDatasetId={selectedDatasetId}
              onSelectDataset={setSelectedDatasetId}
              maxSteps={maxSteps}
              onChangeMaxSteps={setMaxSteps}
              onSend={() => void handleSend()}
              onStop={stopRun}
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
              <PanelResizeHandle className="w-1 bg-transparent transition hover:bg-[var(--accent)]/40 active:bg-[var(--accent)]" />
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
                  aeComparison={effectiveAeComparison}
                  selectedCitation={selectedCitation}
                  onClearCitation={() => setSelectedCitation(null)}
                  analogComparisons={
                    activeThreadQuery.data?.analog_comparisons ?? []
                  }
                  artifacts={threadArtifacts}
                  pendingApproval={effectiveApproval}
                  previewDatasetId={previewDatasetId}
                  selectedDatasetId={selectedDatasetId}
                  onSelectDatasetForChat={setSelectedDatasetId}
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
    <QueryClientProvider client={queryClient}>
      <WorkbenchShell />
    </QueryClientProvider>
  );
}

export default App;
