import {
  BookOpen,
  FileSpreadsheet,
  FlaskConical,
  ShieldCheck,
} from "lucide-react";
import { useMemo } from "react";

import { cn } from "../../lib/cn.ts";
import { extractChemistryWorkspace } from "../../lib/molecules.ts";
import type { LiveRunState } from "../../lib/streamReducer.ts";
import type {
  AEComparisonPayload,
  AnalogComparison,
  ApprovalDecision,
  HistoryMessage,
  PendingApproval,
} from "../../types/api.ts";
import { ApprovalTab } from "./ApprovalTab.tsx";
import { DatasetPreviewTab } from "./DatasetPreviewTab.tsx";
import { EvidenceTab } from "./EvidenceTab.tsx";
import { MoleculesAndSandboxTab } from "./MoleculesAndSandboxTab.tsx";

export type WorkspaceTab = "evidence" | "molecules" | "approval" | "dataset";

interface WorkspacePaneProps {
  threadId: string | null;
  activeTab: WorkspaceTab;
  onTabChange: (tab: WorkspaceTab) => void;
  messages: HistoryMessage[];
  liveRun: LiveRunState | null;
  aeComparison: AEComparisonPayload | null;
  selectedCitation: string | null;
  onClearCitation: () => void;
  analogComparisons: AnalogComparison[];
  pendingApproval: PendingApproval | null;
  submittingApproval: boolean;
  approvalError: string | null;
  onSubmitApproval: (decision: ApprovalDecision) => Promise<void>;
  previewDatasetId: string | null;
  selectedDatasetId: string | null;
  onSelectDatasetForChat: (datasetId: string) => void;
  onPreviewDataset: (datasetId: string) => void;
}

export function WorkspacePane({
  threadId,
  activeTab,
  onTabChange,
  messages,
  liveRun,
  aeComparison,
  selectedCitation,
  onClearCitation,
  analogComparisons,
  pendingApproval,
  submittingApproval,
  approvalError,
  onSubmitApproval,
  previewDatasetId,
  selectedDatasetId,
  onSelectDatasetForChat,
  onPreviewDataset,
}: WorkspacePaneProps) {
  const chemistryData = useMemo(
    () => extractChemistryWorkspace(messages, analogComparisons, liveRun),
    [analogComparisons, liveRun, messages],
  );

  const moleculeBadge =
    chemistryData.molecules.length > 0
      ? chemistryData.molecules.length
      : chemistryData.allArtifacts.length + chemistryData.sandboxRuns.length ||
        undefined;

  const tabs: Array<{
    id: WorkspaceTab;
    label: string;
    icon: typeof BookOpen;
    badge?: number;
    alert?: boolean;
  }> = [
    {
      id: "evidence",
      label: "证据溯源",
      icon: BookOpen,
      badge: aeComparison?.records.length,
    },
    {
      id: "molecules",
      label: "分子沙盒",
      icon: FlaskConical,
      badge: moleculeBadge,
    },
    {
      id: "approval",
      label: "改造审批",
      icon: ShieldCheck,
      alert: pendingApproval !== null,
    },
    {
      id: "dataset",
      label: "数据预览",
      icon: FileSpreadsheet,
    },
  ];

  return (
    <aside className="flex h-full flex-col border-l border-[var(--border-default)] bg-[var(--bg-surface)]">
      <div className="flex items-center gap-1 border-b border-[var(--border-default)] px-2.5 py-2">
        {tabs.map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onTabChange(tab.id)}
              className={cn(
                "relative inline-flex flex-1 items-center justify-center gap-1 rounded-lg px-2 py-1.5 text-xs font-medium transition",
                active
                  ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
              )}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">{tab.label}</span>
              {tab.badge !== undefined && tab.badge > 0 && (
                <span className="rounded-full bg-[var(--bg-surface)] px-1.5 text-[10px] text-[var(--text-muted)]">
                  {tab.badge}
                </span>
              )}
              {tab.alert && (
                <span className="h-2 w-2 rounded-full bg-amber-500 animate-pulse" />
              )}
            </button>
          );
        })}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {activeTab === "dataset" && (
          <DatasetPreviewTab
            datasetId={previewDatasetId}
            selectedDatasetId={selectedDatasetId}
            onSelectForChat={onSelectDatasetForChat}
          />
        )}

        {activeTab === "evidence" && (
          <EvidenceTab
            aeComparison={aeComparison}
            messages={messages}
            selectedCitation={selectedCitation}
            onClearCitation={onClearCitation}
          />
        )}

        {activeTab === "molecules" && (
          <MoleculesAndSandboxTab
            threadId={threadId}
            data={chemistryData}
            onPreviewDataset={onPreviewDataset}
          />
        )}

        {activeTab === "approval" && (
          <ApprovalTab
            pendingApproval={pendingApproval}
            submitting={submittingApproval}
            submitError={approvalError}
            onSubmitDecision={onSubmitApproval}
          />
        )}
      </div>
    </aside>
  );
}
