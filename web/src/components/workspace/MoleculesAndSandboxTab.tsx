import { useQuery } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  Code2,
  Download,
  Eye,
  FlaskConical,
  LayoutGrid,
  Search,
  Table as TableIcon,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";
import {
  filterAndSortMolecules,
  moleculesToCsv,
  type ChemistryWorkspaceData,
  type MoleculeSortKey,
  type MoleculeStatusFilter,
  type SortDirection,
  type WorkbenchMoleculeRow,
} from "../../lib/molecules.ts";
import { MoleculeInspectorModal, MoleculeSvgCard } from "./MoleculeSvgCard.tsx";
import { SandboxView } from "./SandboxView.tsx";

interface MoleculesAndSandboxTabProps {
  threadId: string | null;
  data: ChemistryWorkspaceData;
  onPreviewDataset: (datasetId: string) => void;
}

const GRID_PAGE_SIZE = 12;

export function MoleculesAndSandboxTab({
  threadId,
  data,
  onPreviewDataset,
}: MoleculesAndSandboxTabProps) {
  const hasMolecules = data.molecules.length > 0;
  const hasSandbox =
    data.sandboxRuns.length > 0 || data.allArtifacts.length > 0;

  const [subTab, setSubTab] = useState<"molecules" | "sandbox">(
    hasMolecules || !hasSandbox ? "molecules" : "sandbox",
  );
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] =
    useState<MoleculeStatusFilter>("all");
  const [sortBy, setSortBy] = useState<MoleculeSortKey>("index");
  const [sortDir, setSortDir] = useState<SortDirection>("asc");
  const [page, setPage] = useState(0);
  const [inspected, setInspected] = useState<WorkbenchMoleculeRow | null>(null);

  useEffect(() => {
    if (!hasMolecules && hasSandbox) {
      setSubTab("sandbox");
    }
  }, [hasMolecules, hasSandbox]);

  useEffect(() => {
    setPage(0);
  }, [search, statusFilter, sortBy, sortDir, threadId]);

  const filtered = useMemo(
    () =>
      filterAndSortMolecules(data.molecules, {
        search,
        statusFilter,
        sortBy,
        sortDir,
      }),
    [data.molecules, search, sortBy, sortDir, statusFilter],
  );

  const totalPages = Math.max(1, Math.ceil(filtered.length / GRID_PAGE_SIZE));
  const currentPageRows = useMemo(
    () =>
      viewMode === "grid"
        ? filtered.slice(page * GRID_PAGE_SIZE, (page + 1) * GRID_PAGE_SIZE)
        : filtered,
    [filtered, page, viewMode],
  );

  const validSmilesForSvg = useMemo(
    () =>
      Array.from(
        new Set(
          currentPageRows
            .filter((row) => row.valid)
            .map((row) => row.smiles),
        ),
      ),
    [currentPageRows],
  );

  const svgQuery = useQuery({
    queryKey: ["batch-svg", data.parentSmiles, validSmilesForSvg],
    queryFn: () =>
      api.batchSvg({
        smiles: validSmilesForSvg,
        reference_smiles: data.parentSmiles,
        width: 240,
        height: 150,
      }),
    enabled:
      subTab === "molecules" &&
      viewMode === "grid" &&
      validSmilesForSvg.length > 0,
    staleTime: 5 * 60 * 1000,
  });

  const svgBySmiles = useMemo(() => {
    const map = new Map<string, { svg: string | null; highlighted: boolean }>();
    for (const item of svgQuery.data?.items ?? []) {
      map.set(item.smiles, {
        svg: item.svg,
        highlighted: item.highlighted_atoms.length > 0,
      });
    }
    return map;
  }, [svgQuery.data]);

  const toggleSort = (column: MoleculeSortKey) => {
    if (sortBy === column) {
      setSortDir((prev) => (prev === "asc" ? "desc" : "asc"));
    } else {
      setSortBy(column);
      setSortDir(column === "qed" ? "desc" : "asc");
    }
  };

  const handleExportCsv = () => {
    const csv = moleculesToCsv(filtered);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `pharmaflow-molecules-${filtered.length}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const totalCount =
    data.screeningSummary?.totalCount ?? data.molecules.length;
  const passedCount =
    data.screeningSummary?.passedCount ??
    data.molecules.filter((row) => row.passesFilter === true).length;
  const painsCount =
    data.screeningSummary?.painsCount ??
    data.molecules.filter((row) => (row.painsAlerts?.length ?? 0) > 0).length;
  const invalidCount =
    data.screeningSummary?.invalidCount ??
    data.molecules.filter((row) => !row.valid).length;

  return (
    <div className="space-y-3 p-3.5">
      {/* Sub-navigation between Molecules and Sandbox */}
      <div className="grid grid-cols-2 gap-1 rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] p-1">
        <button
          type="button"
          onClick={() => setSubTab("molecules")}
          className={cn(
            "inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-medium transition",
            subTab === "molecules"
              ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-2xs"
              : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
          )}
        >
          <FlaskConical className="h-3.5 w-3.5 text-emerald-600" />
          <span>2D 分子与筛选</span>
          {data.molecules.length > 0 && (
            <span className="rounded-full bg-[var(--bg-subtle)] px-1.5 text-[10px] text-[var(--text-muted)]">
              {data.molecules.length}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setSubTab("sandbox")}
          className={cn(
            "inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-medium transition",
            subTab === "sandbox"
              ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-2xs"
              : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
          )}
        >
          <Code2 className="h-3.5 w-3.5 text-indigo-500" />
          <span>沙盒代码与图表</span>
          {data.sandboxRuns.length + data.allArtifacts.length > 0 && (
            <span className="rounded-full bg-[var(--bg-subtle)] px-1.5 text-[10px] text-[var(--text-muted)]">
              {data.allArtifacts.length || data.sandboxRuns.length}
            </span>
          )}
        </button>
      </div>

      {subTab === "sandbox" ? (
        <SandboxView
          threadId={threadId}
          runs={data.sandboxRuns}
          artifacts={data.allArtifacts}
          onPreviewDataset={onPreviewDataset}
        />
      ) : !hasMolecules ? (
        <div className="py-12 text-center">
          <FlaskConical className="mx-auto mb-2.5 h-8 w-8 text-[var(--text-muted)]" />
          <p className="text-xs font-medium text-[var(--text-primary)]">
            2D 分子结构与类药性工作台
          </p>
          <p className="mt-1 text-[11px] leading-relaxed text-[var(--text-muted)]">
            执行性质计算、Lipinski/PAINS 筛选或分子改造后，所有候选分子将自动以 RDKit 2D 结构卡片与多维排序表呈现于此。
          </p>
        </div>
      ) : (
        <>
          {/* Screening KPI strip */}
          <div className="grid grid-cols-4 gap-1.5 text-center">
            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2 py-2">
              <div className="text-sm font-semibold text-[var(--text-primary)]">
                {totalCount}
              </div>
              <div className="text-[10px] text-[var(--text-muted)]">总分子</div>
            </div>
            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2 py-2">
              <div className="text-sm font-semibold text-emerald-600 dark:text-emerald-400">
                {passedCount}
              </div>
              <div className="text-[10px] text-[var(--text-muted)]">
                通过筛选
              </div>
            </div>
            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2 py-2">
              <div className="text-sm font-semibold text-rose-600 dark:text-rose-400">
                {painsCount}
              </div>
              <div className="text-[10px] text-[var(--text-muted)]">
                PAINS 命中
              </div>
            </div>
            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2 py-2">
              <div className="text-sm font-semibold text-amber-600 dark:text-amber-400">
                {invalidCount}
              </div>
              <div className="text-[10px] text-[var(--text-muted)]">
                非法 SMILES
              </div>
            </div>
          </div>

          {/* Derived dataset quick actions */}
          {data.derivedDatasetIds.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-indigo-500/25 bg-[var(--accent-soft)] px-3 py-2 text-[11px]">
              <span className="truncate font-mono text-[var(--accent)]">
                派生性质集：{data.derivedDatasetIds[data.derivedDatasetIds.length - 1]}
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() =>
                    onPreviewDataset(
                      data.derivedDatasetIds[data.derivedDatasetIds.length - 1],
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-md bg-[var(--bg-surface)] px-2 py-0.5 text-[10px] font-medium text-[var(--text-primary)] hover:text-[var(--accent)]"
                >
                  <Eye className="h-3 w-3" />
                  预览
                </button>
                <a
                  href={api.datasetDownloadUrl(
                    data.derivedDatasetIds[data.derivedDatasetIds.length - 1],
                  )}
                  download={`${data.derivedDatasetIds[data.derivedDatasetIds.length - 1]}.csv`}
                  className="inline-flex items-center gap-1 rounded-md bg-[var(--accent)] px-2 py-0.5 text-[10px] font-medium text-white hover:bg-[var(--accent-hover)]"
                >
                  <Download className="h-3 w-3" />
                  下载 CSV
                </a>
              </div>
            </div>
          )}

          {/* Search, filter pills, sort and view switcher */}
          <div className="space-y-2">
            <div className="flex items-center gap-1.5">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
                <input
                  type="text"
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="搜索 ChEMBL ID / SMILES..."
                  className="h-7.5 w-full rounded-lg border border-[var(--border-default)] bg-[var(--bg-canvas)] pl-8 pr-2 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                />
              </div>

              <div className="inline-flex rounded-lg border border-[var(--border-default)] bg-[var(--bg-canvas)] p-0.5">
                <button
                  type="button"
                  onClick={() => setViewMode("grid")}
                  title="2D 分子卡片网格"
                  className={cn(
                    "inline-flex h-6.5 items-center gap-1 rounded-md px-2 text-[11px] font-medium transition",
                    viewMode === "grid"
                      ? "bg-[var(--bg-surface)] text-[var(--accent)] shadow-2xs"
                      : "text-[var(--text-muted)] hover:text-[var(--text-primary)]",
                  )}
                >
                  <LayoutGrid className="h-3.5 w-3.5" />
                  卡片
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("table")}
                  title="排序数据表"
                  className={cn(
                    "inline-flex h-6.5 items-center gap-1 rounded-md px-2 text-[11px] font-medium transition",
                    viewMode === "table"
                      ? "bg-[var(--bg-surface)] text-[var(--accent)] shadow-2xs"
                      : "text-[var(--text-muted)] hover:text-[var(--text-primary)]",
                  )}
                >
                  <TableIcon className="h-3.5 w-3.5" />
                  表格
                </button>
              </div>

              <button
                type="button"
                onClick={handleExportCsv}
                title="导出当前筛选分子为 CSV"
                className="inline-flex h-7.5 items-center gap-1 rounded-lg border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2 text-[11px] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
              >
                <Download className="h-3.5 w-3.5" />
                导出
              </button>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-2 text-[10px]">
              <div className="flex flex-wrap gap-1">
                {(
                  [
                    ["all", "全部"],
                    ["passed", "通过"],
                    ["failed", "未通过"],
                    ["pains", "PAINS"],
                    ["invalid", "非法"],
                  ] as const
                ).map(([id, label]) => (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setStatusFilter(id)}
                    className={cn(
                      "rounded-full px-2 py-0.5 font-medium transition",
                      statusFilter === id
                        ? "bg-[var(--accent)] text-white"
                        : "bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
                    )}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-1">
                <span className="text-[var(--text-muted)]">排序:</span>
                <select
                  value={sortBy}
                  onChange={(e) => toggleSort(e.target.value as MoleculeSortKey)}
                  className="rounded border border-[var(--border-default)] bg-[var(--bg-canvas)] px-1.5 py-0.5 text-[10px] text-[var(--text-primary)] outline-none"
                >
                  <option value="index">默认顺序</option>
                  <option value="qed">QED</option>
                  <option value="logp">LogP</option>
                  <option value="mw">MW</option>
                  <option value="tpsa">TPSA</option>
                  <option value="delta_logp">ΔLogP</option>
                </select>
                <button
                  type="button"
                  onClick={() =>
                    setSortDir((prev) => (prev === "asc" ? "desc" : "asc"))
                  }
                  className="inline-flex h-5.5 w-5.5 items-center justify-center rounded border border-[var(--border-default)] bg-[var(--bg-canvas)] text-[var(--text-secondary)]"
                  title={sortDir === "asc" ? "当前升序" : "当前降序"}
                >
                  {sortDir === "asc" ? (
                    <ArrowUp className="h-3 w-3" />
                  ) : (
                    <ArrowDown className="h-3 w-3" />
                  )}
                </button>
              </div>
            </div>
          </div>

          {filtered.length === 0 ? (
            <div className="py-8 text-center text-xs text-[var(--text-muted)]">
              当前过滤条件下没有匹配的分子
            </div>
          ) : viewMode === "grid" ? (
            <>
              <div className="grid grid-cols-1 gap-2.5 xl:grid-cols-2">
                {currentPageRows.map((row) => {
                  const rendered = svgBySmiles.get(row.smiles);
                  return (
                    <MoleculeSvgCard
                      key={row.key}
                      row={row}
                      svg={rendered?.svg}
                      svgLoading={svgQuery.isLoading}
                      hasDiffHighlight={Boolean(rendered?.highlighted)}
                      onInspect={setInspected}
                    />
                  );
                })}
              </div>

              {totalPages > 1 && (
                <div className="flex items-center justify-between pt-1 text-[11px] text-[var(--text-secondary)]">
                  <span>
                    第 {page + 1} / {totalPages} 页（共 {filtered.length} 个）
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
                      onClick={() =>
                        setPage((p) => Math.min(totalPages - 1, p + 1))
                      }
                      className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border-default)] hover:bg-[var(--bg-subtle)] disabled:opacity-40"
                    >
                      <ChevronRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="overflow-hidden rounded-xl border border-[var(--border-default)]">
              <div className="max-h-[30rem] overflow-auto">
                <table className="w-full border-collapse text-left text-[11px]">
                  <thead className="sticky top-0 z-10 bg-[var(--bg-subtle)] text-[10px] text-[var(--text-secondary)]">
                    <tr>
                      <th className="border-b border-[var(--border-default)] px-2 py-1.5">
                        分子 / SMILES
                      </th>
                      <th
                        onClick={() => toggleSort("mw")}
                        className="cursor-pointer border-b border-[var(--border-default)] px-2 py-1.5 text-right hover:text-[var(--accent)]"
                      >
                        MW
                      </th>
                      <th
                        onClick={() => toggleSort("logp")}
                        className="cursor-pointer border-b border-[var(--border-default)] px-2 py-1.5 text-right hover:text-[var(--accent)]"
                      >
                        LogP
                      </th>
                      <th
                        onClick={() => toggleSort("qed")}
                        className="cursor-pointer border-b border-[var(--border-default)] px-2 py-1.5 text-right hover:text-[var(--accent)]"
                      >
                        QED
                      </th>
                      <th className="border-b border-[var(--border-default)] px-2 py-1.5">
                        状态
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-default)]">
                    {filtered.map((row) => (
                      <tr
                        key={row.key}
                        onClick={() => setInspected(row)}
                        className="cursor-pointer hover:bg-[var(--bg-subtle)]/60"
                      >
                        <td className="max-w-36 px-2 py-1.5">
                          <div className="truncate font-mono text-[10px] font-semibold text-[var(--text-primary)]">
                            {row.chemblId ??
                              row.ruleDescription ??
                              `#${row.index + 1}`}
                          </div>
                          <div
                            title={row.smiles}
                            className="truncate font-mono text-[10px] text-[var(--text-muted)]"
                          >
                            {row.smiles}
                          </div>
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono text-[10px]">
                          {row.mw === null ? "—" : row.mw.toFixed(1)}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono text-[10px]">
                          {row.logp === null ? "—" : row.logp.toFixed(2)}
                        </td>
                        <td className="px-2 py-1.5 text-right font-mono text-[10px]">
                          {row.qed === null ? "—" : row.qed.toFixed(3)}
                        </td>
                        <td className="px-2 py-1.5 text-[10px]">
                          {!row.valid ? (
                            <span className="rounded bg-rose-500/15 px-1.5 py-0.25 text-rose-700 dark:text-rose-300">
                              非法
                            </span>
                          ) : row.passesFilter === true ? (
                            <span className="rounded bg-emerald-500/15 px-1.5 py-0.25 text-emerald-700 dark:text-emerald-300">
                              通过
                            </span>
                          ) : row.passesFilter === false ? (
                            <span className="rounded bg-amber-500/15 px-1.5 py-0.25 text-amber-800 dark:text-amber-300">
                              {row.painsAlerts && row.painsAlerts.length > 0
                                ? "PAINS"
                                : "Lipinski"}
                            </span>
                          ) : (
                            <span className="text-[var(--text-muted)]">
                              已计算
                            </span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}

      {inspected !== null && (
        <MoleculeInspectorModal
          row={inspected}
          parentSmiles={data.parentSmiles}
          onClose={() => setInspected(null)}
        />
      )}
    </div>
  );
}
