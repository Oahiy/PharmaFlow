import type {
  AEComparisonPayload,
  AEEvidenceItem,
  Attribution,
  Dimension,
  DiscardReason,
  HistoryMessage,
  Indication,
  Phase,
  Severity,
  SourceType,
  ToolHistoryMessage,
} from "../types/api.ts";

export const SEVERITY_LABELS: Record<Severity, string> = {
  any_grade: "任意级别",
  grade_3_or_higher: "≥3 级",
  grade_3_to_4: "3–4 级",
  serious: "严重 (Serious)",
  non_serious: "非严重",
};

export const ATTRIBUTION_LABELS: Record<Attribution, string> = {
  treatment_related: "治疗相关",
  all_cause: "全因",
};

export const PHASE_LABELS: Record<Phase, string> = {
  PHASE1: "I 期",
  PHASE1_PHASE2: "I/II 期",
  PHASE2: "II 期",
  PHASE3: "III 期",
  PHASE4: "IV 期",
};

export const INDICATION_LABELS: Record<Indication, string> = {
  NSCLC: "NSCLC",
  CRC: "CRC",
  PDAC: "PDAC",
  SOLID_TUMORS: "实体瘤",
  OTHER: "其他",
};

export const DIMENSION_LABELS: Record<Dimension, string> = {
  regimen: "用药方案",
  dose: "剂量",
  trial: "试验",
  phase: "分期",
  indication: "人群",
  severity: "严重程度",
  attribution: "归因",
  sample_size: "样本量",
};

export const DISCARD_REASON_LABELS: Record<DiscardReason, string> = {
  quote_not_found: "引句无法在原文中核实",
  number_not_in_quote: "数字无法在引句中核实",
  trial_not_found: "试验无法在原文中核实",
  dose_not_found: "剂量无法在原文中核实",
  scope_not_verified: "发生率口径无法在原文中核实",
  invalid_record: "记录校验未通过",
  label_table_unparsed: "说明书表格无法解析",
};

export const SOURCE_TYPE_LABELS: Record<SourceType, string> = {
  pubmed: "PubMed 论文",
  trial: "ClinicalTrials.gov",
  label: "openFDA 说明书",
};

export interface ForestPlotRow {
  record: AEEvidenceItem;
  rowNumber: number;
  inScope: boolean;
  hasConflict: boolean;
  ratePercent: number;
  ciLowerPercent: number | null;
  ciUpperPercent: number | null;
  drugIndex: number;
}

export interface ForestPlotModel {
  rows: ForestPlotRow[];
  axisMaxPercent: number;
  ticks: number[];
  drugs: string[];
}

export function buildForestPlotModel(
  comparison: AEComparisonPayload,
  records: AEEvidenceItem[] = comparison.records,
): ForestPlotModel {
  const matching = new Set(comparison.matching_ids);
  const conflictIds = new Set<string>();
  for (const pair of comparison.pairs) {
    if (pair.verdict === "conflict") {
      conflictIds.add(pair.left_id);
      conflictIds.add(pair.right_id);
    }
  }

  const drugs = Array.from(new Set(comparison.records.map((r) => r.drug)));
  const drugOrder = new Map(drugs.map((drug, idx) => [drug, idx]));
  const rowIndex = new Map(
    comparison.records.map((rec, idx) => [rec.evidence_id, idx + 1]),
  );

  let maxUpper = 20;
  const rows: ForestPlotRow[] = records.map((record) => {
    const ratePercent = Number((record.rate * 100).toFixed(2));
    const ciLowerPercent =
      record.interval_95 === null
        ? null
        : Number((record.interval_95[0] * 100).toFixed(2));
    const ciUpperPercent =
      record.interval_95 === null
        ? null
        : Number((record.interval_95[1] * 100).toFixed(2));

    maxUpper = Math.max(maxUpper, ratePercent, ciUpperPercent ?? ratePercent);
    return {
      record,
      rowNumber: rowIndex.get(record.evidence_id) ?? 0,
      inScope: matching.has(record.evidence_id),
      hasConflict: conflictIds.has(record.evidence_id),
      ratePercent,
      ciLowerPercent,
      ciUpperPercent,
      drugIndex: drugOrder.get(record.drug) ?? 0,
    };
  });

  const axisMaxPercent = Math.min(100, Math.ceil((maxUpper + 5) / 10) * 10);
  const step = axisMaxPercent <= 40 ? 10 : axisMaxPercent <= 80 ? 20 : 25;
  const ticks: number[] = [];
  for (let tick = 0; tick <= axisMaxPercent; tick += step) {
    ticks.push(tick);
  }
  if (ticks[ticks.length - 1] !== axisMaxPercent) {
    ticks.push(axisMaxPercent);
  }

  return { rows, axisMaxPercent, ticks, drugs };
}

export interface QuotePart {
  text: string;
  highlighted: boolean;
}

/** Highlight reported numerator, denominator, and percentage numbers inside a verbatim quote. */
export function highlightQuoteNumbers(
  quote: string,
  record: Pick<AEEvidenceItem, "affected" | "sample_size" | "percent">,
): QuotePart[] {
  const targets: string[] = [];
  if (record.affected !== null && record.sample_size !== null) {
    targets.push(`${record.affected}/${record.sample_size}`);
  }
  if (record.percent !== null) {
    targets.push(`${record.percent}%`, `${record.percent} %`, String(record.percent));
  }
  if (record.affected !== null) {
    targets.push(String(record.affected));
  }
  if (record.sample_size !== null) {
    targets.push(String(record.sample_size));
  }

  const unique = Array.from(new Set(targets)).sort((a, b) => b.length - a.length);
  if (unique.length === 0) {
    return [{ text: quote, highlighted: false }];
  }

  const escaped = unique.map((item) =>
    item.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"),
  );
  const regex = new RegExp(`(?<![\\d.])(?:${escaped.join("|")})(?![\\d.])`, "g");

  const parts: QuotePart[] = [];
  let cursor = 0;
  for (const match of quote.matchAll(regex)) {
    const start = match.index;
    if (start > cursor) {
      parts.push({ text: quote.slice(cursor, start), highlighted: false });
    }
    parts.push({ text: match[0], highlighted: true });
    cursor = start + match[0].length;
  }
  if (cursor < quote.length) {
    parts.push({ text: quote.slice(cursor), highlighted: false });
  }
  return parts;
}

export interface ToolExcerptMatch {
  id: string;
  toolName: string;
  sourceType: string;
  title: string | null;
  section: string | null;
  text: string;
  url: string | null;
  truncated: boolean;
}

export interface CitationProvenance {
  citationId: string;
  aeRecords: AEEvidenceItem[];
  toolExcerpts: ToolExcerptMatch[];
}

export function decodeToolJson(
  content: string | Array<string | Record<string, unknown>>,
): unknown | null {
  try {
    let raw: unknown =
      typeof content === "string" ? JSON.parse(content) : content;
    if (
      Array.isArray(raw) &&
      raw.length === 1 &&
      typeof raw[0] === "object" &&
      raw[0] !== null &&
      typeof (raw[0] as { text?: unknown }).text === "string"
    ) {
      raw = JSON.parse((raw[0] as { text: string }).text);
    }
    return raw;
  } catch {
    return null;
  }
}

function citationMatchesRecord(
  citationId: string,
  record: AEEvidenceItem,
): boolean {
  const needle = citationId.toLowerCase();
  if (record.source_id.toLowerCase() === needle) {
    return true;
  }
  if (record.trial_id?.toLowerCase() === needle) {
    return true;
  }
  const pmidMatch = needle.match(/^pubmed:(\d+):\d+$/);
  if (pmidMatch && record.source_id.toLowerCase() === `pmid:${pmidMatch[1]}`) {
    return true;
  }
  const labelMatch = needle.match(/^label:([0-9a-f-]{36}):/);
  if (labelMatch && record.source_id.toLowerCase() === labelMatch[1]) {
    return true;
  }
  return false;
}

/**
 * Resolve a clicked citation ID to both structured AE records and raw excerpts
 * stored in successful lit-mcp ToolMessages from the thread history.
 */
export function findCitationProvenance(
  citationId: string,
  aeComparison: AEComparisonPayload | null,
  messages: HistoryMessage[],
): CitationProvenance {
  const aeRecords =
    aeComparison === null
      ? []
      : aeComparison.records.filter((record) =>
          citationMatchesRecord(citationId, record),
        );

  const needle = citationId.toLowerCase();
  const pmidDigits = needle.startsWith("pmid:")
    ? needle.slice(5)
    : needle.startsWith("pubmed:")
      ? needle.split(":")[1]
      : null;

  const seenKeys = new Set<string>();
  const toolExcerpts: ToolExcerptMatch[] = [];

  for (const msg of messages) {
    if (msg.role !== "tool") {
      continue;
    }
    const tool = msg as ToolHistoryMessage;
    if (tool.status !== "success") {
      continue;
    }
    const payload = decodeToolJson(tool.content);
    if (typeof payload !== "object" || payload === null) {
      continue;
    }
    const obj = payload as Record<string, unknown>;

    if (tool.name === "search_evidence" && Array.isArray(obj.results)) {
      for (const entry of obj.results) {
        if (typeof entry !== "object" || entry === null) {
          continue;
        }
        const hit = entry as Record<string, unknown>;
        const cid = String(hit.citation_id ?? "");
        const sid = String(hit.source_id ?? "");
        const matches =
          cid.toLowerCase() === needle ||
          sid.toLowerCase() === needle ||
          (pmidDigits !== null && sid === pmidDigits) ||
          (pmidDigits !== null && cid.toLowerCase().startsWith(`pubmed:${pmidDigits}:`));
        if (!matches || seenKeys.has(cid)) {
          continue;
        }
        seenKeys.add(cid);
        toolExcerpts.push({
          id: cid || sid,
          toolName: "search_evidence",
          sourceType: String(hit.source_type ?? "evidence"),
          title: typeof hit.title === "string" ? hit.title : null,
          section: typeof hit.section === "string" ? hit.section : null,
          text: typeof hit.text === "string" ? hit.text : "",
          url: typeof hit.url === "string" ? hit.url : null,
          truncated: false,
        });
      }
    } else if (tool.name === "search_pubmed" && Array.isArray(obj.results)) {
      for (const entry of obj.results) {
        if (typeof entry !== "object" || entry === null) {
          continue;
        }
        const article = entry as Record<string, unknown>;
        const pmid = String(article.pmid ?? "");
        if (pmidDigits === null || pmid !== pmidDigits) {
          continue;
        }
        const key = `pubmed-abs:${pmid}`;
        if (seenKeys.has(key)) {
          continue;
        }
        seenKeys.add(key);
        const abs = article.abstract as { text?: string; truncated?: boolean } | null;
        toolExcerpts.push({
          id: `PMID:${pmid}`,
          toolName: "search_pubmed",
          sourceType: "pubmed",
          title: typeof article.title === "string" ? article.title : null,
          section: "Abstract",
          text: abs?.text ?? "",
          url: `https://pubmed.ncbi.nlm.nih.gov/${pmid}/`,
          truncated: Boolean(abs?.truncated),
        });
      }
    } else if (tool.name === "get_label_section") {
      const setId = typeof obj.set_id === "string" ? obj.set_id : "";
      const matchesLabel =
        setId.toLowerCase() === needle ||
        (needle.startsWith("label:") &&
          setId !== "" &&
          needle.includes(setId.toLowerCase()));
      if (matchesLabel && typeof obj.sections === "object" && obj.sections !== null) {
        for (const [secName, secVal] of Object.entries(
          obj.sections as Record<string, unknown>,
        )) {
          if (typeof secVal !== "object" || secVal === null) {
            continue;
          }
          const excerpt = secVal as { text?: string; truncated?: boolean };
          if (typeof excerpt.text !== "string") {
            continue;
          }
          const key = `label:${setId}:${secName}`;
          if (seenKeys.has(key)) {
            continue;
          }
          seenKeys.add(key);
          toolExcerpts.push({
            id: `${setId} · ${secName}`,
            toolName: "get_label_section",
            sourceType: "label",
            title: typeof obj.drug === "string" ? `${obj.drug} FDA 说明书` : "FDA 说明书",
            section: secName,
            text: excerpt.text,
            url: null,
            truncated: Boolean(excerpt.truncated),
          });
        }
      }
    } else if (tool.name === "get_trial_adverse_events") {
      const nct = typeof obj.nct_id === "string" ? obj.nct_id : "";
      if (nct.toLowerCase() === needle && !seenKeys.has(`trial:${nct}`)) {
        seenKeys.add(`trial:${nct}`);
        const groups = Array.isArray(obj.groups) ? obj.groups : [];
        const summary = groups
          .map((g) => {
            const grp = g as Record<string, unknown>;
            return `${String(grp.title ?? grp.id ?? "")}: 严重 ${String(grp.serious_affected ?? "?")}/${String(grp.serious_at_risk ?? "?")}，其他 ${String(grp.other_affected ?? "?")}/${String(grp.other_at_risk ?? "?")}`;
          })
          .join("\n");
        toolExcerpts.push({
          id: nct,
          toolName: "get_trial_adverse_events",
          sourceType: "trial",
          title: typeof obj.brief_title === "string" ? obj.brief_title : nct,
          section: "ClinicalTrials.gov AE Registry",
          text: summary || "已检索该临床试验不良事件登记表。",
          url: `https://clinicaltrials.gov/study/${nct}`,
          truncated: false,
        });
      }
    }
  }

  return { citationId, aeRecords, toolExcerpts };
}
