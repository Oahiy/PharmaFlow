import {
  AlertTriangle,
  BookOpen,
  FileSearch,
  FileSpreadsheet,
  FlaskConical,
  Image as ImageIcon,
  ShieldCheck,
} from "lucide-react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";
import type {
  AEComparisonPayload,
  AnalogComparison,
  ArtifactReference,
  PendingApproval,
} from "../../types/api.ts";
import { DatasetPreviewTab } from "./DatasetPreviewTab.tsx";

export type WorkspaceTab = "evidence" | "molecules" | "approval" | "dataset";

interface WorkspacePaneProps {
  threadId: string | null;
  activeTab: WorkspaceTab;
  onTabChange: (tab: WorkspaceTab) => void;
  aeComparison: AEComparisonPayload | null;
  selectedCitation: string | null;
  onClearCitation: () => void;
  analogComparisons: AnalogComparison[];
  artifacts: ArtifactReference[];
  pendingApproval: PendingApproval | null;
  previewDatasetId: string | null;
  selectedDatasetId: string | null;
  onSelectDatasetForChat: (datasetId: string) => void;
}

export function WorkspacePane({
  threadId,
  activeTab,
  onTabChange,
  aeComparison,
  selectedCitation,
  onClearCitation,
  analogComparisons,
  artifacts,
  pendingApproval,
  previewDatasetId,
  selectedDatasetId,
  onSelectDatasetForChat,
}: WorkspacePaneProps) {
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
      label: "分子图表",
      icon: FlaskConical,
      badge: artifacts.length + analogComparisons.length || undefined,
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

  const matchedEvidence =
    selectedCitation && aeComparison
      ? aeComparison.records.filter(
          (record) =>
            record.source_id.toLowerCase() === selectedCitation.toLowerCase() ||
            record.trial_id?.toLowerCase() === selectedCitation.toLowerCase() ||
            selectedCitation
              .toLowerCase()
              .includes(record.source_id.replace(/^PMID:/i, "").toLowerCase()),
        )
      : [];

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
          <div className="space-y-3 p-3.5">
            {selectedCitation !== null && (
              <div className="rounded-xl border border-indigo-500/35 bg-[var(--accent-soft)] p-3 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 font-mono font-semibold text-[var(--accent)]">
                    <FileSearch className="h-3.5 w-3.5" />
                    <span>已定位出处：{selectedCitation}</span>
                  </div>
                  <button
                    type="button"
                    onClick={onClearCitation}
                    className="text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    清除
                  </button>
                </div>
                {matchedEvidence.length > 0 ? (
                  <div className="mt-2 space-y-2">
                    {matchedEvidence.map((rec) => (
                      <div
                        key={rec.evidence_id}
                        className="rounded-lg bg-[var(--bg-surface)] p-2.5 text-[11px] text-[var(--text-primary)]"
                      >
                        <div className="mb-1 font-medium">
                          {rec.drug} · {rec.arm} ·{" "}
                          {rec.affected !== null && rec.sample_size !== null
                            ? `${rec.affected}/${rec.sample_size} (${(rec.rate * 100).toFixed(1)}%)`
                            : `${(rec.rate * 100).toFixed(1)}%`}
                        </div>
                        <blockquote className="border-l-2 border-indigo-500 pl-2 italic text-[var(--text-secondary)]">
                          “{rec.quote}”
                        </blockquote>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="mt-1.5 text-[11px] text-[var(--text-secondary)]">
                    当前会话的 structured AEComparison 中暂无该编号的逐字摘录（可能为非 AE 结构化检索引用）。
                  </p>
                )}
              </div>
            )}

            {aeComparison === null ? (
              <div className="py-12 text-center">
                <BookOpen className="mx-auto mb-2.5 h-8 w-8 text-[var(--text-muted)]" />
                <p className="text-xs font-medium text-[var(--text-primary)]">
                  临床安全性证据工作台
                </p>
                <p className="mt-1 text-[11px] text-[var(--text-muted)]">
                  发起临床不良事件核查后，这里将实时展示结构化口径对比、Wilson 95% 置信区间与原文逐字引句溯源。
                </p>
              </div>
            ) : (
              <div className="space-y-2.5">
                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] p-2.5">
                    <div className="text-base font-semibold text-[var(--text-primary)]">
                      {aeComparison.records.length}
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)]">
                      已核实记录
                    </div>
                  </div>
                  <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] p-2.5">
                    <div className="text-base font-semibold text-rose-600 dark:text-rose-400">
                      {
                        aeComparison.pairs.filter(
                          (pair) => pair.verdict === "conflict",
                        ).length
                      }
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)]">
                      区间冲突对
                    </div>
                  </div>
                  <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] p-2.5">
                    <div className="text-base font-semibold text-amber-600 dark:text-amber-400">
                      {aeComparison.gaps.length}
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)]">
                      证据缺口
                    </div>
                  </div>
                </div>

                {aeComparison.records.map((rec) => (
                  <div
                    key={rec.evidence_id}
                    className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)]/60 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-[var(--text-primary)]">
                        {rec.drug} · {rec.term ?? "汇总事件"}
                      </span>
                      <span className="font-mono text-[11px] text-[var(--accent)]">
                        {rec.source_id}
                      </span>
                    </div>
                    <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-[var(--text-secondary)]">
                      <span>{rec.arm}</span>
                      <span>·</span>
                      <span>{rec.severity}</span>
                      {rec.attribution && (
                        <>
                          <span>·</span>
                          <span>{rec.attribution}</span>
                        </>
                      )}
                      <span>·</span>
                      <strong className="text-[var(--text-primary)]">
                        {(rec.rate * 100).toFixed(1)}%
                      </strong>
                      {rec.interval_95 && (
                        <span className="text-[var(--text-muted)]">
                          (95% CI {(rec.interval_95[0] * 100).toFixed(1)}%–
                          {(rec.interval_95[1] * 100).toFixed(1)}%)
                        </span>
                      )}
                    </div>
                    <p className="mt-2 border-l-2 border-[var(--border-strong)] pl-2 text-[11px] italic text-[var(--text-muted)]">
                      “{rec.quote}”
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {activeTab === "molecules" && (
          <div className="space-y-3 p-3.5">
            {artifacts.length === 0 && analogComparisons.length === 0 ? (
              <div className="py-12 text-center">
                <ImageIcon className="mx-auto mb-2.5 h-8 w-8 text-[var(--text-muted)]" />
                <p className="text-xs font-medium text-[var(--text-primary)]">
                  分子结构与沙盒图表画廊
                </p>
                <p className="mt-1 text-[11px] text-[var(--text-muted)]">
                  运行分子筛选、沙盒绘图或完成改造审批后，生成的图表与分子对比卡片会集中呈现于此。
                </p>
              </div>
            ) : (
              <>
                {threadId !== null && artifacts.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-xs font-semibold text-[var(--text-primary)]">
                      沙盒产出图表 ({artifacts.length})
                    </div>
                    {artifacts.map((file) => (
                      <figure
                        key={file.artifact_id}
                        className="overflow-hidden rounded-xl border border-[var(--border-default)] bg-white p-2"
                      >
                        <img
                          src={api.artifactUrl(threadId, file.artifact_id)}
                          alt={file.filename}
                          className="w-full object-contain"
                        />
                        <figcaption className="mt-1.5 flex items-center justify-between px-1 text-[11px] text-slate-600">
                          <span className="truncate font-mono">
                            {file.filename}
                          </span>
                          <a
                            href={api.artifactUrl(threadId, file.artifact_id)}
                            download={file.filename}
                            className="text-indigo-600 hover:underline"
                          >
                            下载 PNG
                          </a>
                        </figcaption>
                      </figure>
                    ))}
                  </div>
                )}

                {analogComparisons.length > 0 && (
                  <div className="space-y-2">
                    <div className="text-xs font-semibold text-[var(--text-primary)]">
                      已批准改造性质对比 ({analogComparisons.length})
                    </div>
                    {analogComparisons.map((comp, idx) => (
                      <div
                        key={`${comp.parent.smiles}-${idx}`}
                        className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)]/70 p-3 text-xs"
                      >
                        <div className="font-mono text-[11px] text-[var(--text-muted)]">
                          母核：{comp.parent.smiles}（LogP{" "}
                          {comp.parent.logp.toFixed(2)}）
                        </div>
                        <div className="mt-2 space-y-1.5">
                          {comp.approved.map((row) => (
                            <div
                              key={row.smiles}
                              className="rounded-lg bg-[var(--bg-surface)] p-2 font-mono text-[11px]"
                            >
                              <div className="truncate font-semibold text-[var(--text-primary)]">
                                {row.smiles}
                              </div>
                              <div className="mt-1 text-[var(--text-secondary)]">
                                MW {row.mw.toFixed(1)} · LogP{" "}
                                {row.logp.toFixed(2)} ({row.delta_logp >= 0 ? "+" : ""}
                                {row.delta_logp.toFixed(2)}) · QED{" "}
                                {row.qed.toFixed(3)}
                              </div>
                            </div>
                          ))}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        )}

        {activeTab === "approval" && (
          <div className="p-3.5">
            {pendingApproval === null ? (
              <div className="py-12 text-center">
                <ShieldCheck className="mx-auto mb-2.5 h-8 w-8 text-[var(--text-muted)]" />
                <p className="text-xs font-medium text-[var(--text-primary)]">
                  当前无待审批的分子改造方案
                </p>
                <p className="mt-1 text-[11px] text-[var(--text-muted)]">
                  当 MolAnalyst 枚举降 LogP 类似物并触发 interrupt 暂停时，审批工作台将自动弹出。
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                <div className="rounded-xl border border-amber-500/35 bg-[var(--warn-soft)] p-3 text-xs text-amber-900 dark:text-amber-200">
                  <div className="flex items-center gap-1.5 font-semibold">
                    <AlertTriangle className="h-4 w-4 shrink-0" />
                    <span>检测到挂起的分子改造审批（{pendingApproval.proposal.analogs.length} 个候选）</span>
                  </div>
                  <p className="mt-1 text-[11px]">
                    母核：<code className="font-mono">{pendingApproval.proposal.parent.smiles}</code>（LogP{" "}
                    {pendingApproval.proposal.parent.logp.toFixed(3)}）。完整 2D 结构高亮对比与 OpenChemLib 画板审批将在 Web-Task 4 接入。
                  </p>
                </div>

                <div className="space-y-2">
                  {pendingApproval.proposal.analogs.map((analog, idx) => (
                    <div
                      key={analog.smiles}
                      className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)]/70 p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-medium text-[var(--text-primary)]">
                          #{idx + 1} · {analog.rule_description}
                        </span>
                        {analog.recommended && (
                          <span className="rounded-full bg-emerald-500/15 px-2 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
                            模型推荐
                          </span>
                        )}
                      </div>
                      <div className="mt-1 truncate font-mono text-[11px] text-[var(--accent)]">
                        {analog.smiles}
                      </div>
                      <div className="mt-1 text-[11px] text-[var(--text-secondary)]">
                        MW {analog.mw.toFixed(1)} · LogP {analog.logp.toFixed(2)} (
                        {analog.delta_logp >= 0 ? "+" : ""}
                        {analog.delta_logp.toFixed(2)}) · QED {analog.qed.toFixed(3)}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </aside>
  );
}
