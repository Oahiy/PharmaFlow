import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  buildForestPlotModel,
  findCitationProvenance,
  highlightQuoteNumbers,
} from "../evidence.ts";
import type { AEComparisonPayload, HistoryMessage } from "../../types/api.ts";

const SAMPLE_COMPARISON: AEComparisonPayload = {
  query: {
    drugs: ["sotorasib", "adagrasib"],
    terms: [],
    indication: "NSCLC",
    phase: "PHASE3",
    severity: "grade_3_or_higher",
    attribution: "treatment_related",
  },
  records: [
    {
      evidence_id: "ae-1111111111",
      drug: "sotorasib",
      combination_with: [],
      source_type: "pubmed",
      source_id: "PMID:36764316",
      trial_id: "NCT04303780",
      trial_name: "CodeBreaK 200",
      phase: "PHASE3",
      indication: "NSCLC",
      arm: "sotorasib group",
      dose: "960 mg once daily",
      sample_size: 169,
      term: null,
      severity: "grade_3_or_higher",
      attribution: "treatment_related",
      affected: 56,
      percent: 33,
      quote:
        "Grade 3 or worse treatment-related adverse events occurred in 56 (33%) of 169 patients in the sotorasib group.",
      rate: 56 / 169,
      interval_95: [0.2649, 0.4054],
    },
    {
      evidence_id: "ae-2222222222",
      drug: "sotorasib",
      combination_with: [],
      source_type: "trial",
      source_id: "NCT04303780",
      trial_id: "NCT04303780",
      trial_name: "CodeBreaK 200",
      phase: "PHASE3",
      indication: "NSCLC",
      arm: "AMG 510",
      dose: "960 mg once daily",
      sample_size: 169,
      term: null,
      severity: "serious",
      attribution: "all_cause",
      affected: 91,
      percent: null,
      quote: "Serious adverse events: 91/169 in AMG 510.",
      rate: 91 / 169,
      interval_95: [0.4633, 0.6121],
    },
  ],
  matching_ids: ["ae-1111111111"],
  pairs: [
    {
      drug: "sotorasib",
      term_key: null,
      left_id: "ae-1111111111",
      right_id: "ae-2222222222",
      reasons: ["severity", "attribution"],
      intervals_overlap: false,
      verdict: "not_comparable",
    },
  ],
  gaps: [],
  head_to_head_trials: [],
  incomplete_trial_tables: [],
  discarded: [],
};

describe("buildForestPlotModel", () => {
  it("maps Wilson intervals, scope flags, and dynamic axis ticks", () => {
    const model = buildForestPlotModel(SAMPLE_COMPARISON);
    assert.equal(model.rows.length, 2);
    assert.equal(model.rows[0].inScope, true);
    assert.equal(model.rows[1].inScope, false);
    assert.equal(model.rows[0].hasConflict, false);
    assert.equal(model.axisMaxPercent, 70);
    assert.deepEqual(model.ticks, [0, 20, 40, 60, 70]);
    assert.deepEqual(model.drugs, ["sotorasib"]);
  });

  it("marks both sides of a conflict pair", () => {
    const withConflict: AEComparisonPayload = {
      ...SAMPLE_COMPARISON,
      pairs: [
        {
          ...SAMPLE_COMPARISON.pairs[0],
          reasons: [],
          verdict: "conflict",
        },
      ],
    };
    const model = buildForestPlotModel(withConflict);
    assert.equal(model.rows[0].hasConflict, true);
    assert.equal(model.rows[1].hasConflict, true);
  });
});

describe("highlightQuoteNumbers", () => {
  it("highlights numerator, denominator, and reported percentage tokens", () => {
    const parts = highlightQuoteNumbers(
      SAMPLE_COMPARISON.records[0].quote,
      SAMPLE_COMPARISON.records[0],
    );
    const highlighted = parts
      .filter((part) => part.highlighted)
      .map((part) => part.text);
    assert.deepEqual(highlighted, ["56", "33%", "169"]);
  });
});

describe("findCitationProvenance", () => {
  it("resolves both structured AE records and raw search_evidence tool chunks", () => {
    const messages: HistoryMessage[] = [
      {
        role: "tool",
        name: "search_evidence",
        tool_call_id: "t1",
        status: "success",
        content: JSON.stringify([
          {
            type: "text",
            text: JSON.stringify({
              results: [
                {
                  citation_id: "pubmed:36764316:2",
                  source_type: "pubmed",
                  source_id: "36764316",
                  title: "Sotorasib versus docetaxel (CodeBreaK 200)",
                  section: "FINDINGS",
                  text: "Grade 3 or worse TRAEs occurred in 56 (33%) of 169 patients.",
                  url: "https://pubmed.ncbi.nlm.nih.gov/36764316/",
                },
              ],
            }),
          },
        ]),
      },
    ];

    const result = findCitationProvenance(
      "pubmed:36764316:2",
      SAMPLE_COMPARISON,
      messages,
    );
    assert.equal(result.aeRecords.length, 1);
    assert.equal(result.aeRecords[0].source_id, "PMID:36764316");
    assert.equal(result.toolExcerpts.length, 1);
    assert.equal(result.toolExcerpts[0].section, "FINDINGS");
    assert.equal(result.toolExcerpts[0].truncated, false);
  });
});
