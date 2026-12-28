import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  Copy,
  Loader2,
  Maximize2,
  X,
  XCircle,
} from "lucide-react";
import { useState } from "react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";
import type { WorkbenchMoleculeRow } from "../../lib/molecules.ts";

export function cleanRdkitSvg(svg: string): string {
  return svg.replace(/^<\?xml[^>]*\?>\s*/i, "");
}

interface MoleculeSvgCardProps {
  row: WorkbenchMoleculeRow;
  svg: string | null | undefined;
  svgLoading: boolean;
  hasDiffHighlight: boolean;
  onInspect: (row: WorkbenchMoleculeRow) => void;
}

export function MoleculeSvgCard({
  row,
  svg,
  svgLoading,
  hasDiffHighlight,
  onInspect,
}: MoleculeSvgCardProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async (e: React.MouseEvent) => {
    e.stopPropagation();
    await navigator.clipboard.writeText(row.smiles);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1500);
  };

  return (
    <div
      onClick={() => onInspect(row)}
      className={cn(
        "group cursor-pointer rounded-xl border bg-[var(--bg-surface)] p-2.5 transition hover:border-[var(--accent)] hover:shadow-xs",
        !row.valid
          ? "border-rose-500/35"
          : row.passesFilter === true
            ? "border-emerald-500/30"
            : "border-[var(--border-default)]",
      )}
    >
      <div className="mb-1.5 flex items-center justify-between gap-1.5">
        <div className="min-w-0">
          <div className="truncate font-mono text-[11px] font-semibold text-[var(--text-primary)]">
            {row.chemblId ?? row.ruleDescription ?? `分子 #${row.index + 1}`}
          </div>
          {row.ruleDescription && row.chemblId && (
            <div className="truncate text-[10px] text-[var(--text-muted)]">
              {row.ruleDescription}
            </div>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1">
          {!row.valid ? (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-rose-500/15 px-1.5 py-0.5 text-[10px] font-medium text-rose-700 dark:text-rose-300">
              <XCircle className="h-2.5 w-2.5" />
              非法
            </span>
          ) : row.passesFilter === true ? (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-700 dark:text-emerald-300">
              <CheckCircle2 className="h-2.5 w-2.5" />
              通过
            </span>
          ) : row.passesFilter === false ? (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-800 dark:text-amber-300">
              <AlertTriangle className="h-2.5 w-2.5" />
              未通过
            </span>
          ) : null}

          {hasDiffHighlight && (
            <span className="rounded-full bg-emerald-500/15 px-1.5 py-0.5 text-[9px] font-medium text-emerald-700 dark:text-emerald-300">
              差异高亮
            </span>
          )}
        </div>
      </div>

      {/* High-contrast white canvas for RDKit heteroatom legibility in both themes */}
      <div className="relative flex h-32 items-center justify-center overflow-hidden rounded-lg border border-slate-200/90 bg-white p-1">
        {!row.valid ? (
          <div className="px-2 text-center text-[11px] text-rose-600">
            RDKit 无法解析此 SMILES
          </div>
        ) : svgLoading && !svg ? (
          <Loader2 className="h-4 w-4 animate-spin text-slate-400" />
        ) : svg ? (
          <div
            className="h-full w-full [&_svg]:h-full [&_svg]:w-full"
            dangerouslySetInnerHTML={{ __html: cleanRdkitSvg(svg) }}
          />
        ) : (
          <span className="text-[11px] text-slate-400">暂无 2D 结构</span>
        )}
        <span className="pointer-events-none absolute right-1.5 top-1.5 rounded bg-slate-900/65 p-1 text-white opacity-0 transition group-hover:opacity-100">
          <Maximize2 className="h-3 w-3" />
        </span>
      </div>

      <div className="mt-2 flex items-center justify-between gap-1 rounded bg-[var(--bg-subtle)] px-1.5 py-1">
        <span
          title={row.smiles}
          className="truncate font-mono text-[10px] text-[var(--text-secondary)]"
        >
          {row.smiles}
        </span>
        <button
          type="button"
          onClick={(e) => void handleCopy(e)}
          title="复制 SMILES"
          className="shrink-0 rounded p-0.5 text-[var(--text-muted)] hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)]"
        >
          {copied ? (
            <Check className="h-3 w-3 text-emerald-600" />
          ) : (
            <Copy className="h-3 w-3" />
          )}
        </button>
      </div>

      {row.valid && (
        <div className="mt-2 grid grid-cols-3 gap-1 text-center text-[10px]">
          <div className="rounded bg-[var(--bg-canvas)] px-1 py-0.5">
            <span className="text-[var(--text-muted)]">MW </span>
            <strong className="font-mono text-[var(--text-primary)]">
              {row.mw === null ? "—" : row.mw.toFixed(0)}
            </strong>
          </div>
          <div className="rounded bg-[var(--bg-canvas)] px-1 py-0.5">
            <span className="text-[var(--text-muted)]">LogP </span>
            <strong className="font-mono text-[var(--text-primary)]">
              {row.logp === null ? "—" : row.logp.toFixed(2)}
            </strong>
          </div>
          <div className="rounded bg-[var(--bg-canvas)] px-1 py-0.5">
            <span className="text-[var(--text-muted)]">QED </span>
            <strong className="font-mono text-[var(--text-primary)]">
              {row.qed === null ? "—" : row.qed.toFixed(2)}
            </strong>
          </div>
        </div>
      )}

      {((row.lipinskiViolations && row.lipinskiViolations.length > 0) ||
        (row.painsAlerts && row.painsAlerts.length > 0)) && (
        <div className="mt-1.5 flex flex-wrap gap-1">
          {row.lipinskiViolations?.map((v) => (
            <span
              key={v}
              className="rounded bg-amber-500/15 px-1.5 py-0.25 font-mono text-[9px] font-medium text-amber-800 dark:text-amber-300"
            >
              违规:{v.toUpperCase()}
            </span>
          ))}
          {row.painsAlerts?.map((alert) => (
            <span
              key={alert}
              className="rounded bg-rose-500/15 px-1.5 py-0.25 text-[9px] font-medium text-rose-700 dark:text-rose-300"
            >
              PAINS:{alert}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

interface MoleculeInspectorModalProps {
  row: WorkbenchMoleculeRow;
  parentSmiles: string | null;
  onClose: () => void;
}

export function MoleculeInspectorModal({
  row,
  parentSmiles,
  onClose,
}: MoleculeInspectorModalProps) {
  const reference =
    parentSmiles !== null && parentSmiles !== row.smiles ? parentSmiles : null;

  const previewQuery = useQuery({
    queryKey: ["molecule-preview", row.smiles, reference],
    queryFn: () =>
      api.previewMolecule({
        smiles: row.smiles,
        reference_smiles: reference,
        width: 480,
        height: 300,
      }),
  });

  const data = previewQuery.data;
  const props = data?.properties;
  const screen = data?.screening;

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/55 p-4 backdrop-blur-[1px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-lg rounded-2xl border border-[var(--border-default)] bg-[var(--bg-surface)] shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-[var(--border-default)] px-4 py-3">
          <div className="min-w-0">
            <h3 className="truncate font-mono text-sm font-semibold text-[var(--text-primary)]">
              {row.chemblId ?? row.ruleDescription ?? `分子 #${row.index + 1}`}
            </h3>
            <p className="truncate font-mono text-[11px] text-[var(--text-muted)]">
              {row.smiles}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-3 p-4">
          <div className="flex h-64 items-center justify-center overflow-hidden rounded-xl border border-slate-200 bg-white p-2">
            {previewQuery.isLoading ? (
              <div className="flex items-center gap-2 text-xs text-slate-500">
                <Loader2 className="h-4 w-4 animate-spin" />
                正在调用 RDKit 渲染高清 2D 结构...
              </div>
            ) : data?.valid && data.svg ? (
              <div
                className="h-full w-full [&_svg]:h-full [&_svg]:w-full"
                dangerouslySetInnerHTML={{ __html: cleanRdkitSvg(data.svg) }}
              />
            ) : (
              <div className="text-xs text-rose-600">
                {data?.error ?? "无法渲染该分子结构"}
              </div>
            )}
          </div>

          {props && (
            <div className="grid grid-cols-3 gap-2 text-xs">
              <div className="rounded-lg bg-[var(--bg-subtle)] px-2.5 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  分子量 (MW)
                </div>
                <div className="font-mono font-semibold text-[var(--text-primary)]">
                  {props.mw.toFixed(2)} Da
                </div>
              </div>
              <div className="rounded-lg bg-[var(--bg-subtle)] px-2.5 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  Crippen LogP
                </div>
                <div className="font-mono font-semibold text-[var(--text-primary)]">
                  {props.logp.toFixed(3)}
                  {data?.delta_logp !== null && data?.delta_logp !== undefined && (
                    <span className="ml-1 text-[10px] text-emerald-600 dark:text-emerald-400">
                      ({data.delta_logp >= 0 ? "+" : ""}
                      {data.delta_logp.toFixed(2)})
                    </span>
                  )}
                </div>
              </div>
              <div className="rounded-lg bg-[var(--bg-subtle)] px-2.5 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  TPSA / QED
                </div>
                <div className="font-mono font-semibold text-[var(--text-primary)]">
                  {props.tpsa.toFixed(1)} Å² · {props.qed.toFixed(3)}
                </div>
              </div>
              <div className="rounded-lg bg-[var(--bg-subtle)] px-2.5 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  HBD / HBA
                </div>
                <div className="font-mono font-semibold text-[var(--text-primary)]">
                  {props.hbd} / {props.hba}
                </div>
              </div>
              <div className="col-span-2 rounded-lg bg-[var(--bg-subtle)] px-2.5 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  默认 Lipinski & PAINS 评估
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span
                    className={cn(
                      "font-medium",
                      screen?.passes_filter
                        ? "text-emerald-700 dark:text-emerald-300"
                        : "text-amber-700 dark:text-amber-300",
                    )}
                  >
                    {screen?.passes_filter ? "全部通过" : "存在违规或警示"}
                  </span>
                  {screen && screen.lipinski_violations.length > 0 && (
                    <span className="font-mono text-[10px] text-[var(--text-secondary)]">
                      Lipinski: {screen.lipinski_violations.join(", ")}
                    </span>
                  )}
                  {screen && screen.pains_alerts.length > 0 && (
                    <span className="text-[10px] text-rose-600 dark:text-rose-400">
                      PAINS: {screen.pains_alerts.join("、")}
                    </span>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
