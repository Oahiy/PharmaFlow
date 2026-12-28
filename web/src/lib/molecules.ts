import type {
  AIHistoryMessage,
  AnalogComparison,
  ArtifactReference,
  HistoryMessage,
  ToolHistoryMessage,
} from "../types/api.ts";
import { decodeToolJson } from "./evidence.ts";
import type { LiveRunState } from "./streamReducer.ts";

export interface WorkbenchMoleculeRow {
  key: string;
  index: number;
  smiles: string;
  chemblId: string | null;
  sourceLabel: string;
  valid: boolean;
  mw: number | null;
  logp: number | null;
  deltaLogp: number | null;
  tpsa: number | null;
  hbd: number | null;
  hba: number | null;
  qed: number | null;
  lipinskiViolations: Array<"mw" | "logp" | "hbd" | "hba"> | null;
  passesLipinski: boolean | null;
  painsAlerts: string[] | null;
  passesFilter: boolean | null;
  ruleDescription: string | null;
  edited: boolean;
}

export interface ScreeningSummary {
  totalCount: number;
  passedCount: number;
  invalidCount: number;
  painsCount: number;
}

export interface SandboxRunRecord {
  toolCallId: string;
  attempt: number;
  code: string | null;
  datasetIds: string[];
  status: "running" | "success" | "error";
  exitCode: number | null;
  stdout: string;
  stderr: string;
  errorKind: string | null;
  errorMessage: string | null;
  files: ArtifactReference[];
}

export interface ChemistryWorkspaceData {
  molecules: WorkbenchMoleculeRow[];
  parentSmiles: string | null;
  screeningSummary: ScreeningSummary | null;
  derivedDatasetIds: string[];
  sandboxRuns: SandboxRunRecord[];
  allArtifacts: ArtifactReference[];
}

export type MoleculeStatusFilter =
  | "all"
  | "passed"
  | "failed"
  | "pains"
  | "invalid";
export type MoleculeSortKey =
  | "index"
  | "qed"
  | "logp"
  | "mw"
  | "tpsa"
  | "delta_logp";
export type SortDirection = "asc" | "desc";

function asNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asStringArray(value: unknown): string[] | null {
  if (!Array.isArray(value)) {
    return null;
  }
  return value.filter((item): item is string => typeof item === "string");
}

function rowKey(smiles: string, chemblId: string | null): string {
  return chemblId ? `${chemblId}::${smiles}` : smiles;
}

/**
 * Aggregate chemistry MCP outputs (compute_properties, filter_druglike,
 * enumerate_analogs, export_properties), approved comparisons, and sandbox
 * executions from both checkpoint history and the active SSE run.
 */
export function extractChemistryWorkspace(
  messages: HistoryMessage[],
  analogComparisons: AnalogComparison[],
  liveRun: LiveRunState | null = null,
): ChemistryWorkspaceData {
  const byKey = new Map<string, WorkbenchMoleculeRow>();
  const bySmiles = new Map<string, WorkbenchMoleculeRow>();
  let parentSmiles: string | null = null;
  let screeningSummary: ScreeningSummary | null = null;
  const derivedDatasetIds: string[] = [];

  const upsertRow = (
    patch: Partial<WorkbenchMoleculeRow> & {
      smiles: string;
      sourceLabel: string;
    },
  ) => {
    const chemblId = patch.chemblId ?? null;
    const key = rowKey(patch.smiles, chemblId);
    const existing = byKey.get(key) ?? bySmiles.get(patch.smiles);

    if (existing) {
      const merged: WorkbenchMoleculeRow = {
        ...existing,
        chemblId: existing.chemblId ?? chemblId,
        valid: patch.valid ?? existing.valid,
        mw: patch.mw ?? existing.mw,
        logp: patch.logp ?? existing.logp,
        deltaLogp: patch.deltaLogp ?? existing.deltaLogp,
        tpsa: patch.tpsa ?? existing.tpsa,
        hbd: patch.hbd ?? existing.hbd,
        hba: patch.hba ?? existing.hba,
        qed: patch.qed ?? existing.qed,
        lipinskiViolations:
          patch.lipinskiViolations ?? existing.lipinskiViolations,
        passesLipinski: patch.passesLipinski ?? existing.passesLipinski,
        painsAlerts: patch.painsAlerts ?? existing.painsAlerts,
        passesFilter: patch.passesFilter ?? existing.passesFilter,
        ruleDescription: patch.ruleDescription ?? existing.ruleDescription,
        edited: patch.edited ?? existing.edited,
        sourceLabel: patch.sourceLabel,
      };
      byKey.set(existing.key, merged);
      bySmiles.set(patch.smiles, merged);
      return;
    }

    const created: WorkbenchMoleculeRow = {
      key,
      index: byKey.size,
      smiles: patch.smiles,
      chemblId,
      sourceLabel: patch.sourceLabel,
      valid: patch.valid ?? true,
      mw: patch.mw ?? null,
      logp: patch.logp ?? null,
      deltaLogp: patch.deltaLogp ?? null,
      tpsa: patch.tpsa ?? null,
      hbd: patch.hbd ?? null,
      hba: patch.hba ?? null,
      qed: patch.qed ?? null,
      lipinskiViolations: patch.lipinskiViolations ?? null,
      passesLipinski: patch.passesLipinski ?? null,
      painsAlerts: patch.painsAlerts ?? null,
      passesFilter: patch.passesFilter ?? null,
      ruleDescription: patch.ruleDescription ?? null,
      edited: patch.edited ?? false,
    };
    byKey.set(key, created);
    if (!bySmiles.has(patch.smiles)) {
      bySmiles.set(patch.smiles, created);
    }
  };

  const ingestChemTool = (
    name: string | null,
    content: string | Array<string | Record<string, unknown>>,
  ) => {
    const payload = decodeToolJson(content);
    if (typeof payload !== "object" || payload === null) {
      return;
    }
    const obj = payload as Record<string, unknown>;

    if (name === "compute_properties" && Array.isArray(obj.results)) {
      for (const item of obj.results) {
        if (typeof item !== "object" || item === null) {
          continue;
        }
        const row = item as Record<string, unknown>;
        if (typeof row.smiles !== "string") {
          continue;
        }
        const chemblId =
          typeof row.molecule_chembl_id === "string"
            ? row.molecule_chembl_id
            : null;
        if (row.error === "invalid_smiles") {
          upsertRow({
            smiles: row.smiles,
            chemblId,
            valid: false,
            sourceLabel: "性质计算",
          });
        } else {
          upsertRow({
            smiles: row.smiles,
            chemblId,
            valid: true,
            mw: asNumber(row.mw),
            logp: asNumber(row.logp),
            tpsa: asNumber(row.tpsa),
            hbd: asNumber(row.hbd),
            hba: asNumber(row.hba),
            qed: asNumber(row.qed),
            sourceLabel: "性质计算",
          });
        }
      }
    } else if (name === "filter_druglike" && Array.isArray(obj.results)) {
      let invalidCount = 0;
      let painsCount = 0;
      for (const item of obj.results) {
        if (typeof item !== "object" || item === null) {
          continue;
        }
        const row = item as Record<string, unknown>;
        if (typeof row.smiles !== "string") {
          continue;
        }
        const chemblId =
          typeof row.molecule_chembl_id === "string"
            ? row.molecule_chembl_id
            : null;
        if (row.error === "invalid_smiles") {
          invalidCount += 1;
          upsertRow({
            smiles: row.smiles,
            chemblId,
            valid: false,
            passesFilter: false,
            sourceLabel: "类药性筛选",
          });
        } else {
          const pains = asStringArray(row.pains_alerts) ?? [];
          if (pains.length > 0) {
            painsCount += 1;
          }
          upsertRow({
            smiles: row.smiles,
            chemblId,
            valid: true,
            lipinskiViolations: (asStringArray(row.lipinski_violations) ??
              []) as Array<"mw" | "logp" | "hbd" | "hba">,
            passesLipinski:
              typeof row.passes_lipinski === "boolean"
                ? row.passes_lipinski
                : null,
            painsAlerts: pains,
            passesFilter:
              typeof row.passes_filter === "boolean" ? row.passes_filter : null,
            sourceLabel: "类药性筛选",
          });
        }
      }
      const total = asNumber(obj.total_count) ?? obj.results.length;
      const passed = asNumber(obj.passed_count) ?? 0;
      screeningSummary = {
        totalCount: total,
        passedCount: passed,
        invalidCount,
        painsCount,
      };
    } else if (name === "enumerate_analogs") {
      const parent = obj.parent as Record<string, unknown> | undefined;
      if (parent && typeof parent.smiles === "string") {
        parentSmiles = parent.smiles;
        upsertRow({
          smiles: parent.smiles,
          valid: true,
          mw: asNumber(parent.mw),
          logp: asNumber(parent.logp),
          deltaLogp: 0,
          tpsa: asNumber(parent.tpsa),
          hbd: asNumber(parent.hbd),
          hba: asNumber(parent.hba),
          qed: asNumber(parent.qed),
          ruleDescription: "母核",
          sourceLabel: "类似物枚举",
        });
      }
      if (Array.isArray(obj.analogs)) {
        for (const item of obj.analogs) {
          if (typeof item !== "object" || item === null) {
            continue;
          }
          const row = item as Record<string, unknown>;
          if (typeof row.smiles !== "string") {
            continue;
          }
          upsertRow({
            smiles: row.smiles,
            valid: true,
            mw: asNumber(row.mw),
            logp: asNumber(row.logp),
            deltaLogp: asNumber(row.delta_logp),
            tpsa: asNumber(row.tpsa),
            hbd: asNumber(row.hbd),
            hba: asNumber(row.hba),
            qed: asNumber(row.qed),
            painsAlerts: asStringArray(row.pains_alerts) ?? [],
            ruleDescription:
              typeof row.rule_description === "string"
                ? row.rule_description
                : null,
            sourceLabel: "类似物枚举",
          });
        }
      }
    } else if (name === "export_properties") {
      if (
        typeof obj.dataset_id === "string" &&
        !derivedDatasetIds.includes(obj.dataset_id)
      ) {
        derivedDatasetIds.push(obj.dataset_id);
      }
    }
  };

  // Extract sandbox call arguments indexed by tool_call_id.
  const sandboxCalls = new Map<
    string,
    { code: string | null; datasetIds: string[] }
  >();
  const sandboxRuns: SandboxRunRecord[] = [];
  const allArtifacts: ArtifactReference[] = [];
  const seenArtifacts = new Set<string>();

  const recordArtifact = (file: ArtifactReference) => {
    if (!seenArtifacts.has(file.artifact_id)) {
      seenArtifacts.add(file.artifact_id);
      allArtifacts.push(file);
    }
  };

  const recordSandboxResult = (
    toolCallId: string,
    status: "running" | "success" | "error",
    content: string | Array<string | Record<string, unknown>> | undefined,
    files: ArtifactReference[] | undefined,
  ) => {
    const callInfo = sandboxCalls.get(toolCallId);
    const parsed = content === undefined ? null : decodeToolJson(content);
    const obj =
      typeof parsed === "object" && parsed !== null
        ? (parsed as Record<string, unknown>)
        : null;
    const err =
      obj && typeof obj.error === "object" && obj.error !== null
        ? (obj.error as Record<string, unknown>)
        : null;

    const rawText =
      typeof content === "string" ? content : "";
    const runFiles = files ?? [];
    for (const file of runFiles) {
      recordArtifact(file);
    }

    sandboxRuns.push({
      toolCallId,
      attempt: sandboxRuns.length + 1,
      code: callInfo?.code ?? null,
      datasetIds: callInfo?.datasetIds ?? [],
      status,
      exitCode: obj ? asNumber(obj.exit_code) : null,
      stdout:
        obj && typeof obj.stdout === "string"
          ? obj.stdout
          : status === "success" && obj === null
            ? rawText
            : "",
      stderr:
        obj && typeof obj.stderr === "string"
          ? obj.stderr
          : status === "error" && obj === null
            ? rawText
            : "",
      errorKind: err && typeof err.kind === "string" ? err.kind : null,
      errorMessage:
        err && typeof err.message === "string"
          ? err.message
          : status === "error" && obj === null
            ? rawText
            : null,
      files: runFiles,
    });
  };

  for (const msg of messages) {
    if (msg.role === "ai") {
      const ai = msg as AIHistoryMessage;
      for (const call of ai.tool_calls) {
        if (call.name === "run_python" && call.id) {
          const req =
            typeof call.args.request === "object" && call.args.request !== null
              ? (call.args.request as Record<string, unknown>)
              : null;
          sandboxCalls.set(call.id, {
            code: req && typeof req.code === "string" ? req.code : null,
            datasetIds: req ? (asStringArray(req.dataset_ids) ?? []) : [],
          });
        }
      }
      continue;
    }

    if (msg.role === "tool") {
      const tool = msg as ToolHistoryMessage;
      if (tool.name === "run_python") {
        recordSandboxResult(
          tool.tool_call_id,
          tool.status,
          tool.content,
          tool.files,
        );
      } else if (tool.status === "success") {
        ingestChemTool(tool.name, tool.content);
      }
    }
  }

  // Merge live run tool executions that are not yet reflected in checkpoint history.
  if (liveRun !== null) {
    const liveTools = [
      ...liveRun.branchOrder.flatMap((id) => liveRun.branches[id].tools),
      ...liveRun.standaloneTools,
    ];
    const recordedSandboxIds = new Set(sandboxRuns.map((r) => r.toolCallId));
    for (const tool of liveTools) {
      if (tool.toolName === "run_python" && !recordedSandboxIds.has(tool.toolCallId)) {
        const req =
          tool.args &&
          typeof tool.args.request === "object" &&
          tool.args.request !== null
            ? (tool.args.request as Record<string, unknown>)
            : null;
        sandboxCalls.set(tool.toolCallId, {
          code: req && typeof req.code === "string" ? req.code : null,
          datasetIds: req ? (asStringArray(req.dataset_ids) ?? []) : [],
        });
        recordSandboxResult(
          tool.toolCallId,
          tool.status,
          tool.output,
          tool.files,
        );
      } else if (tool.status === "success" && tool.output !== undefined) {
        ingestChemTool(tool.toolName, tool.output);
      }
    }
  }

  // Overlay human-approved analog recomputations.
  for (const comp of analogComparisons) {
    parentSmiles = comp.parent.smiles;
    upsertRow({
      smiles: comp.parent.smiles,
      chemblId: comp.parent.molecule_chembl_id,
      valid: true,
      mw: comp.parent.mw,
      logp: comp.parent.logp,
      deltaLogp: 0,
      tpsa: comp.parent.tpsa,
      hbd: comp.parent.hbd,
      hba: comp.parent.hba,
      qed: comp.parent.qed,
      ruleDescription: "母核",
      sourceLabel: "审批对比",
    });
    for (const row of comp.approved) {
      upsertRow({
        smiles: row.smiles,
        chemblId: row.molecule_chembl_id,
        valid: true,
        mw: row.mw,
        logp: row.logp,
        deltaLogp: row.delta_logp,
        tpsa: row.tpsa,
        hbd: row.hbd,
        hba: row.hba,
        qed: row.qed,
        lipinskiViolations: row.lipinski_violations,
        passesLipinski: row.passes_lipinski,
        painsAlerts: row.pains_alerts,
        passesFilter: row.passes_filter,
        edited: row.edited,
        sourceLabel: row.edited ? "人工编辑后批准" : "已批准改造",
      });
    }
  }

  return {
    molecules: Array.from(byKey.values()),
    parentSmiles,
    screeningSummary,
    derivedDatasetIds,
    sandboxRuns,
    allArtifacts,
  };
}

export interface MoleculeQueryOptions {
  search: string;
  statusFilter: MoleculeStatusFilter;
  sortBy: MoleculeSortKey;
  sortDir: SortDirection;
}

export function filterAndSortMolecules(
  rows: WorkbenchMoleculeRow[],
  options: MoleculeQueryOptions,
): WorkbenchMoleculeRow[] {
  const needle = options.search.trim().toLowerCase();

  const filtered = rows.filter((row) => {
    if (needle) {
      const matchSmiles = row.smiles.toLowerCase().includes(needle);
      const matchId = row.chemblId?.toLowerCase().includes(needle) ?? false;
      const matchRule =
        row.ruleDescription?.toLowerCase().includes(needle) ?? false;
      if (!matchSmiles && !matchId && !matchRule) {
        return false;
      }
    }
    switch (options.statusFilter) {
      case "all":
        return true;
      case "passed":
        return row.valid && row.passesFilter === true;
      case "failed":
        return row.valid && row.passesFilter === false;
      case "pains":
        return (row.painsAlerts?.length ?? 0) > 0;
      case "invalid":
        return !row.valid;
    }
  });

  const multiplier = options.sortDir === "asc" ? 1 : -1;
  const pickMetric = (row: WorkbenchMoleculeRow): number | null => {
    switch (options.sortBy) {
      case "index":
        return row.index;
      case "qed":
        return row.qed;
      case "logp":
        return row.logp;
      case "mw":
        return row.mw;
      case "tpsa":
        return row.tpsa;
      case "delta_logp":
        return row.deltaLogp;
    }
  };

  return [...filtered].sort((a, b) => {
    const left = pickMetric(a);
    const right = pickMetric(b);
    if (left === null && right === null) {
      return a.index - b.index;
    }
    if (left === null) {
      return 1;
    }
    if (right === null) {
      return -1;
    }
    if (left === right) {
      return a.index - b.index;
    }
    return (left - right) * multiplier;
  });
}

function escapeCsvCell(value: string): string {
  if (/[",\r\n]/.test(value)) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

export function moleculesToCsv(rows: WorkbenchMoleculeRow[]): string {
  const headers = [
    "chembl_id",
    "smiles",
    "valid",
    "mw",
    "logp",
    "delta_logp",
    "tpsa",
    "hbd",
    "hba",
    "qed",
    "passes_lipinski",
    "lipinski_violations",
    "pains_alerts",
    "passes_filter",
    "source",
  ];
  const lines = [headers.join(",")];
  for (const row of rows) {
    const cells = [
      row.chemblId ?? "",
      row.smiles,
      String(row.valid),
      row.mw === null ? "" : row.mw.toFixed(3),
      row.logp === null ? "" : row.logp.toFixed(3),
      row.deltaLogp === null ? "" : row.deltaLogp.toFixed(3),
      row.tpsa === null ? "" : row.tpsa.toFixed(2),
      row.hbd === null ? "" : String(row.hbd),
      row.hba === null ? "" : String(row.hba),
      row.qed === null ? "" : row.qed.toFixed(4),
      row.passesLipinski === null ? "" : String(row.passesLipinski),
      row.lipinskiViolations ? row.lipinskiViolations.join(";") : "",
      row.painsAlerts ? row.painsAlerts.join(";") : "",
      row.passesFilter === null ? "" : String(row.passesFilter),
      row.ruleDescription ?? row.sourceLabel,
    ];
    lines.push(cells.map(escapeCsvCell).join(","));
  }
  return `\uFEFF${lines.join("\n")}\n`;
}
