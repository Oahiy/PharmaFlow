import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { buildSessionMarkdownReport } from "../reportExport.ts";
import type { AEComparisonPayload, AnalogComparison } from "../../types/api.ts";

describe("buildSessionMarkdownReport", () => {
  it("exports conversation turns, AE provenance appendix, and analog comparison table", () => {
    const ae: AEComparisonPayload = {
      query: {
        drugs: ["sotorasib"],
        terms: [],
        indication: "NSCLC",
        phase: "PHASE3",
        severity: "grade_3_or_higher",
        attribution: "treatment_related",
      },
      records: [
        {
          evidence_id: "ae-1234567890",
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
          quote: "Grade 3 or worse TRAEs occurred in 56 (33%) of 169 patients.",
          rate: 56 / 169,
          interval_95: [0.2649, 0.4054],
        },
      ],
      matching_ids: ["ae-1234567890"],
      pairs: [],
      gaps: [],
      head_to_head_trials: [],
      incomplete_trial_tables: [],
      discarded: [],
    };

    const analog: AnalogComparison = {
      parent: {
        smiles: "Cc1ccccc1",
        molecule_chembl_id: null,
        mw: 92.14,
        logp: 1.99,
        hbd: 0,
        hba: 0,
        tpsa: 0,
        qed: 0.46,
      },
      approved: [
        {
          smiles: "CCO",
          molecule_chembl_id: null,
          mw: 46.07,
          logp: -0.001,
          hbd: 1,
          hba: 1,
          tpsa: 20.23,
          qed: 0.407,
          lipinski_violations: [],
          passes_lipinski: true,
          pains_alerts: [],
          passes_filter: true,
          delta_logp: -1.991,
          edited: true,
        },
      ],
      thresholds: {
        max_mw: 620,
        max_logp: 5,
        max_hbd: 5,
        max_hba: 10,
        max_violations: 0,
      },
    };

    const md = buildSessionMarkdownReport({
      title: "KRAS G12C 综合评估",
      threadId: "thread-001",
      userId: "researcher",
      exportedAt: "2026-12-28T00:00:00Z",
      messages: [
        {
          role: "human",
          content: "分析分子\n\n本轮候选分子数据集 dataset_id：candidates",
        },
        {
          role: "ai",
          content: "已完成临床核查与分子改造评估。",
          tool_calls: [],
          invalid_tool_calls: [],
        },
      ],
      aeComparison: ae,
      analogComparisons: [analog],
      chemistry: {
        molecules: [],
        parentSmiles: "Cc1ccccc1",
        screeningSummary: {
          totalCount: 50,
          passedCount: 35,
          invalidCount: 0,
          painsCount: 2,
        },
        derivedDatasetIds: ["upload_derived_xyz"],
        sandboxRuns: [],
        allArtifacts: [],
      },
    });

    assert.ok(md.includes("# KRAS G12C 综合评估"));
    assert.ok(md.includes("> 绑定数据集：`candidates`"));
    assert.ok(md.includes("## 附录 A：临床安全性证据核查与引句溯源"));
    assert.ok(md.includes("PMID:36764316"));
    assert.ok(md.includes("## 附录 B：人工审批分子改造前后性质对比"));
    assert.ok(md.includes("| 人工编辑后批准 | `CCO` |"));
    assert.ok(md.includes("## 附录 C：候选分子筛选概览"));
    assert.ok(md.includes("`upload_derived_xyz`"));
    assert.ok(md.includes("Research Use Only"));
  });
});
