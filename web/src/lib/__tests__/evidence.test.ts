import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  buildForestPlotModel,
  extractLiteratureExcerpts,
  findCitationProvenance,
  highlightQuoteNumbers,
  partitionComparabilityPairs,
} from "../evidence.ts";
import { createInitialLiveRun } from "../streamReducer.ts";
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

  it("parses real lit-mcp schemas for openFDA labels, CT.gov AE tables, search_trials, and live runs", () => {
    const labelPayload = {
      request: { drug: "osimertinib", fields: ["warnings_and_cautions", "adverse_reactions_table"] },
      total_count: 1,
      returned_count: 1,
      results: [
        {
          set_id: "5e81b4a7-b971-45e1-9c31-29cea8c87ce7",
          effective_time: "20260914",
          brand_names: ["TAGRISSO"],
          sections: {
            total_count: 2,
            returned_count: 2,
            results: [
              {
                status: "present",
                field: "warnings_and_cautions",
                set_id: "5e81b4a7-b971-45e1-9c31-29cea8c87ce7",
                content: {
                  total_count: 1,
                  returned_count: 1,
                  results: [
                    {
                      text: "5.1 Interstitial Lung Disease (ILD)/Pneumonitis occurred in 4% of 1813 patients.",
                      original_length: 5200,
                      truncated: true,
                    },
                  ],
                },
              },
              {
                status: "present",
                field: "adverse_reactions_table",
                set_id: "5e81b4a7-b971-45e1-9c31-29cea8c87ce7",
                content: {
                  total_count: 1,
                  returned_count: 1,
                  results: [
                    {
                      text: "<table><caption>Table 8. Adverse Reactions in FLAURA</caption><tr><td>Diarrhea</td><td>58</td></tr></table>",
                      original_length: 105,
                      truncated: false,
                    },
                  ],
                },
              },
            ],
          },
        },
      ],
    };

    const trialAePayload = {
      nct_id: "NCT02296125",
      category: "all",
      term: "Diarrhoea",
      has_results: true,
      adverse_events: {
        frequencyThreshold: "5",
        timeFrame: null,
        description: null,
        groups: {
          total_count: 1,
          returned_count: 1,
          results: [
            {
              nct_id: "NCT02296125",
              group_id: "EG000",
              title: "Osimertinib 80 mg (Global Cohort)",
              dose: "80 mg QD",
              deaths_num_affected: null,
              deaths_num_at_risk: null,
              serious_num_affected: 74,
              serious_num_at_risk: 279,
              other_num_affected: 273,
              other_num_at_risk: 279,
            },
          ],
        },
        serious: {
          total_count: 1,
          matched_count: 1,
          returned_count: 1,
          results: [
            {
              nct_id: "NCT02296125",
              term: "Diarrhoea",
              stats: {
                total_count: 1,
                returned_count: 1,
                results: [{ group_id: "EG000", num_affected: 3, num_at_risk: 279 }],
              },
            },
          ],
        },
        other: null,
      },
    };

    const searchTrialsPayload = {
      request: { condition: "NSCLC", drug: "osimertinib" },
      total_count: 1,
      returned_count: 1,
      results: [
        {
          nct_id: "NCT02296125",
          title: "AZD9291 Versus Gefitinib in Untreated NSCLC (FLAURA)",
          overall_status: "COMPLETED",
          conditions: { results: ["Carcinoma, Non-Small-Cell Lung"] },
          interventions: { results: ["Osimertinib"] },
          phases: { results: ["PHASE3"] },
        },
      ],
    };

    const messages: HistoryMessage[] = [
      {
        role: "tool",
        name: "get_label_section",
        tool_call_id: "lbl-1",
        status: "success",
        content: [{ type: "text", text: JSON.stringify(labelPayload) }],
      },
      {
        role: "tool",
        name: "get_trial_adverse_events",
        tool_call_id: "ae-1",
        status: "success",
        content: [{ type: "text", text: JSON.stringify(trialAePayload) }],
      },
    ];

    const liveRun = createInitialLiveRun("核查 FLAURA");
    liveRun.standaloneTools.push({
      toolCallId: "st-1",
      toolName: "search_trials",
      subtaskId: null,
      status: "success",
      output: JSON.stringify([{ type: "text", text: JSON.stringify(searchTrialsPayload) }]),
    });

    const all = extractLiteratureExcerpts(messages, liveRun);
    assert.equal(all.length, 4);

    const labelProv = findCitationProvenance(
      "5e81b4a7-b971-45e1-9c31-29cea8c87ce7",
      null,
      messages,
      liveRun,
    );
    assert.equal(labelProv.toolExcerpts.length, 2);
    assert.equal(labelProv.toolExcerpts[0].truncated, true);
    assert.ok(labelProv.toolExcerpts[0].text.includes("1813 patients"));
    assert.ok(labelProv.toolExcerpts[1].text.includes("Table 8. Adverse Reactions in FLAURA"));
    assert.ok(labelProv.toolExcerpts[0].url?.includes("5e81b4a7-b971-45e1-9c31-29cea8c87ce7"));

    const trialProv = findCitationProvenance("NCT02296125", null, messages, liveRun);
    assert.equal(trialProv.toolExcerpts.length, 2);
    assert.ok(trialProv.toolExcerpts[0].text.includes("74/279"));
    assert.ok(trialProv.toolExcerpts[0].text.includes("3/279"));
    assert.ok(trialProv.toolExcerpts[1].text.includes("PHASE3"));
  });
});

describe("partitionComparabilityPairs", () => {
  it("keeps conflicts and primary pairs visible while folding cross-trial out-of-scope pairs", () => {
    const partitioned = partitionComparabilityPairs({
      matching_ids: ["in-1", "in-2"],
      pairs: [
        {
          drug: "osimertinib",
          term_key: "diarrhea",
          left_id: "in-1",
          right_id: "in-2",
          reasons: ["dose", "severity", "attribution"],
          intervals_overlap: true,
          verdict: "not_comparable",
        },
        {
          drug: "osimertinib",
          term_key: "diarrhea",
          left_id: "out-1",
          right_id: "in-2",
          reasons: ["dose", "trial", "phase", "indication", "severity", "attribution"],
          intervals_overlap: false,
          verdict: "not_comparable",
        },
        {
          drug: "osimertinib",
          term_key: "diarrhea",
          left_id: "out-1",
          right_id: "out-2",
          reasons: ["trial"],
          intervals_overlap: true,
          verdict: "not_comparable",
        },
        {
          drug: "osimertinib",
          term_key: "diarrhea",
          left_id: "in-1",
          right_id: "in-3",
          reasons: [],
          intervals_overlap: false,
          verdict: "conflict",
        },
      ],
    });
    assert.equal(partitioned.conflicts.length, 1);
    assert.equal(partitioned.primaryDifferences.length, 1);
    assert.equal(partitioned.secondaryDifferences.length, 2);

    const fallback = partitionComparabilityPairs({
      matching_ids: ["in-2"],
      pairs: [
        {
          drug: "osimertinib",
          term_key: "diarrhea",
          left_id: "out-1",
          right_id: "in-2",
          reasons: ["trial", "phase"],
          intervals_overlap: false,
          verdict: "not_comparable",
        },
      ],
    });
    assert.equal(fallback.primaryDifferences.length, 1);
    assert.equal(fallback.secondaryDifferences.length, 0);
  });
});
