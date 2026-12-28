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
  X,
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
    <div className="space-y-3 px-3.5 pb-4 pt-1.5">
      {/* Apple Segmented Sub-navigation */}
      <div className="apple-segmented grid grid-cols-2 gap-0.5">
        <button
          type="button"
          onClick={() => setSubTab("molecules")}
          className={cn(
            "inline-flex items-center justify-center gap-1.5 rounded-[8px] py-1.5 text-[11.5px] font-medium transition-all",
            subTab === "molecules"
              ? "apple-segmented-active"
              : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
          )}
        >
          <FlaskConical className="h-3.5 w-3.5 text-[var(--chem)]" />
          <span>2D 分子与筛选</span>
          {data.molecules.length > 0 && (
            <span className="tabular-nums text-[10px] text-[var(--text-muted)]">
              {data.molecules.length}
            </span>
          )}
        </button>

        <button
          type="button"
          onClick={() => setSubTab("sandbox")}
          className={cn(
            "inline-flex items-center justify-center gap-1.5 rounded-[8px] py-1.5 text-[11.5px] font-medium transition-all",
            subTab === "sandbox"
              ? "apple-segmented-active"
              : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
          )}
        >
          <Code2 className="h-3.5 w-3.5 text-[var(--accent)]" />
          <span>沙盒代码与图表</span>
          {data.sandboxRuns.length + data.allArtifacts.length > 0 && (
            <span className="tabular-nums text-[10px] text-[var(--text-muted)]">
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
        <div className="px-3 py-14 text-center">
          <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--chem-soft)] text-[var(--chem)]">
            <FlaskConical className="h-5 w-5" />
          </div>
          <p className="text-[13px] font-semibold text-[var(--text-primary)]">
            2D 分子结构与类药性筛选
          </p>
          <p className="mt-1.5 text-[11.5px] leading-relaxed text-[var(--text-muted)]">
            执行性质计算、Lipinski/PAINS 筛选或分子改造后，所有候选分子将自动以 RDKit 2D 结构卡片与多维排序表呈现于此。
          </p>
        </div>
      ) : (
        <>
          {/* Screening Bento KPI strip */}
          <div className="tabular-nums grid grid-cols-4 gap-2 text-center">
            <div className="apple-card rounded-2xl px-2 py-2.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                {totalCount}
              </div>
              <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                总分子
              </div>
            </div>
            <div className="apple-card rounded-2xl px-2 py-2.5">
              <div className="text-[15px] font-semibold text-[var(--chem)]">
                {passedCount}
              </div>
              <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                通过筛选
              </div>
            </div>
            <div className="apple-card rounded-2xl px-2 py-2.5">
              <div className="text-[15px] font-semibold text-[var(--danger)]">
                {painsCount}
              </div>
              <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                PAINS 命中
              </div>
            </div>
            <div className="apple-card rounded-2xl px-2 py-2.5">
              <div className="text-[15px] font-semibold text-[var(--warn)]">
                {invalidCount}
              </div>
              <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                非法 SMILES
              </div>
            </div>
          </div>

          {/* Derived dataset quick actions */}
          {data.derivedDatasetIds.length > 0 && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[var(--accent)]/22 bg-[var(--accent-soft)] px-3.5 py-2 text-[11px]">
              <span className="truncate font-mono font-medium text-[var(--accent)]">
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
                  className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-surface)] px-2.5 py-0.75 text-[10px] font-medium text-[var(--text-primary)] shadow-2xs transition hover:text-[var(--accent)] active:scale-95"
                >
                  <Eye className="h-3 w-3" />
                  预览
                </button>
                <a
                  href={api.datasetDownloadUrl(
                    data.derivedDatasetIds[data.derivedDatasetIds.length - 1],
                  )}
                  download={`${data.derivedDatasetIds[data.derivedDatasetIds.length - 1]}.csv`}
                  className="inline-flex items-center gap-1 rounded-full bg-[var(--accent)] px-2.5 py-0.75 text-[10px] font-medium text-white transition hover:bg-[var(--accent-hover)] active:scale-95"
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
                  className="h-7.5 w-full rounded-lg border border-transparent bg-[var(--bg-subtle)] pl-8 pr-7 text-xs text-[var(--text-primary)] outline-none transition placeholder:text-[var(--text-muted)] focus:border-[var(--accent)] focus:bg-[var(--bg-surface)] focus:ring-3 focus:ring-[var(--accent)]/15"
                />
                {search.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSearch("")}
                    className="absolute right-2 top-1.5 inline-flex h-4.5 w-4.5 items-center justify-center rounded-full bg-[var(--text-muted)]/25 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  >
                    <X className="h-2.5 w-2.5" />
                  </button>
                )}
              </div>

              <div className="apple-segmented inline-flex">
                <button
                  type="button"
                  onClick={() => setViewMode("grid")}
                  title="2D 分子卡片网格"
                  className={cn(
                    "inline-flex h-6.5 items-center gap-1 rounded-[7px] px-2 text-[11px] font-medium transition-all",
                    viewMode === "grid"
                      ? "apple-segmented-active"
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
                    "inline-flex h-6.5 items-center gap-1 rounded-[7px] px-2 text-[11px] font-medium transition-all",
                    viewMode === "table"
                      ? "apple-segmented-active"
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
                className="inline-flex h-7.5 items-center gap-1 rounded-lg bg-[var(--bg-subtle)] px-2.5 text-[11px] font-medium text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] active:scale-95"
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
                      "rounded-full px-2.5 py-0.5 font-medium transition",
                      statusFilter === id
                        ? "bg-[var(--accent)] text-white shadow-2xs"
                        : "bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
                    )}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-1">
                <span className="text-[var(--text-muted)]">排序</span>
                <select
                  value={sortBy}
                  onChange={(e) => toggleSort(e.target.value as MoleculeSortKey)}
                  className="rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10px] font-medium text-[var(--text-primary)] outline-none"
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
                  className="inline-flex h-5.5 w-5.5 items-center justify-center rounded-md bg-[var(--bg-subtle)] text-[var(--text-secondary)] transition hover:text-[var(--text-primary)]"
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
            <div className="py-10 text-center text-xs text-[var(--text-muted)]">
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
                <div className="tabular-nums flex items-center justify-between pt-1 text-[11px] text-[var(--text-secondary)]">
                  <span>
                    第 {page + 1} / {totalPages} 页（共 {filtered.length} 个）
                  </span>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      disabled={page === 0}
                      onClick={() => setPage((p) => Math.max(0, p - 1))}
                      className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--bg-subtle)] transition hover:text-[var(--text-primary)] disabled:opacity-40"
                    >
                      <ChevronLeft className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      disabled={page + 1 >= totalPages}
                      onClick={() =>
                        setPage((p) => Math.min(totalPages - 1, p + 1))
                      }
                      className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--bg-subtle)] transition hover:text-[var(--text-primary)] disabled:opacity-40"
                    >
                      <ChevronRight className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              )}
            </>
          ) : (
            <div className="apple-card overflow-hidden rounded-2xl">
              <div className="max-h-[30rem] overflow-auto">
                <table className="tabular-nums w-full border-collapse text-left text-[11px]">
                  <thead className="apple-glass sticky top-0 z-10 text-[10px] text-[var(--text-secondary)]">
                    <tr>
                      <th className="border-b border-[var(--border-default)] px-2.5 py-2 font-medium">
                        分子 / SMILES
                      </th>
                      <th
                        onClick={() => toggleSort("mw")}
                        className="cursor-pointer border-b border-[var(--border-default)] px-2 py-2 text-right font-medium hover:text-[var(--accent)]"
                      >
                        MW
                      </th>
                      <th
                        onClick={() => toggleSort("logp")}
                        className="cursor-pointer border-b border-[var(--border-default)] px-2 py-2 text-right font-medium hover:text-[var(--accent)]"
                      >
                        LogP
                      </th>
                      <th
                        onClick={() => toggleSort("qed")}
                        className="cursor-pointer border-b border-[var(--border-default)] px-2 py-2 text-right font-medium hover:text-[var(--accent)]"
                      >
                        QED
                      </th>
                      <th className="border-b border-[var(--border-default)] px-2.5 py-2 font-medium">
                        状态
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-default)]">
                    {filtered.map((row) => (
                      <tr
                        key={row.key}
                        onClick={() => setInspected(row)}
                        className="cursor-pointer transition hover:bg-[var(--bg-subtle)]/55"
                      >
                        <td className="max-w-36 px-2.5 py-2">
                          <div className="truncate font-mono text-[10.5px] font-semibold text-[var(--text-primary)]">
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
                        <td className="px-2 py-2 text-right font-mono text-[10.5px]">
                          {row.mw === null ? "—" : row.mw.toFixed(1)}
                        </td>
                        <td className="px-2 py-2 text-right font-mono text-[10.5px]">
                          {row.logp === null ? "—" : row.logp.toFixed(2)}
                        </td>
                        <td className="px-2 py-2 text-right font-mono text-[10.5px]">
                          {row.qed === null ? "—" : row.qed.toFixed(3)}
                        </td>
                        <td className="px-2.5 py-2 text-[10px]">
                          {!row.valid ? (
                            <span className="rounded-full bg-[var(--danger-soft)] px-2 py-0.25 font-medium text-[var(--danger)]">
                              非法
                            </span>
                          ) : row.passesFilter === true ? (
                            <span className="rounded-full bg-[var(--chem-soft)] px-2 py-0.25 font-medium text-[var(--chem)]">
                              通过
                            </span>
                          ) : row.passesFilter === false ? (
                            <span className="rounded-full bg-[var(--warn-soft)] px-2 py-0.25 font-medium text-[var(--warn)]">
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
