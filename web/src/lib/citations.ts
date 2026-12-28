export type CitationKind = "pubmed_chunk" | "pmid" | "nct" | "label_chunk";

export interface CitationMatch {
  raw: string;
  canonicalId: string;
  kind: CitationKind;
}

export type TextSegment =
  | { type: "text"; value: string }
  | { type: "citation"; citation: CitationMatch };

const CITATION_REGEX =
  /\b(?:pubmed:\d+:\d+|label:[0-9a-f-]{36}:[a-z0-9_]+:\d+|PMID[:\s]+\d{6,9}|NCT\d{8})\b/gi;

export function normalizeCitation(raw: string): CitationMatch {
  const lower = raw.toLowerCase();
  if (lower.startsWith("pubmed:")) {
    return { raw, canonicalId: lower, kind: "pubmed_chunk" };
  }
  if (lower.startsWith("label:")) {
    return { raw, canonicalId: lower, kind: "label_chunk" };
  }
  if (lower.startsWith("pmid")) {
    const digits = raw.replace(/[^0-9]/g, "");
    return { raw, canonicalId: `PMID:${digits}`, kind: "pmid" };
  }
  return { raw, canonicalId: raw.toUpperCase(), kind: "nct" };
}

/** Split plain text into prose chunks and clickable scientific citation badges. */
export function splitCitationSegments(text: string): TextSegment[] {
  const segments: TextSegment[] = [];
  let cursor = 0;

  for (const match of text.matchAll(CITATION_REGEX)) {
    const start = match.index;
    const raw = match[0];
    if (start > cursor) {
      segments.push({ type: "text", value: text.slice(cursor, start) });
    }
    segments.push({ type: "citation", citation: normalizeCitation(raw) });
    cursor = start + raw.length;
  }

  if (cursor < text.length) {
    segments.push({ type: "text", value: text.slice(cursor) });
  }
  return segments;
}

/** Extract the attached dataset suffix injected by api/streaming.py on user prompts. */
export function extractAttachedDataset(content: string): {
  prompt: string;
  datasetId: string | null;
} {
  const marker = "\n\n本轮候选分子数据集 dataset_id：";
  const index = content.lastIndexOf(marker);
  if (index === -1) {
    return { prompt: content, datasetId: null };
  }
  const datasetId = content.slice(index + marker.length).trim();
  if (!datasetId) {
    return { prompt: content, datasetId: null };
  }
  return { prompt: content.slice(0, index), datasetId };
}
