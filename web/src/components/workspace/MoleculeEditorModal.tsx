import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  Loader2,
  RotateCcw,
  Sparkles,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";
import type { LipinskiThresholds, MoleculeProperties } from "../../types/api.ts";
import { cleanRdkitSvg } from "./MoleculeSvgCard.tsx";
import { PropertyRadarChart } from "./PropertyRadarChart.tsx";

interface MoleculeEditorModalProps {
  title: string;
  initialSmiles: string;
  originalSmiles: string;
  parent: MoleculeProperties;
  thresholds: LipinskiThresholds;
  onClose: () => void;
  onApply: (nextSmiles: string) => void;
}

export function MoleculeEditorModal({
  title,
  initialSmiles,
  originalSmiles,
  parent,
  thresholds,
  onClose,
  onApply,
}: MoleculeEditorModalProps) {
  const [draftSmiles, setDraftSmiles] = useState(initialSmiles);
  const [debouncedSmiles, setDebouncedSmiles] = useState(initialSmiles);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSmiles(draftSmiles.trim());
    }, 250);
    return () => window.clearTimeout(timer);
  }, [draftSmiles]);

  const parentSvgQuery = useQuery({
    queryKey: ["molecule-preview-parent", parent.smiles],
    queryFn: () =>
      api.previewMolecule({
        smiles: parent.smiles,
        thresholds,
        width: 340,
        height: 220,
      }),
    staleTime: 10 * 60 * 1000,
  });

  const previewQuery = useQuery({
    queryKey: [
      "molecule-preview-edit",
      debouncedSmiles,
      parent.smiles,
      thresholds,
    ],
    queryFn: () =>
      api.previewMolecule({
        smiles: debouncedSmiles,
        reference_smiles: parent.smiles,
        thresholds,
        width: 340,
        height: 220,
      }),
    enabled: debouncedSmiles.length > 0,
  });

  const preview = previewQuery.data;
  const isValid = Boolean(preview?.valid && preview.properties !== null);

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/55 p-4 backdrop-blur-[1px]"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[92vh] w-full max-w-3xl flex-col overflow-hidden rounded-2xl border border-[var(--border-default)] bg-[var(--bg-surface)] shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-[var(--border-default)] px-4 py-3">
          <div>
            <h3 className="text-sm font-semibold text-[var(--text-primary)]">
              实时分子结构改造与 RDKit 预检 · {title}
            </h3>
            <p className="text-[11px] text-[var(--text-muted)]">
              编辑 SMILES 后 250ms 自动对齐母核坐标系、高亮变动官能团并按当前阈值重算类药性
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
          {/* Side-by-side 2D structures */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)]/70 p-2.5">
              <div className="mb-1.5 flex items-center justify-between text-[11px]">
                <span className="font-semibold text-[var(--text-primary)]">
                  母核基准结构
                </span>
                <span className="font-mono text-[10px] text-[var(--text-muted)]">
                  LogP {parent.logp.toFixed(3)} · MW {parent.mw.toFixed(1)}
                </span>
              </div>
              <div className="flex h-44 items-center justify-center overflow-hidden rounded-lg border border-slate-200 bg-white p-1.5">
                {parentSvgQuery.data?.svg ? (
                  <div
                    className="h-full w-full [&_svg]:h-full [&_svg]:w-full"
                    dangerouslySetInnerHTML={{
                      __html: cleanRdkitSvg(parentSvgQuery.data.svg),
                    }}
                  />
                ) : (
                  <Loader2 className="h-4 w-4 animate-spin text-slate-400" />
                )}
              </div>
            </div>

            <div className="rounded-xl border border-emerald-500/35 bg-[var(--bg-canvas)]/70 p-2.5">
              <div className="mb-1.5 flex items-center justify-between text-[11px]">
                <span className="inline-flex items-center gap-1 font-semibold text-[var(--text-primary)]">
                  <Sparkles className="h-3.5 w-3.5 text-emerald-600" />
                  编辑后结构（差异位点高亮）
                </span>
                {preview?.delta_logp !== null &&
                  preview?.delta_logp !== undefined && (
                    <span
                      className={cn(
                        "rounded-full px-1.5 py-0.25 font-mono text-[10px] font-semibold",
                        preview.delta_logp < 0
                          ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                          : "bg-amber-500/15 text-amber-800 dark:text-amber-300",
                      )}
                    >
                      ΔLogP {preview.delta_logp >= 0 ? "+" : ""}
                      {preview.delta_logp.toFixed(3)}
                    </span>
                  )}
              </div>
              <div className="flex h-44 items-center justify-center overflow-hidden rounded-lg border border-slate-200 bg-white p-1.5">
                {previewQuery.isFetching ? (
                  <Loader2 className="h-4 w-4 animate-spin text-indigo-500" />
                ) : preview?.valid && preview.svg ? (
                  <div
                    className="h-full w-full [&_svg]:h-full [&_svg]:w-full"
                    dangerouslySetInnerHTML={{
                      __html: cleanRdkitSvg(preview.svg),
                    }}
                  />
                ) : (
                  <div className="px-3 text-center text-xs text-rose-600">
                    {debouncedSmiles.length === 0
                      ? "请输入 SMILES"
                      : (preview?.error ?? "非法 SMILES，请修正价态或环闭合")}
                  </div>
                )}
              </div>
            </div>
          </div>

          {/* SMILES input + quick reset */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-medium text-[var(--text-secondary)]">
                编辑 SMILES 字符串
              </label>
              <div className="flex items-center gap-1.5 text-[11px]">
                <button
                  type="button"
                  onClick={() => setDraftSmiles(originalSmiles)}
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--border-default)] px-2 py-0.5 text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
                >
                  <RotateCcw className="h-3 w-3" />
                  恢复原候选
                </button>
                <button
                  type="button"
                  onClick={() => setDraftSmiles(parent.smiles)}
                  className="inline-flex items-center gap-1 rounded-md border border-[var(--border-default)] px-2 py-0.5 text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
                >
                  重置为母核
                </button>
                {preview?.valid &&
                  preview.canonical_smiles &&
                  preview.canonical_smiles !== draftSmiles.trim() && (
                    <button
                      type="button"
                      onClick={() =>
                        setDraftSmiles(preview.canonical_smiles as string)
                      }
                      className="rounded-md bg-[var(--accent-soft)] px-2 py-0.5 font-medium text-[var(--accent)]"
                    >
                      转为规范 SMILES
                    </button>
                  )}
              </div>
            </div>

            <input
              type="text"
              value={draftSmiles}
              onChange={(e) => setDraftSmiles(e.target.value)}
              spellCheck={false}
              className={cn(
                "h-10 w-full rounded-xl border bg-[var(--bg-canvas)] px-3 font-mono text-xs text-[var(--text-primary)] outline-none",
                preview && !preview.valid
                  ? "border-rose-500 focus:border-rose-600"
                  : "border-[var(--border-strong)] focus:border-[var(--accent)]",
              )}
            />

            {preview && (
              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                {preview.valid ? (
                  <span className="inline-flex items-center gap-1 font-medium text-emerald-700 dark:text-emerald-300">
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    RDKit 化学校验通过
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1 font-medium text-rose-600 dark:text-rose-400">
                    <AlertTriangle className="h-3.5 w-3.5" />
                    {preview.error}
                  </span>
                )}
                {preview.screening && (
                  <>
                    <span className="text-[var(--text-muted)]">·</span>
                    <span
                      className={
                        preview.screening.passes_filter
                          ? "text-emerald-700 dark:text-emerald-300"
                          : "text-amber-700 dark:text-amber-300"
                      }
                    >
                      {preview.screening.passes_filter
                        ? "满足当前 Lipinski 与 PAINS 条件"
                        : `未完全通过（Lipinski 违规：${
                            preview.screening.lipinski_violations.join(", ") || "无"
                          }；PAINS：${
                            preview.screening.pains_alerts.join("、") || "无"
                          }）`}
                    </span>
                  </>
                )}
              </div>
            )}
          </div>

          {preview?.valid && preview.properties && (
            <PropertyRadarChart
              parent={parent}
              target={preview.properties}
              targetLabel="当前编辑结构"
              thresholds={thresholds}
            />
          )}
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-[var(--border-default)] px-4 py-3">
          <button
            type="button"
            onClick={onClose}
            className="h-8.5 rounded-lg border border-[var(--border-default)] px-3.5 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
          >
            取消
          </button>
          <button
            type="button"
            disabled={!isValid}
            onClick={() => {
              const finalSmiles = draftSmiles.trim();
              if (finalSmiles) {
                onApply(finalSmiles);
              }
            }}
            className="h-8.5 rounded-lg bg-emerald-600 px-4 text-xs font-medium text-white transition hover:bg-emerald-700 disabled:cursor-not-allowed disabled:opacity-45"
          >
            应用此 SMILES 到审批清单
          </button>
        </div>
      </div>
    </div>
  );
}
