import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileSearch,
  Info,
  Scale,
  ShieldAlert,
  X,
} from "lucide-react";
import { useMemo, useState } from "react";

import { cn } from "../../lib/cn.ts";
import {
  ATTRIBUTION_LABELS,
  buildForestPlotModel,
  DIMENSION_LABELS,
  DISCARD_REASON_LABELS,
  extractLiteratureExcerpts,
  findCitationProvenance,
  highlightQuoteNumbers,
  INDICATION_LABELS,
  partitionComparabilityPairs,
  PHASE_LABELS,
  SEVERITY_LABELS,
  SOURCE_TYPE_LABELS,
  type ToolExcerptMatch,
} from "../../lib/evidence.ts";
import type { LiveRunState } from "../../lib/streamReducer.ts";
import type {
  AEComparisonPayload,
  AEEvidenceItem,
  HistoryMessage,
} from "../../types/api.ts";
import { EvidenceForestPlot } from "./EvidenceForestPlot.tsx";

interface EvidenceTabProps {
  aeComparison: AEComparisonPayload | null;
  messages: HistoryMessage[];
  liveRun?: LiveRunState | null;
  selectedCitation: string | null;
  onClearCitation: () => void;
}

function HighlightedQuote({ record }: { record: AEEvidenceItem }) {
  const parts = highlightQuoteNumbers(record.quote, record);
  return (
    <blockquote className="rounded-xl border-l-2 border-[var(--accent)] bg-[var(--bg-subtle)] px-3 py-2 text-[11px] leading-relaxed text-[var(--text-secondary)]">
      “
      {parts.map((part, idx) =>
        part.highlighted ? (
          <mark
            key={idx}
            className="rounded-xs bg-[#FFD60A]/45 px-0.5 font-semibold text-[var(--text-primary)] dark:bg-[#FFD60A]/28 dark:text-[#FFE566]"
          >
            {part.text}
          </mark>
        ) : (
          <span key={idx}>{part.text}</span>
        ),
      )}
      ”
    </blockquote>
  );
}

function ExcerptCard({ excerpt }: { excerpt: ToolExcerptMatch }) {
  return (
    <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)]/70 p-2.5 text-[11px]">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="font-semibold text-[var(--text-primary)]">
            {excerpt.title ?? excerpt.id}
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px] text-[var(--text-muted)]">
            <span className="font-mono text-[var(--accent)]">
              {excerpt.citationKey}
            </span>
            <span>·</span>
            <span className="font-mono">{excerpt.toolName}</span>
            {excerpt.section && <span>· {excerpt.section}</span>}
            {excerpt.truncated && (
              <span className="rounded-full bg-[var(--warn-soft)] px-1.5 py-0.25 font-medium text-[var(--warn)]">
                摘录已截断
              </span>
            )}
          </div>
        </div>
        {excerpt.url && (
          <a
            href={excerpt.url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex shrink-0 items-center gap-0.5 text-[10px] font-medium text-[var(--accent)] hover:underline"
          >
            原文
            <ExternalLink className="h-2.5 w-2.5" />
          </a>
        )}
      </div>
      <p className="mt-1.5 max-h-40 overflow-y-auto whitespace-pre-wrap leading-relaxed text-[var(--text-secondary)]">
        {excerpt.text}
      </p>
    </div>
  );
}

export function EvidenceTab({
  aeComparison,
  messages,
  liveRun = null,
  selectedCitation,
  onClearCitation,
}: EvidenceTabProps) {
  const [selectedRecordId, setSelectedRecordId] = useState<string | null>(null);
  const [drugFilter, setDrugFilter] = useState<string>("all");
  const [inScopeOnly, setInScopeOnly] = useState(false);
  const [sourcesExpanded, setSourcesExpanded] = useState(false);
  const [secondaryPairsExpanded, setSecondaryPairsExpanded] = useState(false);

  const literatureExcerpts = useMemo(
    () => extractLiteratureExcerpts(messages, liveRun),
    [liveRun, messages],
  );

  const provenance = useMemo(
    () =>
      selectedCitation === null
        ? null
        : findCitationProvenance(selectedCitation, aeComparison, messages, liveRun),
    [aeComparison, liveRun, messages, selectedCitation],
  );

  const drugs = useMemo(
    () =>
      aeComparison === null
        ? []
        : Array.from(new Set(aeComparison.records.map((rec) => rec.drug))),
    [aeComparison],
  );

  const activeDrugFilter =
    drugFilter !== "all" && drugs.includes(drugFilter) ? drugFilter : "all";

  const matchingIds = useMemo(
    () => new Set(aeComparison?.matching_ids ?? []),
    [aeComparison],
  );

  const filteredRecords = useMemo(() => {
    if (aeComparison === null) {
      return [];
    }
    return aeComparison.records.filter((record) => {
      if (activeDrugFilter !== "all" && record.drug !== activeDrugFilter) {
        return false;
      }
      if (inScopeOnly && !matchingIds.has(record.evidence_id)) {
        return false;
      }
      return true;
    });
  }, [activeDrugFilter, aeComparison, inScopeOnly, matchingIds]);

  const forestModel = useMemo(
    () =>
      aeComparison === null
        ? null
        : buildForestPlotModel(aeComparison, filteredRecords),
    [aeComparison, filteredRecords],
  );

  const recordById = useMemo(
    () =>
      new Map(
        (aeComparison?.records ?? []).map((record) => [
          record.evidence_id,
          record,
        ]),
      ),
    [aeComparison],
  );

  const inspectedRecord =
    selectedRecordId !== null ? recordById.get(selectedRecordId) ?? null : null;

  const partitionedPairs = useMemo(
    () =>
      aeComparison === null
        ? {
            conflicts: [],
            primaryDifferences: [],
            secondaryDifferences: [],
            consistent: [],
          }
        : partitionComparabilityPairs(aeComparison),
    [aeComparison],
  );
  const conflictPairs = partitionedPairs.conflicts;
  const nonComparablePairs = [
    ...partitionedPairs.primaryDifferences,
    ...partitionedPairs.secondaryDifferences,
  ];
  const consistentPairs = partitionedPairs.consistent;
  const visiblePairs = [
    ...conflictPairs,
    ...partitionedPairs.primaryDifferences,
    ...(secondaryPairsExpanded ? partitionedPairs.secondaryDifferences : []),
    ...consistentPairs,
  ];

  return (
    <div className="space-y-3 px-3.5 pb-4 pt-1.5">
      {/* Citation provenance drawer triggered from chat pills */}
      {provenance !== null && (
        <div className="apple-card apple-pill-animate rounded-2xl p-3.5 text-xs ring-1 ring-[var(--accent)]/30">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 font-mono font-semibold text-[var(--accent)]">
              <FileSearch className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate">原文溯源 · {provenance.citationId}</span>
            </div>
            <button
              type="button"
              onClick={onClearCitation}
              className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-[var(--bg-subtle)] text-[var(--text-secondary)] transition hover:text-[var(--text-primary)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>

          {provenance.aeRecords.length > 0 && (
            <div className="mt-2.5 space-y-2">
              {provenance.aeRecords.map((rec) => (
                <div key={rec.evidence_id} className="space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-1 text-[11px] font-medium text-[var(--text-primary)]">
                    <span>
                      {rec.drug} · {rec.term ?? "汇总事件"} · {rec.arm}
                    </span>
                    <span className="tabular-nums font-mono text-[var(--accent)]">
                      {rec.affected !== null && rec.sample_size !== null
                        ? `${rec.affected}/${rec.sample_size} (${(rec.rate * 100).toFixed(1)}%)`
                        : `${(rec.rate * 100).toFixed(1)}%`}
                    </span>
                  </div>
                  <HighlightedQuote record={rec} />
                </div>
              ))}
            </div>
          )}

          {provenance.toolExcerpts.length > 0 && (
            <div className="mt-2.5 space-y-2">
              {provenance.toolExcerpts.map((excerpt) => (
                <ExcerptCard key={excerpt.id} excerpt={excerpt} />
              ))}
            </div>
          )}

          {provenance.aeRecords.length === 0 &&
            provenance.toolExcerpts.length === 0 && (
              <p className="mt-1.5 text-[11px] text-[var(--text-secondary)]">
                未在当前会话工具返回中检索到与 {provenance.citationId} 匹配的原文片段。
              </p>
            )}
        </div>
      )}

      {/* Selected row quote inspection drawer */}
      {inspectedRecord !== null && (
        <div className="apple-card apple-pill-animate rounded-2xl p-3.5 text-xs ring-1 ring-[var(--accent)]/25">
          <div className="flex items-start justify-between gap-2">
            <div>
              <div className="font-semibold text-[var(--text-primary)]">
                {inspectedRecord.drug} · {inspectedRecord.term ?? "汇总事件"}
              </div>
              <div className="mt-0.5 flex flex-wrap gap-1.5 text-[10px] text-[var(--text-muted)]">
                <span>{SOURCE_TYPE_LABELS[inspectedRecord.source_type]}</span>
                <span>·</span>
                <span className="font-mono text-[var(--accent)]">
                  {inspectedRecord.source_id}
                </span>
                {inspectedRecord.trial_name && (
                  <>
                    <span>·</span>
                    <span>{inspectedRecord.trial_name}</span>
                  </>
                )}
                {inspectedRecord.dose && (
                  <>
                    <span>·</span>
                    <span>{inspectedRecord.dose}</span>
                  </>
                )}
              </div>
            </div>
            <button
              type="button"
              onClick={() => setSelectedRecordId(null)}
              className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-[var(--bg-subtle)] text-[var(--text-muted)] transition hover:text-[var(--text-primary)]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="mt-2.5">
            <HighlightedQuote record={inspectedRecord} />
          </div>
        </div>
      )}

      {aeComparison === null ? (
        literatureExcerpts.length > 0 ? (
          <div className="space-y-2.5">
            <div className="flex items-center justify-between px-0.5">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]">
                <BookOpen className="h-3.5 w-3.5 text-[var(--accent)]" />
                <span>已检索来源摘录（{literatureExcerpts.length}）</span>
              </div>
              <span className="text-[10px] text-[var(--text-muted)]">
                非 AE 对比轮次
              </span>
            </div>
            <div className="space-y-2">
              {literatureExcerpts.map((excerpt) => (
                <ExcerptCard key={excerpt.id} excerpt={excerpt} />
              ))}
            </div>
          </div>
        ) : (
          <div className="px-3 py-14 text-center">
            <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--accent-soft)] text-[var(--accent)]">
              <BookOpen className="h-5 w-5" />
            </div>
            <p className="text-[13px] font-semibold text-[var(--text-primary)]">
              临床安全性证据溯源
            </p>
            <p className="mt-1.5 text-[11.5px] leading-relaxed text-[var(--text-muted)]">
              发起临床不良事件核查或文献检索后，这里将呈现跨源口径对比表、Wilson 95% 置信区间森林图与原始出处摘录。点击对话中的任意 PMID / NCT / set_id 胶囊也可在此核验原文。
            </p>
          </div>
        )
      ) : (
        <>
          {/* Summary Bento KPI strip */}
          <div className="tabular-nums grid grid-cols-4 gap-2 text-center">
            <div className="apple-card rounded-2xl px-2 py-2.5">
              <div className="text-[15px] font-semibold text-[var(--text-primary)]">
                {aeComparison.records.length}
              </div>
              <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                核实记录
              </div>
            </div>
            <div className="apple-card rounded-2xl px-2 py-2.5">
              <div className="text-[15px] font-semibold text-[var(--danger)]">
                {conflictPairs.length}
              </div>
              <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                区间冲突
              </div>
            </div>
            <div className="apple-card rounded-2xl px-2 py-2.5">
              <div className="text-[15px] font-semibold text-[var(--warn)]">
                {nonComparablePairs.length}
              </div>
              <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                口径不可比
              </div>
            </div>
            <div className="apple-card rounded-2xl px-2 py-2.5">
              <div className="text-[15px] font-semibold text-[var(--accent)]">
                {aeComparison.gaps.length}
              </div>
              <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
                证据缺口
              </div>
            </div>
          </div>

          {/* Non head-to-head regulatory notice */}
          {aeComparison.query.drugs.length >= 2 &&
            aeComparison.head_to_head_trials.length === 0 && (
              <div className="flex items-start gap-2 rounded-2xl border border-[var(--warn-vivid)]/30 bg-[var(--warn-soft)] px-3.5 py-2.5 text-[11px] leading-relaxed text-[var(--text-primary)]">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--warn)]" />
                <span>
                  已检索证据中 <strong>{aeComparison.query.drugs.join(" 与 ")}</strong>{" "}
                  缺乏头对头随机对照试验，以下跨试验不良事件数据仅作并列参考，不可直接外推相对风险优劣。
                </span>
              </div>
            )}

          {/* Filter controls */}
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
            <div className="flex flex-wrap items-center gap-1">
              <button
                type="button"
                onClick={() => setDrugFilter("all")}
                className={cn(
                  "rounded-full px-2.5 py-0.75 font-medium transition",
                  activeDrugFilter === "all"
                    ? "bg-[var(--accent)] text-white shadow-2xs"
                    : "bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
                )}
              >
                全部药物
              </button>
              {drugs.map((drug) => (
                <button
                  key={drug}
                  type="button"
                  onClick={() => setDrugFilter(drug)}
                  className={cn(
                    "rounded-full px-2.5 py-0.75 font-medium transition",
                    activeDrugFilter === drug
                      ? "bg-[var(--accent)] text-white shadow-2xs"
                      : "bg-[var(--bg-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]",
                  )}
                >
                  {drug}
                </button>
              ))}
            </div>

            <label className="inline-flex cursor-pointer items-center gap-1.5 text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={inScopeOnly}
                onChange={(e) => setInScopeOnly(e.target.checked)}
                className="rounded border-[var(--border-strong)] accent-[var(--accent)]"
              />
              <span>仅看符合查询口径</span>
            </label>
          </div>

          {/* Wilson 95% CI Forest Plot */}
          {forestModel !== null && (
            <EvidenceForestPlot
              model={forestModel}
              selectedRecordId={selectedRecordId}
              onSelectRecord={(id) =>
                setSelectedRecordId((prev) => (prev === id ? null : id))
              }
            />
          )}

          {/* Structured Cross-Source Comparison Matrix */}
          <div className="apple-card overflow-hidden rounded-2xl">
            <div className="border-b border-[var(--border-default)] bg-[var(--bg-subtle)]/65 px-3.5 py-2.5 text-xs font-semibold text-[var(--text-primary)]">
              跨源不良事件口径对比表（{filteredRecords.length} 条）
            </div>
            <div className="overflow-x-auto">
              <table className="tabular-nums w-full border-collapse text-left text-[11px]">
                <thead className="bg-[var(--bg-canvas)]/70 text-[10px] text-[var(--text-muted)]">
                  <tr>
                    <th className="border-b border-[var(--border-default)] px-2.5 py-2 font-medium">
                      药物 / 组别
                    </th>
                    <th className="border-b border-[var(--border-default)] px-2.5 py-2 font-medium">
                      来源 / 试验
                    </th>
                    <th className="border-b border-[var(--border-default)] px-2.5 py-2 font-medium">
                      口径与分期
                    </th>
                    <th className="border-b border-[var(--border-default)] px-2.5 py-2 text-right font-medium">
                      发生率 (95% CI)
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-default)]">
                  {filteredRecords.map((rec) => {
                    const inScope = matchingIds.has(rec.evidence_id);
                    const selected = selectedRecordId === rec.evidence_id;
                    return (
                      <tr
                        key={rec.evidence_id}
                        onClick={() =>
                          setSelectedRecordId((prev) =>
                            prev === rec.evidence_id ? null : rec.evidence_id,
                          )
                        }
                        className={cn(
                          "cursor-pointer transition",
                          selected
                            ? "bg-[var(--accent-soft)]"
                            : "hover:bg-[var(--bg-subtle)]/55",
                        )}
                      >
                        <td className="px-2.5 py-2 align-top">
                          <div className="font-semibold text-[var(--text-primary)]">
                            {rec.drug}
                          </div>
                          <div className="max-w-36 truncate text-[10px] text-[var(--text-muted)]">
                            {rec.arm}
                            {rec.dose ? ` · ${rec.dose}` : ""}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 align-top">
                          <div className="font-mono text-[10px] font-medium text-[var(--accent)]">
                            {rec.source_id}
                          </div>
                          <div className="text-[10px] text-[var(--text-muted)]">
                            {rec.trial_name ??
                              rec.trial_id ??
                              SOURCE_TYPE_LABELS[rec.source_type]}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 align-top">
                          <div className="flex flex-wrap gap-1">
                            <span
                              className={cn(
                                "rounded-full px-1.75 py-0.25 text-[10px] font-medium",
                                rec.severity === "serious"
                                  ? "bg-[var(--warn-soft)] text-[var(--warn)]"
                                  : "bg-[var(--accent-soft)] text-[var(--accent)]",
                              )}
                            >
                              {SEVERITY_LABELS[rec.severity]}
                            </span>
                            {rec.attribution && (
                              <span className="rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.25 text-[10px] text-[var(--text-secondary)]">
                                {ATTRIBUTION_LABELS[rec.attribution]}
                              </span>
                            )}
                            {rec.phase && (
                              <span className="rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.25 text-[10px] text-[var(--text-muted)]">
                                {PHASE_LABELS[rec.phase]}
                              </span>
                            )}
                            {rec.indication && (
                              <span className="rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.25 text-[10px] text-[var(--text-muted)]">
                                {INDICATION_LABELS[rec.indication]}
                              </span>
                            )}
                            {!inScope && (
                              <span className="rounded-md border border-[var(--border-strong)] px-1 text-[9px] text-[var(--text-muted)]">
                                口径外
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-2.5 py-2 text-right align-top font-mono">
                          <div className="font-semibold text-[var(--text-primary)]">
                            {(rec.rate * 100).toFixed(1)}%
                          </div>
                          {rec.affected !== null && rec.sample_size !== null && (
                            <div className="text-[10px] text-[var(--text-muted)]">
                              {rec.affected}/{rec.sample_size}
                            </div>
                          )}
                          {rec.interval_95 && (
                            <div className="text-[9px] text-[var(--text-muted)]">
                              [{(rec.interval_95[0] * 100).toFixed(1)}–
                              {(rec.interval_95[1] * 100).toFixed(1)}%]
                            </div>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Pairwise comparability findings */}
          {aeComparison.pairs.length > 0 && (
            <div className="space-y-2">
              <div className="flex items-center gap-1.5 px-0.5 text-xs font-semibold text-[var(--text-primary)]">
                <Scale className="h-3.5 w-3.5 text-[var(--accent)]" />
                <span className="tabular-nums">
                  成对可比性核查（冲突 {conflictPairs.length} · 口径差异{" "}
                  {nonComparablePairs.length} · 一致 {consistentPairs.length}）
                </span>
              </div>

              {visiblePairs.map((pair, idx) => {
                const left = recordById.get(pair.left_id);
                const right = recordById.get(pair.right_id);
                if (!left || !right) {
                  return null;
                }
                const isConflict = pair.verdict === "conflict";
                const isConsistent = pair.verdict === "consistent";

                return (
                  <div
                    key={`${pair.left_id}-${pair.right_id}-${idx}`}
                    className={cn(
                      "rounded-2xl border p-3 text-[11px]",
                      isConflict
                        ? "border-[var(--danger-vivid)]/30 bg-[var(--danger-soft)]"
                        : isConsistent
                          ? "border-[var(--chem-vivid)]/25 bg-[var(--chem-soft)]"
                          : "apple-card",
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 font-semibold text-[var(--text-primary)]">
                        {isConflict ? (
                          <ShieldAlert className="h-3.5 w-3.5 text-[var(--danger-vivid)]" />
                        ) : isConsistent ? (
                          <CheckCircle2 className="h-3.5 w-3.5 text-[var(--chem-vivid)]" />
                        ) : (
                          <AlertTriangle className="h-3.5 w-3.5 text-[var(--warn-vivid)]" />
                        )}
                        <span>
                          {pair.drug} · {pair.term_key ?? "汇总"}
                        </span>
                      </div>
                      <span
                        className={cn(
                          "rounded-full px-2 py-0.25 text-[10px] font-medium",
                          isConflict
                            ? "bg-[var(--danger-vivid)] text-white"
                            : isConsistent
                              ? "bg-[var(--chem)] text-white"
                              : "bg-[var(--warn-soft)] text-[var(--warn)]",
                        )}
                      >
                        {isConflict
                          ? "同口径区间冲突"
                          : isConsistent
                            ? "同口径一致"
                            : "口径不可比"}
                      </span>
                    </div>

                    <div className="tabular-nums mt-1 font-mono text-[10px] text-[var(--text-secondary)]">
                      {left.source_id} ({(left.rate * 100).toFixed(1)}%) vs{" "}
                      {right.source_id} ({(right.rate * 100).toFixed(1)}%)
                    </div>

                    {pair.reasons.length > 0 && (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {pair.reasons.map((dim) => (
                          <span
                            key={dim}
                            className="rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10px] text-[var(--text-secondary)]"
                          >
                            差异：{DIMENSION_LABELS[dim]}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}

              {partitionedPairs.secondaryDifferences.length > 0 && (
                <button
                  type="button"
                  onClick={() => setSecondaryPairsExpanded((v) => !v)}
                  className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-dashed border-[var(--border-strong)] bg-[var(--bg-surface)]/65 px-3 py-2 text-[11px] font-medium text-[var(--text-secondary)] transition hover:border-[var(--accent)]/40 hover:text-[var(--text-primary)]"
                >
                  {secondaryPairsExpanded ? (
                    <>
                      <ChevronDown className="h-3.5 w-3.5" />
                      <span>
                        收起其余 {partitionedPairs.secondaryDifferences.length}{" "}
                        对跨试验或口径外配对
                      </span>
                    </>
                  ) : (
                    <>
                      <ChevronRight className="h-3.5 w-3.5" />
                      <span>
                        展开其余 {partitionedPairs.secondaryDifferences.length}{" "}
                        对跨试验或口径外配对
                      </span>
                    </>
                  )}
                </button>
              )}
            </div>
          )}

          {/* Evidence gaps, truncated tables, and discarded extractions */}
          {(aeComparison.gaps.length > 0 ||
            aeComparison.incomplete_trial_tables.length > 0 ||
            aeComparison.discarded.length > 0) && (
            <div className="apple-card space-y-2.5 rounded-2xl p-3.5 text-[11px]">
              {aeComparison.gaps.length > 0 && (
                <div>
                  <div className="font-semibold text-[var(--text-primary)]">
                    证据缺口 ({aeComparison.gaps.length})
                  </div>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[var(--text-secondary)]">
                    {aeComparison.gaps.map((gap, i) => (
                      <li key={`${gap.drug}-${gap.term_key ?? "all"}-${i}`}>
                        缺少 {gap.drug} {gap.term_key ?? "汇总"} 的同口径证据
                        {gap.near_misses.length > 0 &&
                          `（含 ${gap.near_misses.length} 条口径接近记录）`}
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {aeComparison.incomplete_trial_tables.length > 0 && (
                <div>
                  <div className="font-semibold text-[var(--warn)]">
                    登记表截断待核实 ({aeComparison.incomplete_trial_tables.length})
                  </div>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[var(--text-secondary)]">
                    {aeComparison.incomplete_trial_tables.map((tbl) => (
                      <li key={`${tbl.nct_id}-${tbl.category}-${tbl.term}`}>
                        {tbl.nct_id} · {tbl.term}（返回 {tbl.returned_count}/
                        {tbl.matched_count}）
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {aeComparison.discarded.length > 0 && (
                <div>
                  <div className="font-semibold text-[var(--text-secondary)]">
                    已拦截未核实抽取 ({aeComparison.discarded.length})
                  </div>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[10px] text-[var(--text-muted)]">
                    {aeComparison.discarded.map((item, i) => (
                      <li key={`${item.source_id}-${i}`}>
                        <span className="font-mono">{item.source_id}</span> ·{" "}
                        {DISCARD_REASON_LABELS[item.reason]}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}

          {literatureExcerpts.length > 0 && (
            <div className="apple-card overflow-hidden rounded-2xl">
              <button
                type="button"
                onClick={() => setSourcesExpanded((v) => !v)}
                className="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left text-xs font-semibold text-[var(--text-primary)] transition hover:bg-[var(--bg-subtle)]/60"
              >
                <span className="inline-flex items-center gap-1.5">
                  <FileSearch className="h-3.5 w-3.5 text-[var(--accent)]" />
                  原始文献 / 试验 / 说明书来源（{literatureExcerpts.length}）
                </span>
                {sourcesExpanded ? (
                  <ChevronDown className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                ) : (
                  <ChevronRight className="h-3.5 w-3.5 text-[var(--text-muted)]" />
                )}
              </button>
              {sourcesExpanded && (
                <div className="space-y-2 border-t border-[var(--border-default)] p-3">
                  {literatureExcerpts.map((excerpt) => (
                    <ExcerptCard key={excerpt.id} excerpt={excerpt} />
                  ))}
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}
