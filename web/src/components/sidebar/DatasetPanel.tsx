import {
  CheckCircle2,
  ClipboardPaste,
  Database,
  Download,
  Eye,
  FileDown,
  FileSpreadsheet,
  Upload,
} from "lucide-react";
import { useRef, useState } from "react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";
import { SAMPLE_CSV_TEMPLATE } from "../../lib/smilesImport.ts";
import { formatBytes } from "../../lib/time.ts";
import type { DatasetKind, DatasetSummary } from "../../types/api.ts";
import { PasteSmilesModal } from "./PasteSmilesModal.tsx";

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
    style: "bg-[var(--accent-soft)] text-[var(--accent)]",
  },
  uploaded: {
    label: "已上传",
    style: "bg-[var(--chem-soft)] text-[var(--chem)]",
  },
  derived: {
    label: "性质派生",
    style: "bg-[var(--warn-soft)] text-[var(--warn)]",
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
  const [pasteOpen, setPasteOpen] = useState(false);

  const handleDownloadTemplate = () => {
    const blob = new Blob([SAMPLE_CSV_TEMPLATE], {
      type: "text/csv;charset=utf-8;",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "pharmaflow-template.csv";
    link.click();
    URL.revokeObjectURL(url);
  };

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
      <div className="px-3 pb-2.5 pt-1.5">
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
            "flex cursor-pointer flex-col items-center justify-center rounded-2xl border border-dashed px-3 py-4 text-center transition-all",
            dragOver
              ? "scale-[1.01] border-[var(--accent)] bg-[var(--accent-soft)]"
              : "border-[var(--border-strong)] bg-[var(--bg-surface)]/70 hover:border-[var(--accent)] hover:bg-[var(--bg-surface)]",
          )}
        >
          <div className="mb-1.5 flex h-7 w-7 items-center justify-center rounded-full bg-[var(--accent-soft)] text-[var(--accent)]">
            <Upload className="h-3.5 w-3.5" />
          </div>
          <div className="text-xs font-medium text-[var(--text-primary)]">
            {uploading ? "正在校验并导入 CSV..." : "拖拽或点击导入分子库 CSV"}
          </div>
          <div className="mt-0.5 text-[11px] text-[var(--text-muted)]">
            UTF-8 编码，表头包含小写 <code>smiles</code> 列
          </div>
        </div>

        <div className="mt-2 grid grid-cols-2 gap-1.5">
          <button
            type="button"
            disabled={uploading}
            onClick={() => setPasteOpen(true)}
            className="inline-flex h-7.5 items-center justify-center gap-1 rounded-xl bg-[var(--bg-subtle)] px-2 text-[11px] font-medium text-[var(--text-primary)] transition hover:bg-[var(--accent-soft)] hover:text-[var(--accent)] active:scale-[0.98] disabled:opacity-50"
          >
            <ClipboardPaste className="h-3 w-3" />
            粘贴 SMILES
          </button>
          <button
            type="button"
            onClick={handleDownloadTemplate}
            className="inline-flex h-7.5 items-center justify-center gap-1 rounded-xl bg-[var(--bg-subtle)] px-2 text-[11px] font-medium text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] active:scale-[0.98]"
          >
            <FileDown className="h-3 w-3" />
            CSV 模板
          </button>
        </div>

        {uploadError !== null && !pasteOpen && (
          <div className="mt-2 rounded-xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-2.5 py-2 text-xs text-[var(--danger)]">
            {uploadError}
          </div>
        )}
      </div>

      <div className="flex-1 space-y-2 overflow-y-auto px-3 pb-3">
        {datasets.length === 0 ? (
          <div className="py-10 text-center text-xs text-[var(--text-muted)]">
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
                  "apple-card rounded-2xl p-3 transition-all",
                  attached && "ring-[1.5px] ring-[var(--chem-vivid)]/55",
                  !attached && previewing && "ring-[1.5px] ring-[var(--accent)]/45",
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex min-w-0 items-center gap-1.5">
                    <FileSpreadsheet className="h-3.5 w-3.5 shrink-0 text-[var(--chem)]" />
                    <span
                      title={ds.dataset_id}
                      className="truncate font-mono text-xs font-semibold text-[var(--text-primary)]"
                    >
                      {ds.dataset_id}
                    </span>
                  </div>
                  <span
                    className={cn(
                      "shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium",
                      meta.style,
                    )}
                  >
                    {meta.label}
                  </span>
                </div>

                <div className="tabular-nums mt-1.5 flex items-center gap-1.5 text-[11px] text-[var(--text-muted)]">
                  <span>{ds.row_count} 行</span>
                  <span>·</span>
                  <span>{ds.columns.length} 列</span>
                  <span>·</span>
                  <span>{formatBytes(ds.size_bytes)}</span>
                </div>

                <div className="mt-2 flex flex-wrap gap-1">
                  {ds.columns.slice(0, 5).map((col) => (
                    <span
                      key={col}
                      className="rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-secondary)]"
                    >
                      {col}
                    </span>
                  ))}
                  {ds.columns.length > 5 && (
                    <span className="self-center text-[10px] text-[var(--text-muted)]">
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
                      "inline-flex h-7 flex-1 items-center justify-center gap-1 rounded-lg px-2 text-[11px] font-medium transition active:scale-[0.98]",
                      attached
                        ? "bg-[var(--chem)] text-white hover:opacity-95"
                        : "bg-[var(--bg-subtle)] text-[var(--text-primary)] hover:bg-[var(--accent-soft)] hover:text-[var(--accent)]",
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
                    className="inline-flex h-7 items-center gap-1 rounded-lg bg-[var(--bg-subtle)] px-2.5 text-[11px] font-medium text-[var(--text-secondary)] transition active:scale-95 hover:text-[var(--accent)]"
                  >
                    <Eye className="h-3 w-3" />
                    预览
                  </button>

                  <a
                    href={api.datasetDownloadUrl(ds.dataset_id)}
                    download={`${ds.dataset_id}.csv`}
                    title="下载 CSV"
                    className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--bg-subtle)] text-[var(--text-secondary)] transition active:scale-95 hover:text-[var(--text-primary)]"
                  >
                    <Download className="h-3 w-3" />
                  </a>
                </div>
              </div>
            );
          })
        )}
      </div>

      {pasteOpen && (
        <PasteSmilesModal
          uploading={uploading}
          serverError={uploadError}
          onClose={() => setPasteOpen(false)}
          onUploadFile={onUploadFile}
        />
      )}
    </div>
  );
}
