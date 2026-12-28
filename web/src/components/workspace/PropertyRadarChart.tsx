import { useMemo } from "react";

import {
  buildPropertyRadar,
  pointsToPolygon,
} from "../../lib/approval.ts";
import type { LipinskiThresholds, MoleculeProperties } from "../../types/api.ts";

interface PropertyRadarChartProps {
  parent: MoleculeProperties;
  target: MoleculeProperties;
  targetLabel: string;
  thresholds: LipinskiThresholds;
}

export function PropertyRadarChart({
  parent,
  target,
  targetLabel,
  thresholds,
}: PropertyRadarChartProps) {
  const cx = 140;
  const cy = 112;
  const radius = 74;

  const model = useMemo(
    () => buildPropertyRadar(parent, target, thresholds, { cx, cy, radius }),
    [parent, target, thresholds],
  );

  const rings = [0.25, 0.5, 0.75, 1];

  return (
    <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-canvas)]/70 p-3">
      <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-semibold text-[var(--text-primary)]">
          6 维理化性质对比雷达图
        </span>
        <div className="flex items-center gap-3 text-[10px] text-[var(--text-secondary)]">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full border border-slate-500 bg-slate-400/40" />
            母核
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-emerald-500" />
            {targetLabel}
          </span>
        </div>
      </div>

      <div className="flex flex-col items-center gap-2 sm:flex-row">
        <svg
          viewBox="0 0 280 224"
          className="h-48 w-60 shrink-0 select-none"
          role="img"
          aria-label="母核与改造候选的 6 维性质对比雷达图"
        >
          {/* Concentric hexagonal grid */}
          {rings.map((scale) => {
            const pts = model.axisPoints.map((pt) => ({
              x: Number((cx + (pt.x - cx) * scale).toFixed(2)),
              y: Number((cy + (pt.y - cy) * scale).toFixed(2)),
            }));
            return (
              <polygon
                key={scale}
                points={pointsToPolygon(pts)}
                fill="none"
                stroke="currentColor"
                strokeWidth={0.75}
                className="text-[var(--border-strong)] opacity-55"
              />
            );
          })}

          {/* Spokes */}
          {model.axisPoints.map((pt, idx) => (
            <line
              key={model.metrics[idx].key}
              x1={cx}
              y1={cy}
              x2={pt.x}
              y2={pt.y}
              stroke="currentColor"
              strokeWidth={0.75}
              className="text-[var(--border-strong)] opacity-55"
            />
          ))}

          {/* Parent polygon */}
          <polygon
            points={pointsToPolygon(model.parentPoints)}
            fill="rgba(100, 116, 139, 0.16)"
            stroke="#64748b"
            strokeWidth={1.6}
            strokeDasharray="4 2.5"
          />

          {/* Candidate polygon */}
          <polygon
            points={pointsToPolygon(model.targetPoints)}
            fill="rgba(16, 185, 129, 0.22)"
            stroke="#059669"
            strokeWidth={2}
          />

          {/* Vertices */}
          {model.targetPoints.map((pt, idx) => (
            <circle
              key={model.metrics[idx].key}
              cx={pt.x}
              cy={pt.y}
              r={3}
              fill="#059669"
              stroke="#ffffff"
              strokeWidth={1}
            />
          ))}

          {/* Labels */}
          {model.labelPoints.map((pt, idx) => (
            <text
              key={model.metrics[idx].key}
              x={pt.x}
              y={pt.y}
              textAnchor="middle"
              dominantBaseline="middle"
              className="fill-[var(--text-secondary)] text-[10px] font-semibold"
            >
              {model.metrics[idx].label}
            </text>
          ))}
        </svg>

        <div className="grid flex-1 grid-cols-2 gap-1.5 text-[10px] w-full">
          {model.metrics.map((metric) => {
            const delta = metric.targetValue - metric.parentValue;
            const digits =
              metric.key === "hbd" || metric.key === "hba"
                ? 0
                : metric.key === "mw" || metric.key === "tpsa"
                  ? 1
                  : 2;
            const improved =
              (metric.key === "logp" && delta < 0) ||
              (metric.key === "qed" && delta > 0);

            return (
              <div
                key={metric.key}
                className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] px-2 py-1.5"
              >
                <div className="text-[var(--text-muted)]">
                  {metric.label} {metric.unit}
                </div>
                <div className="mt-0.5 flex items-baseline justify-between font-mono">
                  <span className="font-semibold text-[var(--text-primary)]">
                    {metric.targetValue.toFixed(digits)}
                  </span>
                  <span
                    className={
                      improved
                        ? "text-emerald-600 dark:text-emerald-400"
                        : "text-[var(--text-muted)]"
                    }
                  >
                    {delta >= 0 ? "+" : ""}
                    {delta.toFixed(digits)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
