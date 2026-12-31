import type {
  AEComparisonPayload,
  AEEvidenceItem,
  Attribution,
  Dimension,
  DiscardReason,
  HistoryMessage,
  Indication,
  PairFinding,
  Phase,
  Severity,
  SourceType,
  ToolHistoryMessage,
} from "../types/api.ts";
import type { LiveRunState } from "./streamReducer.ts";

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
  citationKey: string;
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

interface RawLitToolCall {
  name: string;
  content: string | Array<string | Record<string, unknown>>;
}

function collectLitToolOutputs(
  messages: HistoryMessage[],
  liveRun: LiveRunState | null = null,
): RawLitToolCall[] {
  const outputs: RawLitToolCall[] = [];
  for (const msg of messages) {
    if (msg.role !== "tool") {
      continue;
    }
    const tool = msg as ToolHistoryMessage;
    if (tool.status === "success" && tool.name !== null) {
      outputs.push({ name: tool.name, content: tool.content });
    }
  }
  if (liveRun !== null) {
    const liveTools = [
      ...liveRun.standaloneTools,
      ...liveRun.branchOrder.flatMap((id) => liveRun.branches[id]?.tools ?? []),
    ];
    for (const tool of liveTools) {
      if (tool.status === "success" && typeof tool.output === "string") {
        outputs.push({ name: tool.toolName, content: tool.output });
      }
    }
  }
  return outputs;
}

function summarizeHtmlTable(html: string): string {
  const captionMatch = html.match(/<caption[^>]*>([\s\S]*?)<\/caption>/i);
  const cleaned = (captionMatch ? captionMatch[1] : html)
    .replace(/<[^>]+>/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return cleaned.length > 320 ? `${cleaned.slice(0, 320)}…` : cleaned;
}

function formatTrialEventSummary(obj: Record<string, unknown>): string {
  const ae =
    typeof obj.adverse_events === "object" && obj.adverse_events !== null
      ? (obj.adverse_events as Record<string, unknown>)
      : null;
  const groupsWrapper =
    ae && typeof ae.groups === "object" && ae.groups !== null
      ? (ae.groups as Record<string, unknown>)
      : null;
  const groups = Array.isArray(groupsWrapper?.results)
    ? (groupsWrapper.results as Array<Record<string, unknown>>)
    : [];
  const groupNames = new Map<string, string>();
  const lines: string[] = [];

  for (const grp of groups) {
    const groupId = String(grp.group_id ?? "");
    const title = String(grp.title ?? groupId);
    const dose = typeof grp.dose === "string" && grp.dose ? ` (${grp.dose})` : "";
    if (groupId) {
      groupNames.set(groupId, title);
    }
    const seriousAffected = grp.serious_num_affected;
    const seriousAtRisk = grp.serious_num_at_risk;
    const otherAffected = grp.other_num_affected;
    const otherAtRisk = grp.other_num_at_risk;
    lines.push(
      `${title}${dose}：严重 AE ${String(seriousAffected ?? "—")}/${String(seriousAtRisk ?? "—")}，其他 AE ${String(otherAffected ?? "—")}/${String(otherAtRisk ?? "—")}`,
    );
  }

  for (const [key, label] of [
    ["serious", "严重事件"],
    ["other", "其他事件"],
  ] as const) {
    const bucket =
      ae && typeof ae[key] === "object" && ae[key] !== null
        ? (ae[key] as Record<string, unknown>)
        : null;
    if (!bucket || !Array.isArray(bucket.results)) {
      continue;
    }
    for (const item of (bucket.results as Array<Record<string, unknown>>).slice(
      0,
      8,
    )) {
      const term = String(item.term ?? "");
      const statsWrapper =
        typeof item.stats === "object" && item.stats !== null
          ? (item.stats as Record<string, unknown>)
          : null;
      const stats = Array.isArray(statsWrapper?.results)
        ? (statsWrapper.results as Array<Record<string, unknown>>)
        : [];
      const counts = stats
        .map((st) => {
          const gName =
            groupNames.get(String(st.group_id ?? "")) ??
            String(st.group_id ?? "");
          return `${gName} ${String(st.num_affected ?? "?")}/${String(st.num_at_risk ?? "?")}`;
        })
        .join("；");
      if (term && counts) {
        lines.push(`${label} · ${term}：${counts}`);
      }
    }
  }

  if (lines.length === 0 && obj.has_results === false) {
    return "ClinicalTrials.gov 登记表暂未公布不良事件结果（has_results=false）。";
  }
  return lines.join("\n") || "已检索该临床试验不良事件登记表。";
}

/**
 * Extract all retrieved PubMed, ClinicalTrials.gov, openFDA, and local corpus
 * source excerpts from checkpoint history and any active live SSE run.
 */
export function extractLiteratureExcerpts(
  messages: HistoryMessage[],
  liveRun: LiveRunState | null = null,
): ToolExcerptMatch[] {
  const seenKeys = new Set<string>();
  const excerpts: ToolExcerptMatch[] = [];

  for (const tool of collectLitToolOutputs(messages, liveRun)) {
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
        const key = `evidence:${cid || sid}`;
        if (!key || seenKeys.has(key)) {
          continue;
        }
        seenKeys.add(key);
        const url =
          typeof hit.source_url === "string"
            ? hit.source_url
            : typeof hit.url === "string"
              ? hit.url
              : null;
        excerpts.push({
          id: cid || sid,
          citationKey: cid || sid,
          toolName: "search_evidence",
          sourceType: String(hit.source_type ?? "evidence"),
          title: typeof hit.title === "string" ? hit.title : null,
          section: typeof hit.section === "string" ? hit.section : null,
          text: typeof hit.text === "string" ? hit.text : "",
          url,
          truncated: false,
        });
      }
    } else if (tool.name === "search_pubmed" && Array.isArray(obj.results)) {
      for (const entry of obj.results) {
        if (typeof entry !== "object" || entry === null) {
          continue;
        }
        const article = entry as Record<string, unknown>;
        const pmid = String(article.pmid ?? "").trim();
        if (!pmid) {
          continue;
        }
        const key = `pubmed-abs:${pmid}`;
        if (seenKeys.has(key)) {
          continue;
        }
        seenKeys.add(key);
        const abs = article.abstract as
          | { text?: string; truncated?: boolean }
          | null
          | undefined;
        excerpts.push({
          id: `PMID:${pmid}`,
          citationKey: `PMID:${pmid}`,
          toolName: "search_pubmed",
          sourceType: "pubmed",
          title: typeof article.title === "string" ? article.title : null,
          section: "Abstract",
          text: abs?.text ?? "该 PubMed 条目无摘要文本。",
          url: `https://pubmed.ncbi.nlm.nih.gov/${pmid}/`,
          truncated: Boolean(abs?.truncated),
        });
      }
    } else if (tool.name === "search_trials" && Array.isArray(obj.results)) {
      for (const entry of obj.results) {
        if (typeof entry !== "object" || entry === null) {
          continue;
        }
        const trial = entry as Record<string, unknown>;
        const nct = String(trial.nct_id ?? "").trim().toUpperCase();
        if (!nct) {
          continue;
        }
        const key = `trial-summary:${nct}`;
        if (seenKeys.has(key)) {
          continue;
        }
        seenKeys.add(key);
        const phasesObj = trial.phases as { results?: string[] } | null;
        const condObj = trial.conditions as { results?: string[] } | null;
        const intObj = trial.interventions as { results?: string[] } | null;
        const details = [
          phasesObj?.results?.length ? `分期：${phasesObj.results.join(" / ")}` : null,
          typeof trial.overall_status === "string"
            ? `状态：${trial.overall_status}`
            : null,
          condObj?.results?.length ? `疾病：${condObj.results.join("、")}` : null,
          intObj?.results?.length
            ? `干预：${intObj.results.slice(0, 6).join("、")}`
            : null,
        ]
          .filter((line): line is string => line !== null)
          .join("\n");
        excerpts.push({
          id: nct,
          citationKey: nct,
          toolName: "search_trials",
          sourceType: "trial",
          title: typeof trial.title === "string" ? trial.title : nct,
          section: "ClinicalTrials.gov 试验概览",
          text: details || "已检索该临床试验登记信息。",
          url: `https://clinicaltrials.gov/study/${nct}`,
          truncated: false,
        });
      }
    } else if (tool.name === "get_trial_adverse_events") {
      const nct = String(obj.nct_id ?? "").trim().toUpperCase();
      if (!nct) {
        continue;
      }
      const term = typeof obj.term === "string" && obj.term ? obj.term : "all";
      const category = typeof obj.category === "string" ? obj.category : "all";
      const key = `trial-ae:${nct}:${category}:${term.toLowerCase()}`;
      if (seenKeys.has(key)) {
        continue;
      }
      seenKeys.add(key);
      excerpts.push({
        id: term === "all" ? nct : `${nct} · ${term}`,
        citationKey: nct,
        toolName: "get_trial_adverse_events",
        sourceType: "trial",
        title: term === "all" ? `${nct} 不良事件登记表` : `${nct} · ${term}`,
        section: "ClinicalTrials.gov AE Registry",
        text: formatTrialEventSummary(obj),
        url: `https://clinicaltrials.gov/study/${nct}`,
        truncated: false,
      });
    } else if (tool.name === "get_label_section" && Array.isArray(obj.results)) {
      const req =
        typeof obj.request === "object" && obj.request !== null
          ? (obj.request as Record<string, unknown>)
          : null;
      const requestedDrug = typeof req?.drug === "string" ? req.drug : null;
      for (const entry of obj.results) {
        if (typeof entry !== "object" || entry === null) {
          continue;
        }
        const label = entry as Record<string, unknown>;
        const setId = String(label.set_id ?? "").trim();
        if (!setId) {
          continue;
        }
        const brandNames = Array.isArray(label.brand_names)
          ? label.brand_names.filter((b): b is string => typeof b === "string")
          : [];
        const labelTitle = brandNames.length
          ? `${brandNames[0]} (${requestedDrug ?? "FDA 说明书"})`
          : requestedDrug
            ? `${requestedDrug} FDA 说明书`
            : "openFDA 说明书";
        const sectionsWrapper =
          typeof label.sections === "object" && label.sections !== null
            ? (label.sections as Record<string, unknown>)
            : null;
        const sectionList = Array.isArray(sectionsWrapper?.results)
          ? (sectionsWrapper.results as Array<Record<string, unknown>>)
          : [];
        for (const sec of sectionList) {
          if (sec.status !== "present") {
            continue;
          }
          const field = String(sec.field ?? "");
          const contentWrapper =
            typeof sec.content === "object" && sec.content !== null
              ? (sec.content as Record<string, unknown>)
              : null;
          const blocks = Array.isArray(contentWrapper?.results)
            ? (contentWrapper.results as Array<Record<string, unknown>>)
            : [];
          if (blocks.length === 0) {
            continue;
          }
          const key = `label:${setId.toLowerCase()}:${field}`;
          if (seenKeys.has(key)) {
            continue;
          }
          seenKeys.add(key);
          const truncated = blocks.some((b) => Boolean(b.truncated));
          const text =
            field === "adverse_reactions_table"
              ? blocks
                  .map((b, idx) =>
                    typeof b.text === "string"
                      ? `表 ${idx + 1}：${summarizeHtmlTable(b.text)}`
                      : "",
                  )
                  .filter(Boolean)
                  .join("\n")
              : blocks
                  .map((b) => (typeof b.text === "string" ? b.text : ""))
                  .filter(Boolean)
                  .join("\n\n");
          excerpts.push({
            id: `${setId} · ${field}`,
            citationKey: setId,
            toolName: "get_label_section",
            sourceType: "label",
            title: labelTitle,
            section: field,
            text,
            url: `https://dailymed.nlm.nih.gov/dailymed/drugInfo.cfm?setid=${encodeURIComponent(setId)}`,
            truncated,
          });
        }
      }
    }
  }

  return excerpts;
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

function citationMatchesExcerpt(
  citationId: string,
  excerpt: ToolExcerptMatch,
): boolean {
  const needle = citationId.toLowerCase();
  const key = excerpt.citationKey.toLowerCase();
  const id = excerpt.id.toLowerCase();
  if (key === needle || id === needle) {
    return true;
  }
  const pmidDigits = needle.startsWith("pmid:")
    ? needle.slice(5)
    : needle.startsWith("pubmed:")
      ? needle.split(":")[1]
      : null;
  if (
    pmidDigits !== null &&
    (key === `pmid:${pmidDigits}` ||
      key === pmidDigits ||
      key.startsWith(`pubmed:${pmidDigits}:`))
  ) {
    return true;
  }
  if (needle.startsWith("label:") && key !== "" && needle.includes(key)) {
    return true;
  }
  return false;
}

/**
 * Resolve a clicked citation ID to both structured AE records and raw excerpts
 * stored in successful lit-mcp ToolMessages from thread history and live runs.
 */
export function findCitationProvenance(
  citationId: string,
  aeComparison: AEComparisonPayload | null,
  messages: HistoryMessage[],
  liveRun: LiveRunState | null = null,
): CitationProvenance {
  const aeRecords =
    aeComparison === null
      ? []
      : aeComparison.records.filter((record) =>
          citationMatchesRecord(citationId, record),
        );
  const toolExcerpts = extractLiteratureExcerpts(messages, liveRun).filter(
    (excerpt) => citationMatchesExcerpt(citationId, excerpt),
  );
  return { citationId, aeRecords, toolExcerpts };
}

export interface PartitionedPairs {
  conflicts: PairFinding[];
  primaryDifferences: PairFinding[];
  secondaryDifferences: PairFinding[];
  consistent: PairFinding[];
}

function isPrimaryDifference(
  pair: PairFinding,
  matchingIds: Set<string>,
): boolean {
  const leftIn = matchingIds.has(pair.left_id);
  const rightIn = matchingIds.has(pair.right_id);
  return (
    (leftIn && rightIn) ||
    ((leftIn || rightIn) && !pair.reasons.includes("trial"))
  );
}

/**
 * Partition pairwise AE findings so the UI expands conflicts and primary
 * in-scope / same-trial differences first while folding secondary cross-trial
 * or out-of-scope pairs behind a toggle.
 */
export function partitionComparabilityPairs(
  comparison: Pick<AEComparisonPayload, "pairs" | "matching_ids">,
): PartitionedPairs {
  const matchingIds = new Set(comparison.matching_ids);
  const conflicts: PairFinding[] = [];
  const consistent: PairFinding[] = [];
  const nonComparable: PairFinding[] = [];

  for (const pair of comparison.pairs) {
    if (pair.verdict === "conflict") {
      conflicts.push(pair);
    } else if (pair.verdict === "consistent") {
      consistent.push(pair);
    } else {
      nonComparable.push(pair);
    }
  }

  const hasPrimary = nonComparable.some((pair) =>
    isPrimaryDifference(pair, matchingIds),
  );
  const primaryDifferences: PairFinding[] = [];
  const secondaryDifferences: PairFinding[] = [];

  for (const pair of nonComparable) {
    const leftIn = matchingIds.has(pair.left_id);
    const rightIn = matchingIds.has(pair.right_id);
    if (!leftIn && !rightIn) {
      secondaryDifferences.push(pair);
    } else if (hasPrimary && !isPrimaryDifference(pair, matchingIds)) {
      secondaryDifferences.push(pair);
    } else {
      primaryDifferences.push(pair);
    }
  }

  return { conflicts, primaryDifferences, secondaryDifferences, consistent };
}
