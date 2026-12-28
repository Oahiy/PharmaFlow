import type {
  ApprovalDecision,
  LipinskiThresholds,
  MoleculeProperties,
  ProposedAnalog,
  ScreeningTemplate,
} from "../types/api.ts";

export interface RadarMetric {
  key: "mw" | "logp" | "tpsa" | "hbd" | "hba" | "qed";
  label: string;
  unit: string;
  parentValue: number;
  targetValue: number;
  parentNorm: number;
  targetNorm: number;
  thresholdNorm: number | null;
}

export interface RadarPoint {
  x: number;
  y: number;
}

export interface PropertyRadarModel {
  metrics: RadarMetric[];
  parentPoints: RadarPoint[];
  targetPoints: RadarPoint[];
  axisPoints: RadarPoint[];
  labelPoints: RadarPoint[];
}

function clamp01(value: number): number {
  return Math.max(0.04, Math.min(1, value));
}

function polarToCartesian(
  cx: number,
  cy: number,
  radius: number,
  angleRad: number,
): RadarPoint {
  return {
    x: Number((cx + radius * Math.cos(angleRad)).toFixed(2)),
    y: Number((cy + radius * Math.sin(angleRad)).toFixed(2)),
  };
}

/**
 * Normalize 6 core medicinal-chemistry descriptors onto a hexagonal radar plot
 * centered at (cx, cy) with outer radius `radius`.
 */
export function buildPropertyRadar(
  parent: MoleculeProperties,
  target: MoleculeProperties,
  thresholds: LipinskiThresholds,
  options: { cx?: number; cy?: number; radius?: number } = {},
): PropertyRadarModel {
  const cx = options.cx ?? 140;
  const cy = options.cy ?? 116;
  const radius = options.radius ?? 76;

  const mwMax = Math.max(700, thresholds.max_mw * 1.2, parent.mw * 1.1, target.mw * 1.1);
  const logpMin = -1;
  const logpMax = Math.max(7.5, thresholds.max_logp + 2, parent.logp + 1, target.logp + 1);
  const tpsaMax = Math.max(160, parent.tpsa * 1.15, target.tpsa * 1.15);
  const hbdMax = Math.max(6, thresholds.max_hbd + 2, parent.hbd + 1, target.hbd + 1);
  const hbaMax = Math.max(12, thresholds.max_hba + 2, parent.hba + 1, target.hba + 1);

  const normLogp = (v: number) =>
    clamp01((v - logpMin) / Math.max(1, logpMax - logpMin));

  const metrics: RadarMetric[] = [
    {
      key: "mw",
      label: "MW",
      unit: "Da",
      parentValue: parent.mw,
      targetValue: target.mw,
      parentNorm: clamp01(parent.mw / mwMax),
      targetNorm: clamp01(target.mw / mwMax),
      thresholdNorm: clamp01(thresholds.max_mw / mwMax),
    },
    {
      key: "logp",
      label: "LogP",
      unit: "",
      parentValue: parent.logp,
      targetValue: target.logp,
      parentNorm: normLogp(parent.logp),
      targetNorm: normLogp(target.logp),
      thresholdNorm: normLogp(thresholds.max_logp),
    },
    {
      key: "tpsa",
      label: "TPSA",
      unit: "Å²",
      parentValue: parent.tpsa,
      targetValue: target.tpsa,
      parentNorm: clamp01(parent.tpsa / tpsaMax),
      targetNorm: clamp01(target.tpsa / tpsaMax),
      thresholdNorm: null,
    },
    {
      key: "hbd",
      label: "HBD",
      unit: "",
      parentValue: parent.hbd,
      targetValue: target.hbd,
      parentNorm: clamp01(parent.hbd / hbdMax),
      targetNorm: clamp01(target.hbd / hbdMax),
      thresholdNorm: clamp01(thresholds.max_hbd / hbdMax),
    },
    {
      key: "hba",
      label: "HBA",
      unit: "",
      parentValue: parent.hba,
      targetValue: target.hba,
      parentNorm: clamp01(parent.hba / hbaMax),
      targetNorm: clamp01(target.hba / hbaMax),
      thresholdNorm: clamp01(thresholds.max_hba / hbaMax),
    },
    {
      key: "qed",
      label: "QED",
      unit: "",
      parentValue: parent.qed,
      targetValue: target.qed,
      parentNorm: clamp01(parent.qed),
      targetNorm: clamp01(target.qed),
      thresholdNorm: null,
    },
  ];

  const parentPoints: RadarPoint[] = [];
  const targetPoints: RadarPoint[] = [];
  const axisPoints: RadarPoint[] = [];
  const labelPoints: RadarPoint[] = [];

  metrics.forEach((metric, index) => {
    const angle = -Math.PI / 2 + (index * 2 * Math.PI) / metrics.length;
    parentPoints.push(
      polarToCartesian(cx, cy, radius * metric.parentNorm, angle),
    );
    targetPoints.push(
      polarToCartesian(cx, cy, radius * metric.targetNorm, angle),
    );
    axisPoints.push(polarToCartesian(cx, cy, radius, angle));
    labelPoints.push(polarToCartesian(cx, cy, radius + 20, angle));
  });

  return {
    metrics,
    parentPoints,
    targetPoints,
    axisPoints,
    labelPoints,
  };
}

export function pointsToPolygon(points: RadarPoint[]): string {
  return points.map((p) => `${p.x},${p.y}`).join(" ");
}

export interface EditableCandidate {
  id: string;
  originalSmiles: string;
  smiles: string;
  selected: boolean;
  ruleDescription: string;
  recommended: boolean;
  isCustom: boolean;
  baseProperties: MoleculeProperties | null;
  deltaLogp: number | null;
  painsAlerts: string[];
}

export function createEditableCandidates(
  analogs: ProposedAnalog[],
): EditableCandidate[] {
  return analogs.map((analog, index) => ({
    id: `cand-${index}`,
    originalSmiles: analog.smiles,
    smiles: analog.smiles,
    selected: analog.recommended || index === 0,
    ruleDescription: analog.rule_description,
    recommended: analog.recommended,
    isCustom: false,
    baseProperties: {
      smiles: analog.smiles,
      molecule_chembl_id: analog.molecule_chembl_id,
      mw: analog.mw,
      logp: analog.logp,
      hbd: analog.hbd,
      hba: analog.hba,
      tpsa: analog.tpsa,
      qed: analog.qed,
    },
    deltaLogp: analog.delta_logp,
    painsAlerts: analog.pains_alerts,
  }));
}

export function buildApprovalDecisionPayload(
  candidates: EditableCandidate[],
  saveTemplate: boolean,
  template: ScreeningTemplate,
): { decision: ApprovalDecision | null; error: string | null } {
  const selected = candidates.filter((item) => item.selected);
  for (const item of selected) {
    if (item.smiles.includes("\n") || item.smiles.includes("\r")) {
      return {
        decision: null,
        error: `SMILES 不可包含换行符：${JSON.stringify(item.smiles)}`,
      };
    }
  }

  const chosen = selected.map((item) => item.smiles.trim()).filter(Boolean);

  if (chosen.length === 0) {
    return {
      decision: null,
      error: "请至少勾选一个有效候选分子后再提交审批。",
    };
  }

  if (saveTemplate) {
    const cleanedTarget = template.target.trim();
    if (!cleanedTarget) {
      return {
        decision: null,
        error: "保存筛选模板时必须填写靶点名称。",
      };
    }
    if (!Number.isFinite(template.thresholds.max_mw) || template.thresholds.max_mw <= 0) {
      return {
        decision: null,
        error: "MW 上限必须为大于 0 的数字。",
      };
    }
    return {
      decision: {
        approved_smiles: chosen,
        save_template: true,
        template: {
          target: cleanedTarget,
          thresholds: template.thresholds,
          search_terms: template.search_terms
            .map((term) => term.trim())
            .filter(Boolean),
        },
      },
      error: null,
    };
  }

  return {
    decision: {
      approved_smiles: chosen,
      save_template: false,
      template: null,
    },
    error: null,
  };
}
