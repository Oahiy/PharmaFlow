import { X } from "lucide-react";
import { useState, type FormEvent } from "react";

import type { TemplateRecord, TemplateUpsertRequest } from "../../types/api.ts";

interface TemplateModalProps {
  initial: TemplateRecord | null;
  saving: boolean;
  error: string | null;
  onClose: () => void;
  onSave: (target: string, body: TemplateUpsertRequest) => Promise<void>;
}

export function TemplateModal({
  initial,
  saving,
  error,
  onClose,
  onSave,
}: TemplateModalProps) {
  const [target, setTarget] = useState(initial?.target ?? "KRAS G12C");
  const [maxMw, setMaxMw] = useState(String(initial?.thresholds.max_mw ?? 620));
  const [maxLogp, setMaxLogp] = useState(
    String(initial?.thresholds.max_logp ?? 5),
  );
  const [maxHbd, setMaxHbd] = useState(
    String(initial?.thresholds.max_hbd ?? 5),
  );
  const [maxHba, setMaxHba] = useState(
    String(initial?.thresholds.max_hba ?? 10),
  );
  const [maxViolations, setMaxViolations] = useState(
    String(initial?.thresholds.max_violations ?? 1),
  );
  const [termsText, setTermsText] = useState(
    initial?.search_terms.join("\n") ?? "KRAS G12C\nNSCLC",
  );
  const [localError, setLocalError] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    const cleanedTarget = target.trim();
    if (!cleanedTarget) {
      setLocalError("请输入靶点名称。");
      return;
    }
    const mw = Number(maxMw);
    const logp = Number(maxLogp);
    const hbd = Number(maxHbd);
    const hba = Number(maxHba);
    const violations = Number(maxViolations);

    if (!Number.isFinite(mw) || mw <= 0) {
      setLocalError("MW 上限必须为大于 0 的数字。");
      return;
    }
    if (!Number.isFinite(logp)) {
      setLocalError("LogP 上限必须为合法数字。");
      return;
    }
    if (
      !Number.isInteger(hbd) ||
      hbd < 0 ||
      !Number.isInteger(hba) ||
      hba < 0
    ) {
      setLocalError("HBD 与 HBA 上限必须为非负整数。");
      return;
    }
    if (!Number.isInteger(violations) || violations < 0 || violations > 4) {
      setLocalError("允许违规项数必须在 0 到 4 之间。");
      return;
    }

    setLocalError(null);
    const searchTerms = termsText
      .split(/\r?\n/)
      .map((line) => line.trim())
      .filter(Boolean);

    await onSave(cleanedTarget, {
      thresholds: {
        max_mw: mw,
        max_logp: logp,
        max_hbd: hbd,
        max_hba: hba,
        max_violations: violations,
      },
      search_terms: searchTerms,
    });
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/45 p-4 backdrop-blur-[1px]">
      <div className="w-full max-w-md rounded-2xl border border-[var(--border-default)] bg-[var(--bg-surface)] shadow-xl">
        <div className="flex items-center justify-between border-b border-[var(--border-default)] px-4 py-3">
          <h3 className="text-sm font-semibold text-[var(--text-primary)]">
            {initial === null ? "新建靶点筛选模板" : `编辑模板 · ${initial.target}`}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3 p-4">
          <div>
            <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
              靶点名称（将自动规范化为大写空格形式）
            </label>
            <input
              type="text"
              value={target}
              disabled={initial !== null}
              onChange={(e) => setTarget(e.target.value)}
              placeholder="例如 KRAS G12C"
              className="h-9 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)] disabled:opacity-65"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5">
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                MW 上限 (Da)
              </label>
              <input
                type="number"
                step="any"
                value={maxMw}
                onChange={(e) => setMaxMw(e.target.value)}
                className="h-8.5 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                LogP 上限
              </label>
              <input
                type="number"
                step="any"
                value={maxLogp}
                onChange={(e) => setMaxLogp(e.target.value)}
                className="h-8.5 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
              />
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2.5">
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                HBD 上限
              </label>
              <input
                type="number"
                min={0}
                value={maxHbd}
                onChange={(e) => setMaxHbd(e.target.value)}
                className="h-8.5 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                HBA 上限
              </label>
              <input
                type="number"
                min={0}
                value={maxHba}
                onChange={(e) => setMaxHba(e.target.value)}
                className="h-8.5 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
                允许违规数
              </label>
              <input
                type="number"
                min={0}
                max={4}
                value={maxViolations}
                onChange={(e) => setMaxViolations(e.target.value)}
                className="h-8.5 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
              />
            </div>
          </div>

          <div>
            <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
              默认检索词（每行一项，供 Planner 与 LitResearcher 召回）
            </label>
            <textarea
              rows={3}
              value={termsText}
              onChange={(e) => setTermsText(e.target.value)}
              className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
            />
          </div>

          {(localError !== null || error !== null) && (
            <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-700 dark:text-rose-300">
              {localError ?? error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              className="h-8.5 rounded-lg border border-[var(--border-default)] px-3.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={saving}
              className="h-8.5 rounded-lg bg-[var(--accent)] px-4 text-xs font-medium text-white hover:bg-[var(--accent-hover)] disabled:opacity-60"
            >
              {saving ? "保存中..." : "保存至长期记忆"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
