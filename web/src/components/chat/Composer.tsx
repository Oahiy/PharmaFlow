import { ArrowUp, Database, Square, X } from "lucide-react";
import { useEffect, useRef } from "react";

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
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const canSend = !disabled && !isRunning && value.trim().length > 0;

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) {
      return;
    }
    el.style.height = "auto";
    el.style.height = `${Math.min(Math.max(el.scrollHeight, 44), 168)}px`;
  }, [value]);

  return (
    <div className="shrink-0 bg-gradient-to-t from-[var(--bg-grouped)] via-[var(--bg-grouped)] to-transparent px-4 pb-3.5 pt-1.5">
      <div className="mx-auto max-w-3xl">
        <div
          className={cn(
            "rounded-[22px] border bg-[var(--bg-surface)] px-3.5 pb-2.5 pt-2.5 shadow-[var(--shadow-floating)] transition-all",
            disabled
              ? "border-[var(--border-default)] opacity-75"
              : "border-[var(--border-strong)] focus-within:border-[var(--accent)] focus-within:ring-4 focus-within:ring-[var(--accent)]/12",
          )}
        >
          <textarea
            ref={textareaRef}
            rows={1}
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
              "询问临床安全性证据、候选分子类药性筛选或分子改造方案..."
            }
            className="max-h-42 min-h-11 w-full resize-none bg-transparent px-1 py-1 text-[14px] leading-relaxed text-[var(--text-primary)] outline-none placeholder:text-[var(--text-muted)]"
          />

          <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 pt-1">
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              {selectedDatasetId !== null ? (
                <span className="inline-flex items-center gap-1 rounded-full bg-[var(--chem-soft)] px-2.5 py-0.5 font-mono font-medium text-[var(--chem)]">
                  <Database className="h-3 w-3" />
                  <span>{selectedDatasetId}</span>
                  <button
                    type="button"
                    onClick={onClearDataset}
                    title="解除数据集绑定"
                    className="ml-0.5 rounded-full p-0.5 transition hover:bg-black/10 dark:hover:bg-white/15"
                  >
                    <X className="h-2.5 w-2.5" />
                  </button>
                </span>
              ) : (
                <span className="px-1 text-[var(--text-muted)]">
                  可在左栏「数据集」挂载 CSV 分子库
                </span>
              )}

              <label className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-subtle)] px-2.5 py-0.5 text-[var(--text-secondary)]">
                <span>步数上限</span>
                <select
                  value={maxSteps}
                  onChange={(e) => onChangeMaxSteps(Number(e.target.value))}
                  disabled={isRunning}
                  className="tabular-nums cursor-pointer bg-transparent font-medium text-[var(--text-primary)] outline-none"
                >
                  {[6, 10, 15, 20].map((n) => (
                    <option key={n} value={n}>
                      {n}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            <div className="flex items-center gap-2.5">
              <span className="hidden text-[11px] text-[var(--text-muted)] sm:inline">
                Enter 发送 · Shift+Enter 换行
              </span>

              {isRunning ? (
                <button
                  type="button"
                  onClick={onStop}
                  title="中止当前运行"
                  className="inline-flex h-8 items-center gap-1.5 rounded-full bg-[var(--danger-vivid)] px-3.5 text-xs font-medium text-white shadow-xs transition hover:opacity-90 active:scale-95"
                >
                  <Square className="h-3 w-3 fill-current" />
                  <span>停止</span>
                </button>
              ) : (
                <button
                  type="button"
                  disabled={!canSend}
                  onClick={onSubmit}
                  title="发送 (Enter)"
                  className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-[var(--accent)] text-white shadow-xs transition hover:bg-[var(--accent-hover)] active:scale-92 disabled:cursor-not-allowed disabled:bg-[var(--bg-segmented)] disabled:text-[var(--text-muted)] disabled:shadow-none"
                >
                  <ArrowUp className="h-4 w-4 stroke-[2.4]" />
                </button>
              )}
            </div>
          </div>
        </div>
        <p className="mt-2 text-center text-[10.5px] text-[var(--text-muted)]">
          仅供早期药物研发与科研文献辅助参考（Research Use Only），不构成临床诊疗或监管申报依据。
        </p>
      </div>
    </div>
  );
}
