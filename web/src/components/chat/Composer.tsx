import { Database, Send, Square, X } from "lucide-react";

import { cn } from "../../lib/cn.ts";

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  selectedDatasetId: string | null;
  onClearDataset: () => void;
  maxSteps: number;
  onChangeMaxSteps: (steps: number) => void;
  isRunning: boolean;
  disabled: boolean;
  disabledHint: string | null;
  onSubmit: () => void;
  onStop: () => void;
}

export function Composer({
  value,
  onChange,
  selectedDatasetId,
  onClearDataset,
  maxSteps,
  onChangeMaxSteps,
  isRunning,
  disabled,
  disabledHint,
  onSubmit,
  onStop,
}: ComposerProps) {
  const canSend = !disabled && !isRunning && value.trim().length > 0;

  return (
    <div className="border-t border-[var(--border-default)] bg-[var(--bg-surface)] px-4 py-3">
      <div className="mx-auto max-w-3xl">
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-1.5">
            {selectedDatasetId !== null ? (
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-[var(--chem-soft)] px-2.5 py-0.5 font-mono text-emerald-700 dark:text-emerald-300">
                <Database className="h-3 w-3" />
                <span>已绑定数据集：{selectedDatasetId}</span>
                <button
                  type="button"
                  onClick={onClearDataset}
                  title="解除数据集绑定"
                  className="ml-0.5 rounded-full p-0.5 hover:bg-emerald-500/20"
                >
                  <X className="h-2.5 w-2.5" />
                </button>
              </span>
            ) : (
              <span className="text-[var(--text-muted)]">
                可在左栏「数据集」绑定上传或内置 CSV
              </span>
            )}
          </div>

          <label className="inline-flex items-center gap-1.5 text-[var(--text-muted)]">
            <span>最大步数</span>
            <select
              value={maxSteps}
              onChange={(e) => onChangeMaxSteps(Number(e.target.value))}
              disabled={isRunning}
              className="rounded-md border border-[var(--border-default)] bg-[var(--bg-canvas)] px-1.5 py-0.5 text-[11px] text-[var(--text-primary)] outline-none"
            >
              {[6, 10, 15, 20].map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div
          className={cn(
            "flex items-end gap-2 rounded-2xl border bg-[var(--bg-canvas)] p-2 transition",
            disabled
              ? "border-[var(--border-default)] opacity-70"
              : "border-[var(--border-strong)] focus-within:border-[var(--accent)]",
          )}
        >
          <textarea
            rows={2}
            value={value}
            disabled={disabled || isRunning}
            onChange={(e) => onChange(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && canSend) {
                e.preventDefault();
                onSubmit();
              }
            }}
            placeholder={
              disabledHint ??
              "输入临床安全性核查、候选分子筛选或分子改造问题（Enter 发送，Shift+Enter 换行）..."
            }
            className="max-h-40 min-h-11 flex-1 resize-none bg-transparent px-2 py-1 text-sm text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />

          {isRunning ? (
            <button
              type="button"
              onClick={onStop}
              className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl bg-rose-600 px-3.5 text-xs font-medium text-white shadow-xs transition hover:bg-rose-700"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
              停止
            </button>
          ) : (
            <button
              type="button"
              disabled={!canSend}
              onClick={onSubmit}
              className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-xl bg-[var(--accent)] px-3.5 text-xs font-medium text-white shadow-xs transition hover:bg-[var(--accent-hover)] disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Send className="h-3.5 w-3.5" />
              发送
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
