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
    <aside className="flex h-full flex-col border-r border-[var(--border-default)] bg-[var(--bg-surface)]">
      <div className="p-3 pb-2">
        <button
          type="button"
          disabled={creatingThread}
          onClick={() => void onCreateThread()}
          className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-xl bg-[var(--accent)] px-3 text-xs font-medium text-white shadow-xs transition hover:bg-[var(--accent-hover)] disabled:opacity-60"
        >
          <Plus className="h-4 w-4" />
          {creatingThread ? "正在创建..." : "新建分析会话"}
        </button>
      </div>

      <div className="grid grid-cols-3 gap-1 border-b border-[var(--border-default)] px-3 pb-2">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onTabChange(tab.id)}
              className={cn(
                "flex items-center justify-center gap-1 rounded-lg py-1.5 text-xs font-medium transition",
                active
                  ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
              )}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{tab.label}</span>
              <span className="rounded-full bg-[var(--bg-surface)]/80 px-1.5 text-[10px] text-[var(--text-muted)]">
                {tab.count}
              </span>
            </button>
          );
        })}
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
