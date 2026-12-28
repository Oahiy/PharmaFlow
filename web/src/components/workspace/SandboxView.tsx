import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  Copy,
  Database,
  Download,
  Image as ImageIcon,
  Loader2,
  Maximize2,
  Sparkles,
  Terminal,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";
import type { SandboxRunRecord } from "../../lib/molecules.ts";
import { formatBytes } from "../../lib/time.ts";
import type { ArtifactReference } from "../../types/api.ts";

interface SandboxViewProps {
  threadId: string | null;
  runs: SandboxRunRecord[];
  artifacts: ArtifactReference[];
  onPreviewDataset: (datasetId: string) => void;
}

const ERROR_KIND_LABELS: Record<string, string> = {
  code: "代码异常（可自愈）",
  timeout: "执行超时（15s）",
  oom: "内存超限（512 MiB）",
  output: "输出产物校验失败",
};

function SandboxRunCard({
  run,
  healedFromFailure,
  onPreviewDataset,
}: {
  run: SandboxRunRecord;
  healedFromFailure: boolean;
  onPreviewDataset: (datasetId: string) => void;
}) {
  const [expanded, setExpanded] = useState(
    run.status === "error" || healedFromFailure || run.attempt === 1,
  );
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    if (!run.code) {
      return;
    }
    await navigator.clipboard.writeText(run.code);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div
      className={cn(
        "rounded-xl border bg-[var(--bg-surface)] text-xs",
        run.status === "error"
          ? "border-rose-500/35"
          : healedFromFailure
            ? "border-emerald-500/40"
            : "border-[var(--border-default)]",
      )}
    >
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left hover:bg-[var(--bg-subtle)]/60"
      >
        <div className="flex min-w-0 items-center gap-1.5">
          {run.status === "running" ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[var(--accent)]" />
          ) : run.status === "success" ? (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
          ) : (
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-rose-600" />
          )}
          <span className="font-semibold text-[var(--text-primary)]">
            沙盒执行 #{run.attempt}
          </span>
          {run.errorKind && (
            <span className="rounded-full bg-rose-500/15 px-1.5 py-0.25 text-[10px] font-medium text-rose-700 dark:text-rose-300">
              {ERROR_KIND_LABELS[run.errorKind] ?? run.errorKind}
            </span>
          )}
          {healedFromFailure && run.status === "success" && (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-500/15 px-1.5 py-0.25 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
              <Sparkles className="h-2.5 w-2.5" />
              自动修正成功
            </span>
          )}
          {run.files.length > 0 && (
            <span className="rounded-full bg-indigo-500/12 px-1.5 py-0.25 text-[10px] font-medium text-indigo-700 dark:text-indigo-300">
              {run.files.length} 图表
            </span>
          )}
        </div>
        {expanded ? (
          <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
        )}
      </button>

      {expanded && (
        <div className="space-y-2.5 border-t border-[var(--border-default)] bg-[var(--bg-canvas)]/60 p-3">
          {run.datasetIds.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <span className="text-[var(--text-muted)]">挂载数据：</span>
              {run.datasetIds.map((id) => (
                <button
                  key={id}
                  type="button"
                  onClick={() => onPreviewDataset(id)}
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--border-default)] bg-[var(--bg-surface)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--accent)] hover:border-[var(--accent)]"
                >
                  <Database className="h-2.5 w-2.5" />
                  {id}
                </button>
              ))}
            </div>
          )}

          {run.code !== null && (
            <div className="overflow-hidden rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)]">
              <div className="flex items-center justify-between border-b border-[var(--border-default)] bg-[var(--bg-subtle)] px-2.5 py-1 text-[10px] text-[var(--text-secondary)]">
                <span className="inline-flex items-center gap-1 font-mono font-medium">
                  <Code2 className="h-3 w-3 text-indigo-500" />
                  main.py
                </span>
                <button
                  type="button"
                  onClick={() => void handleCopy()}
                  className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-[var(--bg-surface)]"
                >
                  {copied ? (
                    <>
                      <Check className="h-3 w-3 text-emerald-600" />
                      已复制
                    </>
                  ) : (
                    <>
                      <Copy className="h-3 w-3" />
                      复制代码
                    </>
                  )}
                </button>
              </div>
              <pre className="max-h-56 overflow-auto p-2.5 font-mono text-[11px] leading-relaxed text-[var(--text-primary)]">
                {run.code}
              </pre>
            </div>
          )}

          {run.errorMessage && (
            <div className="rounded-lg border border-rose-500/35 bg-[var(--danger-soft)] px-2.5 py-2 text-[11px] text-rose-800 dark:text-rose-200">
              {run.errorMessage}
            </div>
          )}

          {run.stdout && (
            <div>
              <div className="mb-1 flex items-center gap-1 text-[10px] font-medium text-[var(--text-muted)]">
                <Terminal className="h-3 w-3" />
                stdout
              </div>
              <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] p-2 font-mono text-[11px] text-[var(--text-primary)]">
                {run.stdout}
              </pre>
            </div>
          )}

          {run.stderr && (
            <div>
              <div className="mb-1 flex items-center gap-1 text-[10px] font-medium text-rose-600 dark:text-rose-400">
                <Terminal className="h-3 w-3" />
                stderr / traceback
              </div>
              <pre className="max-h-44 overflow-auto whitespace-pre-wrap rounded-lg border border-rose-500/30 bg-[var(--danger-soft)] p-2 font-mono text-[11px] text-rose-800 dark:text-rose-200">
                {run.stderr}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function SandboxView({
  threadId,
  runs,
  artifacts,
  onPreviewDataset,
}: SandboxViewProps) {
  const [lightbox, setLightbox] = useState<ArtifactReference | null>(null);

  useEffect(() => {
    if (lightbox === null) {
      return;
    }
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setLightbox(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [lightbox]);

  if (runs.length === 0 && artifacts.length === 0) {
    return (
      <div className="py-12 text-center">
        <Code2 className="mx-auto mb-2.5 h-8 w-8 text-[var(--text-muted)]" />
        <p className="text-xs font-medium text-[var(--text-primary)]">
          Docker 隔离沙盒与图表工作台
        </p>
        <p className="mt-1 text-[11px] text-[var(--text-muted)]">
          使用 <code>run_python</code> 执行自定义排序、统计分析或 Matplotlib 绘图后，脚本自愈轨迹与高清图表将显示于此。
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {threadId !== null && artifacts.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
            <ImageIcon className="h-3.5 w-3.5 text-indigo-500" />
            <span>沙盒生成图表 ({artifacts.length})</span>
          </div>
          <div className="grid grid-cols-1 gap-2.5">
            {artifacts.map((file) => (
              <figure
                key={file.artifact_id}
                className="group overflow-hidden rounded-xl border border-[var(--border-default)] bg-white p-2 shadow-2xs"
              >
                <div
                  onClick={() => setLightbox(file)}
                  className="relative cursor-zoom-in overflow-hidden rounded-lg"
                >
                  <img
                    src={api.artifactUrl(threadId, file.artifact_id)}
                    alt={file.filename}
                    className="max-h-64 w-full object-contain"
                  />
                  <span className="absolute right-2 top-2 inline-flex items-center gap-1 rounded-md bg-slate-900/70 px-2 py-1 text-[10px] font-medium text-white opacity-0 transition group-hover:opacity-100">
                    <Maximize2 className="h-3 w-3" />
                    放大查看
                  </span>
                </div>
                <figcaption className="mt-1.5 flex items-center justify-between gap-2 px-1 text-[11px] text-slate-600">
                  <div className="min-w-0 truncate">
                    <span className="font-mono font-medium">
                      {file.filename}
                    </span>
                    <span className="ml-1.5 text-[10px] text-slate-400">
                      {formatBytes(file.size_bytes)}
                    </span>
                  </div>
                  <a
                    href={api.artifactUrl(threadId, file.artifact_id)}
                    download={file.filename}
                    className="inline-flex shrink-0 items-center gap-1 rounded-md border border-slate-200 px-2 py-0.5 text-[11px] font-medium text-indigo-600 hover:bg-indigo-50"
                  >
                    <Download className="h-3 w-3" />
                    PNG
                  </a>
                </figcaption>
              </figure>
            ))}
          </div>
        </div>
      )}

      {runs.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
            <Terminal className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span>脚本执行与自愈记录 ({runs.length} 次)</span>
          </div>
          {runs.map((run, idx) => (
            <SandboxRunCard
              key={`${run.toolCallId}-${idx}`}
              run={run}
              healedFromFailure={idx > 0 && runs[idx - 1].status === "error"}
              onPreviewDataset={onPreviewDataset}
            />
          ))}
        </div>
      )}

      {lightbox !== null && threadId !== null && (
        <div
          onClick={() => setLightbox(null)}
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 p-6 backdrop-blur-xs"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="flex max-h-[90vh] max-w-[90vw] flex-col overflow-hidden rounded-2xl border border-slate-700 bg-white shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5 text-slate-800">
              <span className="font-mono text-xs font-semibold">
                {lightbox.filename}
              </span>
              <div className="flex items-center gap-2">
                <a
                  href={api.artifactUrl(threadId, lightbox.artifact_id)}
                  download={lightbox.filename}
                  className="inline-flex items-center gap-1 rounded-md bg-indigo-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-indigo-700"
                >
                  <Download className="h-3.5 w-3.5" />
                  下载原图
                </a>
                <button
                  type="button"
                  onClick={() => setLightbox(null)}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </div>
            <div className="overflow-auto bg-white p-4">
              <img
                src={api.artifactUrl(threadId, lightbox.artifact_id)}
                alt={lightbox.filename}
                className="max-h-[78vh] max-w-full object-contain"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
