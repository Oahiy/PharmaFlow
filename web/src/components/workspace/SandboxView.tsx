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
        "apple-card overflow-hidden rounded-2xl text-xs",
        run.status === "error" && "ring-1 ring-[var(--danger-vivid)]/35",
        healedFromFailure &&
          run.status === "success" &&
          "ring-1 ring-[var(--chem-vivid)]/45",
      )}
    >
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left transition hover:bg-[var(--bg-subtle)]/55"
      >
        <div className="flex min-w-0 items-center gap-1.5">
          {run.status === "running" ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[var(--accent)]" />
          ) : run.status === "success" ? (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--chem-vivid)]" />
          ) : (
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--danger-vivid)]" />
          )}
          <span className="font-semibold text-[var(--text-primary)]">
            沙盒执行 #{run.attempt}
          </span>
          {run.errorKind && (
            <span className="rounded-full bg-[var(--danger-soft)] px-2 py-0.25 text-[10px] font-medium text-[var(--danger)]">
              {ERROR_KIND_LABELS[run.errorKind] ?? run.errorKind}
            </span>
          )}
          {healedFromFailure && run.status === "success" && (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-[var(--chem-soft)] px-2 py-0.25 text-[10px] font-medium text-[var(--chem)]">
              <Sparkles className="h-2.5 w-2.5" />
              自动修正成功
            </span>
          )}
          {run.files.length > 0 && (
            <span className="rounded-full bg-[var(--accent-soft)] px-2 py-0.25 text-[10px] font-medium text-[var(--accent)]">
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
                  className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-surface)] px-2 py-0.5 font-mono text-[10px] font-medium text-[var(--accent)] shadow-2xs transition hover:bg-[var(--accent-soft)]"
                >
                  <Database className="h-2.5 w-2.5" />
                  {id}
                </button>
              ))}
            </div>
          )}

          {run.code !== null && (
            <div className="overflow-hidden rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)]">
              <div className="flex items-center justify-between border-b border-[var(--border-default)] bg-[var(--bg-subtle)] px-3 py-1.5 text-[10px] text-[var(--text-secondary)]">
                <span className="inline-flex items-center gap-1.5 font-mono font-medium">
                  <Code2 className="h-3 w-3 text-[var(--accent)]" />
                  main.py
                </span>
                <button
                  type="button"
                  onClick={() => void handleCopy()}
                  className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 transition hover:bg-[var(--bg-surface)]"
                >
                  {copied ? (
                    <>
                      <Check className="h-3 w-3 text-[var(--chem-vivid)]" />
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
              <pre className="max-h-56 overflow-auto p-3 font-mono text-[11px] leading-relaxed text-[var(--text-primary)]">
                {run.code}
              </pre>
            </div>
          )}

          {run.errorMessage && (
            <div className="rounded-xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-3 py-2 text-[11px] text-[var(--danger)]">
              {run.errorMessage}
            </div>
          )}

          {run.stdout && (
            <div>
              <div className="mb-1 flex items-center gap-1 text-[10px] font-medium text-[var(--text-muted)]">
                <Terminal className="h-3 w-3" />
                stdout
              </div>
              <pre className="max-h-40 overflow-auto whitespace-pre-wrap rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-2.5 font-mono text-[11px] text-[var(--text-primary)]">
                {run.stdout}
              </pre>
            </div>
          )}

          {run.stderr && (
            <div>
              <div className="mb-1 flex items-center gap-1 text-[10px] font-medium text-[var(--danger)]">
                <Terminal className="h-3 w-3" />
                stderr / traceback
              </div>
              <pre className="max-h-44 overflow-auto whitespace-pre-wrap rounded-xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] p-2.5 font-mono text-[11px] text-[var(--danger)]">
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
      <div className="px-3 py-14 text-center">
        <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent)]">
          <Code2 className="h-5 w-5" />
        </div>
        <p className="text-[13px] font-semibold text-[var(--text-primary)]">
          Docker 隔离沙盒与科研图表
        </p>
        <p className="mt-1.5 text-[11.5px] leading-relaxed text-[var(--text-muted)]">
          调用 <code>run_python</code> 执行自定义排序、统计分析或 Matplotlib 绘图后，脚本自愈轨迹与高清图表将呈现于此。
        </p>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {threadId !== null && artifacts.length > 0 && (
        <div className="space-y-2">
          <div className="flex items-center gap-1.5 px-0.5 text-xs font-semibold text-[var(--text-primary)]">
            <ImageIcon className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span>沙盒生成图表 ({artifacts.length})</span>
          </div>
          <div className="grid grid-cols-1 gap-2.5">
            {artifacts.map((file) => (
              <figure
                key={file.artifact_id}
                className="group overflow-hidden rounded-2xl border border-[var(--border-default)] bg-white p-2.5 shadow-[var(--shadow-card)]"
              >
                <div
                  onClick={() => setLightbox(file)}
                  className="relative cursor-zoom-in overflow-hidden rounded-xl"
                >
                  <img
                    src={api.artifactUrl(threadId, file.artifact_id)}
                    alt={file.filename}
                    className="max-h-64 w-full object-contain"
                  />
                  <span className="absolute right-2.5 top-2.5 inline-flex items-center gap-1 rounded-full bg-black/65 px-2.5 py-1 text-[10px] font-medium text-white opacity-0 backdrop-blur-xs transition group-hover:opacity-100">
                    <Maximize2 className="h-3 w-3" />
                    放大查看
                  </span>
                </div>
                <figcaption className="mt-2 flex items-center justify-between gap-2 px-1 text-[11px] text-[#515154]">
                  <div className="min-w-0 truncate">
                    <span className="font-mono font-medium text-[#1D1D1F]">
                      {file.filename}
                    </span>
                    <span className="tabular-nums ml-1.5 text-[10px] text-[#86868B]">
                      {formatBytes(file.size_bytes)}
                    </span>
                  </div>
                  <a
                    href={api.artifactUrl(threadId, file.artifact_id)}
                    download={file.filename}
                    className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[#0071E3]/10 px-2.5 py-0.5 text-[11px] font-medium text-[#0071E3] transition hover:bg-[#0071E3] hover:text-white"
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
          <div className="flex items-center gap-1.5 px-0.5 text-xs font-semibold text-[var(--text-primary)]">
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
          className="apple-backdrop-animate fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-6 backdrop-blur-md"
        >
          <div
            onClick={(e) => e.stopPropagation()}
            className="apple-sheet-animate flex max-h-[90vh] max-w-[90vw] flex-col overflow-hidden rounded-3xl border border-white/15 bg-white shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-black/[0.07] bg-[#F5F5F7]/90 px-5 py-3 text-[#1D1D1F]">
              <span className="font-mono text-xs font-semibold">
                {lightbox.filename}
              </span>
              <div className="flex items-center gap-2">
                <a
                  href={api.artifactUrl(threadId, lightbox.artifact_id)}
                  download={lightbox.filename}
                  className="inline-flex items-center gap-1 rounded-full bg-[#0071E3] px-3 py-1 text-xs font-medium text-white transition hover:bg-[#0077ED]"
                >
                  <Download className="h-3.5 w-3.5" />
                  下载原图
                </a>
                <button
                  type="button"
                  onClick={() => setLightbox(null)}
                  className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-black/[0.06] text-[#515154] transition hover:text-[#1D1D1F]"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            <div className="overflow-auto bg-white p-5">
              <img
                src={api.artifactUrl(threadId, lightbox.artifact_id)}
                alt={lightbox.filename}
                className="max-h-[76vh] max-w-full object-contain"
              />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
