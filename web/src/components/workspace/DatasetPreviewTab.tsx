import { useQuery } from "@tanstack/react-query";
import {
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Database,
  Download,
  FileSpreadsheet,
  Loader2,
} from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";

interface DatasetPreviewTabProps {
  datasetId: string | null;
  selectedDatasetId: string | null;
  onSelectForChat: (datasetId: string) => void;
}

const PAGE_SIZE = 20;

export function DatasetPreviewTab({
  datasetId,
  selectedDatasetId,
  onSelectForChat,
}: DatasetPreviewTabProps) {
  const [page, setPage] = useState(0);

  useEffect(() => {
    setPage(0);
  }, [datasetId]);

  const query = useQuery({
    queryKey: ["dataset-preview", datasetId, page],
    queryFn: () =>
      api.previewDataset(datasetId as string, PAGE_SIZE, page * PAGE_SIZE),
    enabled: datasetId !== null,
  });

  if (datasetId === null) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-6 text-center">
        <FileSpreadsheet className="mb-2.5 h-8 w-8 text-[var(--text-muted)]" />
        <p className="text-xs font-medium text-[var(--text-primary)]">
          尚未选择要预览的数据集
        </p>
        <p className="mt-1 text-[11px] text-[var(--text-muted)]">
          在左栏「数据集」面板点击任意 CSV 的「预览」按钮，即可分页检查列名与 SMILES 数据。
        </p>
      </div>
    );
  }

  if (query.isLoading) {
    return (
      <div className="flex h-full items-center justify-center gap-2 text-xs text-[var(--text-muted)]">
        <Loader2 className="h-4 w-4 animate-spin" />
        正在加载数据集预览...
      </div>
    );
  }

  if (query.error !== null) {
    return (
      <div className="p-4">
        <div className="rounded-xl border border-rose-500/35 bg-[var(--danger-soft)] p-3 text-xs text-rose-700 dark:text-rose-300">
          {query.error instanceof Error
            ? query.error.message
            : "无法加载数据集预览"}
        </div>
      </div>
    );
  }

  const data = query.data;
  if (!data) {
    return null;
  }

  const totalPages = Math.max(1, Math.ceil(data.total_rows / PAGE_SIZE));
  const bound = selectedDatasetId === data.dataset_id;

  return (
    <div className="flex h-full flex-col">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-default)] px-3.5 py-2.5">
        <div className="min-w-0">
          <div className="truncate font-mono text-xs font-semibold text-[var(--text-primary)]">
            {data.dataset_id}
          </div>
          <div className="text-[11px] text-[var(--text-muted)]">
            共 {data.total_rows} 行 · {data.columns.length} 列
          </div>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => onSelectForChat(data.dataset_id)}
            className={cn(
              "inline-flex h-7 items-center gap-1 rounded-md px-2.5 text-[11px] font-medium transition",
              bound
                ? "bg-emerald-600 text-white"
                : "border border-[var(--border-default)] bg-[var(--bg-canvas)] text-[var(--text-primary)] hover:border-[var(--accent)]",
            )}
          >
            {bound ? (
              <>
                <CheckCircle2 className="h-3 w-3" />
                已绑定
              </>
            ) : (
              <>
                <Database className="h-3 w-3" />
                绑定到对话
              </>
            )}
          </button>

          <a
            href={api.datasetDownloadUrl(data.dataset_id)}
            download={`${data.dataset_id}.csv`}
            className="inline-flex h-7 items-center gap-1 rounded-md border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          >
            <Download className="h-3 w-3" />
            CSV
          </a>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-auto">
        <table className="w-full border-collapse text-left text-xs">
          <thead className="sticky top-0 z-10 bg-[var(--bg-subtle)] text-[11px] text-[var(--text-secondary)]">
            <tr>
              <th className="border-b border-[var(--border-default)] px-2.5 py-2 font-medium">
                #
              </th>
              {data.columns.map((col) => (
                <th
                  key={col}
                  className="border-b border-[var(--border-default)] px-2.5 py-2 font-mono font-semibold whitespace-nowrap"
                >
                  {col}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-default)]">
            {data.rows.map((row, idx) => (
              <tr
                key={`${data.offset + idx}`}
                className="hover:bg-[var(--bg-subtle)]/50"
              >
                <td className="px-2.5 py-1.5 font-mono text-[11px] text-[var(--text-muted)]">
                  {data.offset + idx + 1}
                </td>
                {data.columns.map((col) => (
                  <td
                    key={col}
                    className={cn(
                      "max-w-56 truncate px-2.5 py-1.5 text-[11px] text-[var(--text-primary)]",
                      col === "smiles" && "font-mono",
                    )}
                    title={row[col]}
                  >
                    {row[col]}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between border-t border-[var(--border-default)] px-3.5 py-2 text-[11px] text-[var(--text-secondary)]">
        <span>
          第 {page + 1} / {totalPages} 页
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={page === 0}
            onClick={() => setPage((p) => Math.max(0, p - 1))}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border-default)] hover:bg-[var(--bg-subtle)] disabled:opacity-40"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            disabled={page + 1 >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border-default)] hover:bg-[var(--bg-subtle)] disabled:opacity-40"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );
}
