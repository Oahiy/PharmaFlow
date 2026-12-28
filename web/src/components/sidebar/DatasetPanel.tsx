import {
  CheckCircle2,
  Database,
  Download,
  Eye,
  FileSpreadsheet,
  Upload,
} from "lucide-react";
import { useRef, useState } from "react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";
import { formatBytes } from "../../lib/time.ts";
import type { DatasetKind, DatasetSummary } from "../../types/api.ts";

interface DatasetPanelProps {
  datasets: DatasetSummary[];
  selectedDatasetId: string | null;
  previewDatasetId: string | null;
  uploading: boolean;
  uploadError: string | null;
  onUploadFile: (file: File) => Promise<void>;
  onSelectForChat: (datasetId: string | null) => void;
  onPreviewDataset: (datasetId: string) => void;
}

const KIND_META: Record<DatasetKind, { label: string; style: string }> = {
  builtin: {
    label: "内置示例",
    style: "bg-indigo-500/12 text-indigo-700 dark:text-indigo-300",
  },
  uploaded: {
    label: "已上传",
    style: "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300",
  },
  derived: {
    label: "性质派生",
    style: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  },
};

export function DatasetPanel({
  datasets,
  selectedDatasetId,
  previewDatasetId,
  uploading,
  uploadError,
  onUploadFile,
  onSelectForChat,
  onPreviewDataset,
}: DatasetPanelProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragOver, setDragOver] = useState(false);

  const handleFiles = async (files: FileList | null) => {
    const file = files?.[0];
    if (!file) {
      return;
    }
    await onUploadFile(file);
    if (inputRef.current) {
      inputRef.current.value = "";
    }
  };

  return (
    <div className="flex h-full flex-col">
      <div className="p-3 pb-2">
        <input
          ref={inputRef}
          type="file"
          accept=".csv,text/csv"
          className="hidden"
          onChange={(e) => void handleFiles(e.target.files)}
        />
        <div
          role="button"
          tabIndex={0}
          onClick={() => inputRef.current?.click()}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === " ") {
              inputRef.current?.click();
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setDragOver(true);
          }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragOver(false);
            void handleFiles(e.dataTransfer.files);
          }}
          className={cn(
            "flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed px-3 py-4 text-center transition",
            dragOver
              ? "border-[var(--accent)] bg-[var(--accent-soft)]"
              : "border-[var(--border-strong)] bg-[var(--bg-canvas)] hover:border-[var(--accent)]",
          )}
        >
          <Upload className="mb-1.5 h-4 w-4 text-[var(--accent)]" />
          <div className="text-xs font-medium text-[var(--text-primary)]">
            {uploading ? "正在校验并上传 CSV..." : "拖拽或点击上传候选分子 CSV"}
          </div>
          <div className="mt-0.5 text-[11px] text-[var(--text-muted)]">
            UTF-8 编码，表头须包含小写 smiles 列
          </div>
        </div>

        {uploadError !== null && (
          <div className="mt-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-2.5 py-2 text-xs text-rose-700 dark:text-rose-300">
            {uploadError}
          </div>
        )}
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto px-3 pb-3">
        {datasets.length === 0 ? (
          <div className="py-8 text-center text-xs text-[var(--text-muted)]">
            暂无可用数据集
          </div>
        ) : (
          datasets.map((ds) => {
            const attached = selectedDatasetId === ds.dataset_id;
            const previewing = previewDatasetId === ds.dataset_id;
            const meta = KIND_META[ds.kind];

            return (
              <div
                key={ds.dataset_id}
                className={cn(
                  "rounded-xl border p-2.5 transition",
                  attached
                    ? "border-emerald-500/45 bg-[var(--chem-soft)]"
                    : previewing
                      ? "border-indigo-500/40 bg-[var(--accent-soft)]"
                      : "border-[var(--border-default)] bg-[var(--bg-surface)] hover:border-[var(--border-strong)]",
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <FileSpreadsheet className="h-3.5 w-3.5 shrink-0 text-[var(--chem)]" />
                    <span
                      title={ds.dataset_id}
                      className="truncate font-mono text-xs font-medium text-[var(--text-primary)]"
                    >
                      {ds.dataset_id}
                    </span>
                  </div>
                  <span
                    className={cn(
                      "shrink-0 rounded-full px-1.5 py-0.5 text-[10px] font-medium",
                      meta.style,
                    )}
                  >
                    {meta.label}
                  </span>
                </div>

                <div className="mt-1.5 flex items-center gap-2 text-[11px] text-[var(--text-muted)]">
                  <span>{ds.row_count} 行</span>
                  <span>·</span>
                  <span>{ds.columns.length} 列</span>
                  <span>·</span>
                  <span>{formatBytes(ds.size_bytes)}</span>
                </div>

                <div className="mt-1.5 flex flex-wrap gap-1">
                  {ds.columns.slice(0, 5).map((col) => (
                    <span
                      key={col}
                      className="rounded bg-[var(--bg-subtle)] px-1.5 py-0.25 font-mono text-[10px] text-[var(--text-secondary)]"
                    >
                      {col}
                    </span>
                  ))}
                  {ds.columns.length > 5 && (
                    <span className="text-[10px] text-[var(--text-muted)]">
                      +{ds.columns.length - 5}
                    </span>
                  )}
                </div>

                <div className="mt-2.5 flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() =>
                      onSelectForChat(attached ? null : ds.dataset_id)
                    }
                    className={cn(
                      "inline-flex flex-1 items-center justify-center gap-1 rounded-md border px-2 py-1 text-[11px] font-medium transition",
                      attached
                        ? "border-emerald-600 bg-emerald-600 text-white hover:bg-emerald-700"
                        : "border-[var(--border-default)] bg-[var(--bg-canvas)] text-[var(--text-primary)] hover:border-[var(--border-strong)]",
                    )}
                  >
                    {attached ? (
                      <>
                        <CheckCircle2 className="h-3 w-3" />
                        已绑定本轮
                      </>
                    ) : (
                      <>
                        <Database className="h-3 w-3" />
                        绑定提问
                      </>
                    )}
                  </button>

                  <button
                    type="button"
                    title="在右侧预览数据表"
                    onClick={() => onPreviewDataset(ds.dataset_id)}
                    className="inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2 text-[11px] text-[var(--text-secondary)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
                  >
                    <Eye className="h-3 w-3" />
                    预览
                  </button>

                  <a
                    href={api.datasetDownloadUrl(ds.dataset_id)}
                    download={`${ds.dataset_id}.csv`}
                    title="下载 CSV"
                    className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border-default)] bg-[var(--bg-canvas)] text-[var(--text-secondary)] transition hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
                  >
                    <Download className="h-3 w-3" />
                  </a>
                </div>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
