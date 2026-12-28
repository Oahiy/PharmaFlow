import { BookmarkCheck, Database, MessageSquare, Plus } from "lucide-react";

import { cn } from "../../lib/cn.ts";
import type {
  DatasetSummary,
  TemplateRecord,
  TemplateUpsertRequest,
  ThreadSummary,
} from "../../types/api.ts";
import { DatasetPanel } from "./DatasetPanel.tsx";
import { TemplatePanel } from "./TemplatePanel.tsx";
import { ThreadList } from "./ThreadList.tsx";

export type SidebarTab = "threads" | "datasets" | "templates";

interface SidebarProps {
  activeTab: SidebarTab;
  onTabChange: (tab: SidebarTab) => void;
  threads: ThreadSummary[];
  activeThreadId: string | null;
  threadsLoading: boolean;
  threadsError: string | null;
  creatingThread: boolean;
  onCreateThread: () => Promise<void>;
  onSelectThread: (threadId: string) => void;
  onRenameThread: (threadId: string, title: string) => Promise<void>;
  onDeleteThread: (threadId: string) => Promise<void>;
  datasets: DatasetSummary[];
  selectedDatasetId: string | null;
  previewDatasetId: string | null;
  uploadingDataset: boolean;
  uploadError: string | null;
  onUploadFile: (file: File) => Promise<void>;
  onSelectDatasetForChat: (datasetId: string | null) => void;
  onPreviewDataset: (datasetId: string) => void;
  templates: TemplateRecord[];
  templatesLoading: boolean;
  templatesError: string | null;
  savingTemplate: boolean;
  saveTemplateError: string | null;
  onSaveTemplate: (target: string, body: TemplateUpsertRequest) => Promise<void>;
  onDeleteTemplate: (target: string) => Promise<void>;
}

export function Sidebar({
  activeTab,
  onTabChange,
  threads,
  activeThreadId,
  threadsLoading,
  threadsError,
  creatingThread,
  onCreateThread,
  onSelectThread,
  onRenameThread,
  onDeleteThread,
  datasets,
  selectedDatasetId,
  previewDatasetId,
  uploadingDataset,
  uploadError,
  onUploadFile,
  onSelectDatasetForChat,
  onPreviewDataset,
  templates,
  templatesLoading,
  templatesError,
  savingTemplate,
  saveTemplateError,
  onSaveTemplate,
  onDeleteTemplate,
}: SidebarProps) {
  const tabs: Array<{
    id: SidebarTab;
    label: string;
    count: number;
    icon: typeof MessageSquare;
  }> = [
    { id: "threads", label: "会话", count: threads.length, icon: MessageSquare },
    { id: "datasets", label: "数据集", count: datasets.length, icon: Database },
    {
      id: "templates",
      label: "记忆",
      count: templates.length,
      icon: BookmarkCheck,
    },
  ];

  return (
    <aside className="apple-sidebar flex h-full flex-col">
      <div className="px-3 pb-2 pt-3">
        <button
          type="button"
          disabled={creatingThread}
          onClick={() => void onCreateThread()}
          title="新建分析会话 (⌘/Ctrl+Shift+O)"
          className="inline-flex h-9 w-full items-center justify-between rounded-xl bg-[var(--accent)] px-3 text-xs font-medium text-white shadow-[0_1px_2px_rgba(0,113,227,0.28)] transition hover:bg-[var(--accent-hover)] active:scale-[0.985] disabled:opacity-60"
        >
          <span className="inline-flex items-center gap-1.5">
            <Plus className="h-4 w-4 stroke-[2.2]" />
            <span>{creatingThread ? "正在创建..." : "新建分析会话"}</span>
          </span>
          <kbd className="rounded-md bg-white/18 px-1.5 py-0.5 font-sans text-[10px] font-medium tracking-wide text-white/90">
            ⌘⇧O
          </kbd>
        </button>
      </div>

      {/* macOS / iOS Segmented Control */}
      <div className="px-3 pb-2">
        <div className="apple-segmented grid grid-cols-3 gap-0.5">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => onTabChange(tab.id)}
                className={cn(
                  "flex items-center justify-center gap-1 rounded-[8px] py-1.5 text-[11.5px] font-medium transition-all",
                  active
                    ? "apple-segmented-active"
                    : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
                )}
              >
                <Icon
                  className={cn(
                    "h-3.5 w-3.5 shrink-0",
                    active && "text-[var(--accent)]",
                  )}
                />
                <span>{tab.label}</span>
                {tab.count > 0 && (
                  <span
                    className={cn(
                      "tabular-nums text-[10px]",
                      active
                        ? "text-[var(--text-muted)]"
                        : "text-[var(--text-muted)]/85",
                    )}
                  >
                    {tab.count}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-hidden">
        {activeTab === "threads" && (
          <ThreadList
            threads={threads}
            activeThreadId={activeThreadId}
            loading={threadsLoading}
            error={threadsError}
            onSelect={onSelectThread}
            onRename={onRenameThread}
            onDelete={onDeleteThread}
          />
        )}
        {activeTab === "datasets" && (
          <DatasetPanel
            datasets={datasets}
            selectedDatasetId={selectedDatasetId}
            previewDatasetId={previewDatasetId}
            uploading={uploadingDataset}
            uploadError={uploadError}
            onUploadFile={onUploadFile}
            onSelectForChat={onSelectDatasetForChat}
            onPreviewDataset={onPreviewDataset}
          />
        )}
        {activeTab === "templates" && (
          <TemplatePanel
            templates={templates}
            loading={templatesLoading}
            error={templatesError}
            saving={savingTemplate}
            saveError={saveTemplateError}
            onSaveTemplate={onSaveTemplate}
            onDeleteTemplate={onDeleteTemplate}
          />
        )}
      </div>
    </aside>
  );
}
