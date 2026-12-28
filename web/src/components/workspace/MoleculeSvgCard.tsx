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
import { useEffect, useState } from "react";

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
        "apple-card-interactive group cursor-pointer rounded-2xl p-3",
        !row.valid && "ring-1 ring-[var(--danger-vivid)]/35",
      )}
    >
      <div className="mb-2 flex items-center justify-between gap-1.5">
        <div className="min-w-0">
          <div className="truncate font-mono text-[11.5px] font-semibold text-[var(--text-primary)]">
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
            <span className="inline-flex items-center gap-0.5 rounded-full bg-[var(--danger-soft)] px-2 py-0.5 text-[10px] font-medium text-[var(--danger)]">
              <XCircle className="h-2.5 w-2.5" />
              非法
            </span>
          ) : row.passesFilter === true ? (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-[var(--chem-soft)] px-2 py-0.5 text-[10px] font-medium text-[var(--chem)]">
              <CheckCircle2 className="h-2.5 w-2.5" />
              通过
            </span>
          ) : row.passesFilter === false ? (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-[var(--warn-soft)] px-2 py-0.5 text-[10px] font-medium text-[var(--warn)]">
              <AlertTriangle className="h-2.5 w-2.5" />
              未通过
            </span>
          ) : null}

          {hasDiffHighlight && (
            <span className="rounded-full bg-[var(--chem-soft)] px-1.5 py-0.5 text-[9px] font-medium text-[var(--chem)]">
              差异高亮
            </span>
          )}
        </div>
      </div>

      {/* High-contrast white canvas for RDKit heteroatom legibility in both themes */}
      <div className="relative flex h-32 items-center justify-center overflow-hidden rounded-xl border border-black/[0.06] bg-white p-1.5">
        {!row.valid ? (
          <div className="px-2 text-center text-[11px] text-[#D70015]">
            RDKit 无法解析此 SMILES
          </div>
        ) : svgLoading && !svg ? (
          <Loader2 className="h-4 w-4 animate-spin text-[#86868B]" />
        ) : svg ? (
          <div
            className="h-full w-full [&_svg]:h-full [&_svg]:w-full"
            dangerouslySetInnerHTML={{ __html: cleanRdkitSvg(svg) }}
          />
        ) : (
          <span className="text-[11px] text-[#86868B]">暂无 2D 结构</span>
        )}
        <span className="pointer-events-none absolute right-2 top-2 rounded-full bg-black/60 p-1.25 text-white opacity-0 backdrop-blur-xs transition group-hover:opacity-100">
          <Maximize2 className="h-3 w-3" />
        </span>
      </div>

      <div className="mt-2 flex items-center justify-between gap-1 rounded-lg bg-[var(--bg-subtle)] px-2 py-1">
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
          className="shrink-0 rounded-md p-0.5 text-[var(--text-muted)] transition hover:bg-[var(--bg-surface)] hover:text-[var(--text-primary)]"
        >
          {copied ? (
            <Check className="h-3 w-3 text-[var(--chem-vivid)]" />
          ) : (
            <Copy className="h-3 w-3" />
          )}
        </button>
      </div>

      {row.valid && (
        <div className="tabular-nums mt-2 grid grid-cols-3 gap-1 text-center text-[10px]">
          <div className="rounded-lg bg-[var(--bg-subtle)]/75 px-1 py-0.75">
            <span className="text-[var(--text-muted)]">MW </span>
            <strong className="font-mono text-[var(--text-primary)]">
              {row.mw === null ? "—" : row.mw.toFixed(0)}
            </strong>
          </div>
          <div className="rounded-lg bg-[var(--bg-subtle)]/75 px-1 py-0.75">
            <span className="text-[var(--text-muted)]">LogP </span>
            <strong className="font-mono text-[var(--text-primary)]">
              {row.logp === null ? "—" : row.logp.toFixed(2)}
            </strong>
          </div>
          <div className="rounded-lg bg-[var(--bg-subtle)]/75 px-1 py-0.75">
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
              className="rounded-full bg-[var(--warn-soft)] px-2 py-0.25 font-mono text-[9px] font-medium text-[var(--warn)]"
            >
              违规:{v.toUpperCase()}
            </span>
          ))}
          {row.painsAlerts?.map((alert) => (
            <span
              key={alert}
              className="rounded-full bg-[var(--danger-soft)] px-2 py-0.25 text-[9px] font-medium text-[var(--danger)]"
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

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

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
      className="apple-backdrop-animate fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-sm"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="apple-sheet-animate w-full max-w-lg overflow-hidden rounded-3xl border border-[var(--border-strong)] bg-[var(--bg-surface)] shadow-[var(--shadow-floating)]"
      >
        <div className="apple-glass flex items-center justify-between border-b border-[var(--border-default)] px-5 py-3.5">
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
            className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-[var(--bg-subtle)] text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] active:scale-95"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        <div className="space-y-3.5 p-5">
          <div className="flex h-64 items-center justify-center overflow-hidden rounded-2xl border border-black/[0.07] bg-white p-2.5">
            {previewQuery.isLoading ? (
              <div className="flex items-center gap-2 text-xs text-[#86868B]">
                <Loader2 className="h-4 w-4 animate-spin" />
                正在调用 RDKit 渲染高清 2D 结构...
              </div>
            ) : data?.valid && data.svg ? (
              <div
                className="h-full w-full [&_svg]:h-full [&_svg]:w-full"
                dangerouslySetInnerHTML={{ __html: cleanRdkitSvg(data.svg) }}
              />
            ) : (
              <div className="text-xs text-[#D70015]">
                {data?.error ?? "无法渲染该分子结构"}
              </div>
            )}
          </div>

          {props && (
            <div className="tabular-nums grid grid-cols-3 gap-2 text-xs">
              <div className="rounded-xl bg-[var(--bg-subtle)] px-3 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  分子量 (MW)
                </div>
                <div className="mt-0.5 font-mono font-semibold text-[var(--text-primary)]">
                  {props.mw.toFixed(2)} Da
                </div>
              </div>
              <div className="rounded-xl bg-[var(--bg-subtle)] px-3 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  Crippen LogP
                </div>
                <div className="mt-0.5 font-mono font-semibold text-[var(--text-primary)]">
                  {props.logp.toFixed(3)}
                  {data?.delta_logp !== null &&
                    data?.delta_logp !== undefined && (
                      <span className="ml-1 text-[10px] text-[var(--chem)]">
                        ({data.delta_logp >= 0 ? "+" : ""}
                        {data.delta_logp.toFixed(2)})
                      </span>
                    )}
                </div>
              </div>
              <div className="rounded-xl bg-[var(--bg-subtle)] px-3 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  TPSA / QED
                </div>
                <div className="mt-0.5 font-mono font-semibold text-[var(--text-primary)]">
                  {props.tpsa.toFixed(1)} Å² · {props.qed.toFixed(3)}
                </div>
              </div>
              <div className="rounded-xl bg-[var(--bg-subtle)] px-3 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  HBD / HBA
                </div>
                <div className="mt-0.5 font-mono font-semibold text-[var(--text-primary)]">
                  {props.hbd} / {props.hba}
                </div>
              </div>
              <div className="col-span-2 rounded-xl bg-[var(--bg-subtle)] px-3 py-2">
                <div className="text-[10px] text-[var(--text-muted)]">
                  默认 Lipinski & PAINS 评估
                </div>
                <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px]">
                  <span
                    className={cn(
                      "font-semibold",
                      screen?.passes_filter
                        ? "text-[var(--chem)]"
                        : "text-[var(--warn)]",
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
                    <span className="text-[10px] text-[var(--danger)]">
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
