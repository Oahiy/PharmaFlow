import { X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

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
  const [target, setTarget] = useState(initial?.target ?? "");
  const [maxMw, setMaxMw] = useState(String(initial?.thresholds.max_mw ?? 500));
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
    String(initial?.thresholds.max_violations ?? 0),
  );
  const [termsText, setTermsText] = useState(
    initial?.search_terms.join("\n") ?? "",
  );
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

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

  const inputClass =
    "h-9 w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-3 text-xs text-[var(--text-primary)] outline-none transition focus:border-[var(--accent)] focus:bg-[var(--bg-surface)] focus:ring-3 focus:ring-[var(--accent)]/15";

  return (
    <div
      onClick={onClose}
      className="apple-backdrop-animate fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4 backdrop-blur-sm"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="apple-sheet-animate w-full max-w-md overflow-hidden rounded-3xl border border-[var(--border-strong)] bg-[var(--bg-surface)] shadow-[var(--shadow-floating)]"
      >
        <div className="apple-glass flex items-center justify-between border-b border-[var(--border-default)] px-5 py-3.5">
          <h3 className="text-sm font-semibold tracking-tight text-[var(--text-primary)]">
            {initial === null ? "新建靶点筛选模板" : `编辑模板 · ${initial.target}`}
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-[var(--bg-subtle)] text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] active:scale-95"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3.5 p-5">
          <div>
            <label className="mb-1 block text-xs font-medium text-[var(--text-secondary)]">
              靶点名称（自动规范化为大写空格格式）
            </label>
            <input
              type="text"
              value={target}
              disabled={initial !== null}
              onChange={(e) => setTarget(e.target.value)}
              placeholder="例如 EGFR / KRAS G12C"
              className={`${inputClass} font-mono disabled:opacity-65`}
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
                className={`${inputClass} tabular-nums`}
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
                className={`${inputClass} tabular-nums`}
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
                className={`${inputClass} tabular-nums`}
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
                className={`${inputClass} tabular-nums`}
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
                className={`${inputClass} tabular-nums`}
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
              placeholder={"每行一个检索关键词，例如：\nEGFR\nFLAURA\nNSCLC"}
              className="w-full rounded-xl border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-3 text-xs text-[var(--text-primary)] outline-none transition focus:border-[var(--accent)] focus:bg-[var(--bg-surface)] focus:ring-3 focus:ring-[var(--accent)]/15"
            />
          </div>

          {(localError !== null || error !== null) && (
            <div className="rounded-xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-3 py-2 text-xs text-[var(--danger)]">
              {localError ?? error}
            </div>
          )}

          <div className="flex justify-end gap-2 pt-1.5">
            <button
              type="button"
              onClick={onClose}
              className="h-9 rounded-xl bg-[var(--bg-subtle)] px-4 text-xs font-medium text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] active:scale-95"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={saving}
              className="h-9 rounded-xl bg-[var(--accent)] px-4.5 text-xs font-medium text-white shadow-xs transition hover:bg-[var(--accent-hover)] active:scale-95 disabled:opacity-60"
            >
              {saving ? "保存中..." : "保存至长期记忆"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
