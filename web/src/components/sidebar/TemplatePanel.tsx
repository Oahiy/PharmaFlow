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
      <div className="flex items-center justify-between px-3 pb-2 pt-3">
        <div className="text-[11px] text-[var(--text-muted)]">
          新会话提及靶点时由 Planner 自动召回
        </div>
        <button
          type="button"
          onClick={openCreate}
          className="inline-flex h-7 items-center gap-1 rounded-md bg-[var(--accent)] px-2.5 text-[11px] font-medium text-white transition hover:bg-[var(--accent-hover)]"
        >
          <Plus className="h-3.5 w-3.5" />
          新建
        </button>
      </div>

      {error !== null && (
        <div className="mx-3 mb-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-2 text-xs text-rose-700 dark:text-rose-300">
          {error}
        </div>
      )}

      <div className="flex-1 space-y-2 overflow-y-auto px-3 pb-3">
        {loading && templates.length === 0 ? (
          <div className="py-8 text-center text-xs text-[var(--text-muted)]">
            加载长期记忆模板...
          </div>
        ) : templates.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 py-6 text-center">
            <BookmarkCheck className="mx-auto mb-2 h-5 w-5 text-[var(--text-muted)]" />
            <p className="text-xs font-medium text-[var(--text-primary)]">
              尚未保存靶点筛选模板
            </p>
            <p className="mt-1 text-[11px] text-[var(--text-muted)]">
              可在分子改造审批时保存，或点击右上角手动配置（例如将 KRAS G12C 的 MW 上限放宽至 620 Da）。
            </p>
          </div>
        ) : (
          templates.map((tpl) => {
            const isDeleting = confirmDelete === tpl.target;
            return (
              <div
                key={tpl.target}
                className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-3"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="flex items-center gap-1.5">
                      <BookmarkCheck className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                      <span className="font-mono text-xs font-semibold text-[var(--text-primary)]">
                        {tpl.target}
                      </span>
                    </div>
                    <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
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
                          className="rounded bg-rose-600 px-1.5 py-0.5 text-[10px] font-medium text-white"
                        >
                          确认删除
                        </button>
                        <button
                          type="button"
                          onClick={() => setConfirmDelete(null)}
                          className="rounded px-1.5 py-0.5 text-[10px] text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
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
                          className="inline-flex h-6 w-6 items-center justify-center rounded text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                        >
                          <Pencil className="h-3 w-3" />
                        </button>
                        <button
                          type="button"
                          title="删除模板"
                          onClick={() => setConfirmDelete(tpl.target)}
                          className="inline-flex h-6 w-6 items-center justify-center rounded text-[var(--text-muted)] hover:bg-rose-500/15 hover:text-rose-600"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </>
                    )}
                  </div>
                </div>

                <div className="mt-2.5 grid grid-cols-2 gap-1.5 text-[11px]">
                  <div className="rounded-md bg-[var(--bg-subtle)] px-2 py-1 text-[var(--text-secondary)]">
                    MW ≤ <strong className="text-[var(--text-primary)]">{tpl.thresholds.max_mw}</strong> Da
                  </div>
                  <div className="rounded-md bg-[var(--bg-subtle)] px-2 py-1 text-[var(--text-secondary)]">
                    LogP ≤ <strong className="text-[var(--text-primary)]">{tpl.thresholds.max_logp}</strong>
                  </div>
                  <div className="rounded-md bg-[var(--bg-subtle)] px-2 py-1 text-[var(--text-secondary)]">
                    HBD ≤ <strong className="text-[var(--text-primary)]">{tpl.thresholds.max_hbd}</strong> · HBA ≤ <strong className="text-[var(--text-primary)]">{tpl.thresholds.max_hba}</strong>
                  </div>
                  <div className="rounded-md bg-[var(--bg-subtle)] px-2 py-1 text-[var(--text-secondary)]">
                    违规 ≤ <strong className="text-[var(--text-primary)]">{tpl.thresholds.max_violations}</strong>
                  </div>
                </div>

                {tpl.search_terms.length > 0 && (
                  <div className="mt-2 flex flex-wrap gap-1">
                    {tpl.search_terms.map((term) => (
                      <span
                        key={term}
                        className="rounded-full border border-indigo-500/20 bg-indigo-500/8 px-2 py-0.5 text-[10px] text-indigo-700 dark:text-indigo-300"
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
