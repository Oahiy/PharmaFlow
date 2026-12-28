import { cn } from "../../lib/cn.ts";
import {
  ATTRIBUTION_LABELS,
  SEVERITY_LABELS,
  type ForestPlotModel,
} from "../../lib/evidence.ts";

interface EvidenceForestPlotProps {
  model: ForestPlotModel;
  selectedRecordId: string | null;
  onSelectRecord: (evidenceId: string) => void;
}

const DRUG_PALETTE = [
  { fill: "#0071E3", stroke: "#0071E3", badge: "bg-[#0071E3]" },
  { fill: "#28CD41", stroke: "#248A3D", badge: "bg-[#28CD41]" },
  { fill: "#FF9F0A", stroke: "#C93400", badge: "bg-[#FF9F0A]" },
  { fill: "#AF52DE", stroke: "#8944AB", badge: "bg-[#AF52DE]" },
];

export function EvidenceForestPlot({
  model,
  selectedRecordId,
  onSelectRecord,
}: EvidenceForestPlotProps) {
  if (model.rows.length === 0) {
    return null;
  }

  return (
    <div className="apple-card rounded-2xl p-3.5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <div className="text-xs font-semibold text-[var(--text-primary)]">
            发生率与 Wilson 95% 置信区间森林图
          </div>
          <div className="mt-0.5 text-[10px] text-[var(--text-muted)]">
            点击数据行展开原文逐字引句核验；虚线代表超出查询口径
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5 text-[10px] text-[var(--text-secondary)]">
          {model.drugs.map((drug, idx) => {
            const color = DRUG_PALETTE[idx % DRUG_PALETTE.length];
            return (
              <span key={drug} className="inline-flex items-center gap-1">
                <span className={cn("h-2 w-2 rounded-full", color.badge)} />
                <span className="font-medium">{drug}</span>
              </span>
            );
          })}
          <span className="inline-flex items-center gap-1 text-[var(--danger)]">
            <span className="h-2 w-2 rounded-full bg-[#FF3B30]" />
            区间冲突
          </span>
        </div>
      </div>

      {/* Axis ticks header */}
      <div className="tabular-nums mb-1 grid grid-cols-[minmax(0,1.25fr)_minmax(0,1.4fr)_56px] items-center gap-2 px-1.5 text-[10px] text-[var(--text-muted)]">
        <span>药物 / 来源 / 口径</span>
        <div className="relative h-4">
          {model.ticks.map((tick) => {
            const leftPct = (tick / model.axisMaxPercent) * 100;
            return (
              <span
                key={tick}
                style={{ left: `${leftPct}%` }}
                className="absolute -translate-x-1/2 font-mono text-[9px]"
              >
                {tick}%
              </span>
            );
          })}
        </div>
        <span className="text-right">发生率</span>
      </div>

      <div className="space-y-1">
        {model.rows.map((row) => {
          const { record } = row;
          const active = selectedRecordId === record.evidence_id;
          const palette = row.hasConflict
            ? { fill: "#FF3B30", stroke: "#D70015" }
            : DRUG_PALETTE[row.drugIndex % DRUG_PALETTE.length];
          const xDot = Math.min(
            100,
            Math.max(0, (row.ratePercent / model.axisMaxPercent) * 100),
          );
          const xLow =
            row.ciLowerPercent === null
              ? null
              : Math.min(
                  100,
                  Math.max(0, (row.ciLowerPercent / model.axisMaxPercent) * 100),
                );
          const xHigh =
            row.ciUpperPercent === null
              ? null
              : Math.min(
                  100,
                  Math.max(0, (row.ciUpperPercent / model.axisMaxPercent) * 100),
                );

          return (
            <button
              key={record.evidence_id}
              type="button"
              onClick={() => onSelectRecord(record.evidence_id)}
              title={`${record.drug} · ${record.source_id} · ${record.arm}：${row.ratePercent.toFixed(1)}%${
                row.ciLowerPercent !== null && row.ciUpperPercent !== null
                  ? ` (95% CI ${row.ciLowerPercent.toFixed(1)}%–${row.ciUpperPercent.toFixed(1)}%)`
                  : ""
              }`}
              className={cn(
                "grid w-full grid-cols-[minmax(0,1.25fr)_minmax(0,1.4fr)_56px] items-center gap-2 rounded-xl border px-2 py-1.5 text-left transition",
                active
                  ? "border-[var(--accent)]/45 bg-[var(--accent-soft)]"
                  : row.hasConflict
                    ? "border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] hover:border-[var(--danger-vivid)]/50"
                    : "border-transparent hover:bg-[var(--bg-subtle)]",
              )}
            >
              <div className="min-w-0">
                <div className="flex items-center gap-1 truncate text-[11px] font-medium text-[var(--text-primary)]">
                  <span className="tabular-nums font-mono text-[10px] text-[var(--text-muted)]">
                    #{row.rowNumber}
                  </span>
                  <span className="truncate">{record.drug}</span>
                  <span className="truncate font-mono text-[10px] text-[var(--accent)]">
                    {record.source_id}
                  </span>
                </div>
                <div className="truncate text-[10px] text-[var(--text-muted)]">
                  {record.term ?? "汇总"} · {SEVERITY_LABELS[record.severity]}
                  {record.attribution
                    ? `/${ATTRIBUTION_LABELS[record.attribution]}`
                    : ""}
                </div>
              </div>

              <div className="relative h-6 w-full">
                <svg
                  viewBox="0 0 100 24"
                  preserveAspectRatio="none"
                  className="h-full w-full overflow-visible"
                >
                  {model.ticks.map((tick) => {
                    const tx = (tick / model.axisMaxPercent) * 100;
                    return (
                      <line
                        key={tick}
                        x1={tx}
                        x2={tx}
                        y1={2}
                        y2={22}
                        stroke="currentColor"
                        strokeWidth={0.4}
                        className="text-[var(--border-strong)] opacity-55"
                      />
                    );
                  })}

                  {xLow !== null && xHigh !== null && (
                    <>
                      <line
                        x1={xLow}
                        x2={xHigh}
                        y1={12}
                        y2={12}
                        stroke={palette.stroke}
                        strokeWidth={2}
                        strokeDasharray={row.inScope ? undefined : "2.5 1.5"}
                        opacity={row.inScope ? 0.92 : 0.45}
                      />
                      <line
                        x1={xLow}
                        x2={xLow}
                        y1={8}
                        y2={16}
                        stroke={palette.stroke}
                        strokeWidth={1.2}
                        opacity={row.inScope ? 0.92 : 0.45}
                      />
                      <line
                        x1={xHigh}
                        x2={xHigh}
                        y1={8}
                        y2={16}
                        stroke={palette.stroke}
                        strokeWidth={1.2}
                        opacity={row.inScope ? 0.92 : 0.45}
                      />
                    </>
                  )}
                </svg>
                <span
                  style={{
                    left: `${xDot}%`,
                    backgroundColor: palette.fill,
                  }}
                  className={cn(
                    "pointer-events-none absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-[var(--bg-surface)]",
                    !row.inScope && "opacity-55",
                  )}
                />
              </div>

              <div className="tabular-nums text-right font-mono text-[11px] font-semibold text-[var(--text-primary)]">
                {row.ratePercent.toFixed(1)}%
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
}
