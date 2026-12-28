import { BookmarkCheck, Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";

import { formatRelativeTime } from "../../lib/time.ts";
import type { TemplateRecord, TemplateUpsertRequest } from "../../types/api.ts";
import { TemplateModal } from "./TemplateModal.tsx";

interface TemplatePanelProps {
  templates: TemplateRecord[];
  loading: boolean;
  error: string | null;
  saving: boolean;
  saveError: string | null;
  onSaveTemplate: (target: string, body: TemplateUpsertRequest) => Promise<void>;
  onDeleteTemplate: (target: string) => Promise<void>;
}

export function TemplatePanel({
  templates,
  loading,
  error,
  saving,
  saveError,
  onSaveTemplate,
  onDeleteTemplate,
}: TemplatePanelProps) {
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<TemplateRecord | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<string | null>(null);

  const openCreate = () => {
    setEditing(null);
    setModalOpen(true);
  };

  const openEdit = (record: TemplateRecord) => {
    setEditing(record);
    setModalOpen(true);
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between px-3 pb-2.5 pt-1.5">
        <div className="text-[11px] text-[var(--text-muted)]">
          提及靶点时由 Planner 自动召回
        </div>
        <button
          type="button"
          onClick={openCreate}
          className="inline-flex h-7 items-center gap-1 rounded-full bg-[var(--accent-soft)] px-2.5 text-[11px] font-medium text-[var(--accent)] transition hover:bg-[var(--accent)] hover:text-white active:scale-95"
        >
          <Plus className="h-3.5 w-3.5" />
          新建
        </button>
      </div>

      {error !== null && (
        <div className="mx-3 mb-2 rounded-xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-2.5 py-2 text-xs text-[var(--danger)]">
          {error}
        </div>
      )}

      <div className="flex-1 space-y-2 overflow-y-auto px-3 pb-3">
        {loading && templates.length === 0 ? (
          <div className="py-10 text-center text-xs text-[var(--text-muted)]">
            正在加载长期记忆模板...
          </div>
        ) : templates.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-surface)]/65 px-3.5 py-7 text-center">
            <div className="mx-auto mb-2 flex h-8 w-8 items-center justify-center rounded-full bg-[var(--bg-subtle)] text-[var(--text-muted)]">
              <BookmarkCheck className="h-4 w-4" />
            </div>
            <p className="text-xs font-medium text-[var(--text-primary)]">
              尚未保存靶点筛选模板
            </p>
            <p className="mt-1 text-[11px] leading-relaxed text-[var(--text-muted)]">
              可在分子改造审批时一键沉淀，或点击右上角手动配置（如将 KRAS G12C 的 MW 上限放宽至 620 Da）。
            </p>
          </div>
        ) : (
          templates.map((tpl) => {
            const isDeleting = confirmDelete === tpl.target;
            return (
              <div key={tpl.target} className="apple-card rounded-2xl p-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5">
                      <BookmarkCheck className="h-3.5 w-3.5 text-[var(--chem)]" />
                      <span className="font-mono text-xs font-semibold text-[var(--text-primary)]">
                        {tpl.target}
                      </span>
                    </div>
                    <div className="tabular-nums mt-0.5 text-[10.5px] text-[var(--text-muted)]">
                      更新于 {formatRelativeTime(tpl.updated_at)}
                    </div>
                  </div>

                  <div className="flex items-center gap-1">
                    {isDeleting ? (
                      <>
                        <button
                          type="button"
                          onClick={() => {
                            setConfirmDelete(null);
                            void onDeleteTemplate(tpl.target);
                          }}
                          className="rounded-md bg-[var(--danger-vivid)] px-1.5 py-0.5 text-[10px] font-medium text-white"
                        >
                          确认删除
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDelete(null)}
                          className="rounded-md px-1.5 py-0.5 text-[10px] text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
                        >
                          取消
                        </button>
                      </>
                    ) : (
                      <>
                        <button
                          type="button"
                          title="编辑模板"
                          onClick={() => openEdit(tpl)}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--text-muted)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          title="删除模板"
                          onClick={() => setConfirmDelete(tpl.target)}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-[var(--text-muted)] transition hover:bg-[var(--danger-soft)] hover:text-[var(--danger)]"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </>
                    )}
                  </div>
                </div>

                <div className="tabular-nums mt-2.5 grid grid-cols-2 gap-1.5 text-[11px]">
                  <div className="rounded-lg bg-[var(--bg-subtle)] px-2 py-1 text-[var(--text-secondary)]">
                    MW ≤{" "}
                    <strong className="text-[var(--text-primary)]">
                      {tpl.thresholds.max_mw}
                    </strong>{" "}
                    Da
                  </div>
                  <div className="rounded-lg bg-[var(--bg-subtle)] px-2 py-1 text-[var(--text-secondary)]">
                    LogP ≤{" "}
                    <strong className="text-[var(--text-primary)]">
                      {tpl.thresholds.max_logp}
                    </strong>
                  </div>
                  <div className="rounded-lg bg-[var(--bg-subtle)] px-2 py-1 text-[var(--text-secondary)]">
                    HBD ≤{" "}
                    <strong className="text-[var(--text-primary)]">
                      {tpl.thresholds.max_hbd}
                    </strong>{" "}
                    · HBA ≤{" "}
                    <strong className="text-[var(--text-primary)]">
                      {tpl.thresholds.max_hba}
                    </strong>
                  </div>
                  <div className="rounded-lg bg-[var(--bg-subtle)] px-2 py-1 text-[var(--text-secondary)]">
                    违规 ≤{" "}
                    <strong className="text-[var(--text-primary)]">
                      {tpl.thresholds.max_violations}
                    </strong>
                  </div>
                </div>

                {tpl.search_terms.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {tpl.search_terms.map((term) => (
                      <span
                        key={term}
                        className="rounded-full bg-[var(--accent-soft)] px-2 py-0.5 text-[10px] font-medium text-[var(--accent)]"
                      >
                        {term}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            );
          })
        )}
      </div>

      {modalOpen && (
        <TemplateModal
          initial={editing}
          saving={saving}
          error={saveError}
          onClose={() => setModalOpen(false)}
          onSave={async (target, body) => {
            await onSaveTemplate(target, body);
            setModalOpen(false);
          }}
        />
      )}
    </div>
  );
}
