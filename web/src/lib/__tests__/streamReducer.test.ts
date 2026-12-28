import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  createInitialLiveRun,
  filterHistoryDuringLiveRun,
  reduceLiveRun,
} from "../streamReducer.ts";
import type { HistoryMessage, WorkbenchSSEEvent } from "../../types/api.ts";

describe("reduceLiveRun", () => {
  it("tracks parallel branches, tools, critic retry loop, tokens, and completion", () => {
    const events: WorkbenchSSEEvent[] = [
      { event: "node", data: { node: "Planner" } },
      {
        event: "plan",
        data: {
          tasks: [
            {
              id: "lit_1",
              kind: "lit",
              goal: "检索三期试验不良事件",
              tools: ["search_evidence"],
            },
            {
              id: "mol_1",
              kind: "mol",
              goal: "筛选候选分子",
              tools: ["filter_druglike"],
            },
          ],
          ae_query: null,
          recalled_template: {
            target: "KRAS G12C",
            thresholds: {
              max_mw: 620,
              max_logp: 5,
              max_hbd: 5,
              max_hba: 10,
              max_violations: 1,
            },
            search_terms: ["CodeBreaK 200"],
          },
        },
      },
      { event: "node", data: { node: "LitResearcher", subtask_id: "lit_1" } },
      { event: "node", data: { node: "MolAnalyst", subtask_id: "mol_1" } },
      {
        event: "tool_call",
        data: {
          subtask_id: "lit_1",
          tool_name: "search_evidence",
          tool_call_id: "c1",
          args: { request: { query: "CodeBreaK 200" } },
        },
      },
      {
        event: "tool_call",
        data: {
          subtask_id: "mol_1",
          tool_name: "filter_druglike",
          tool_call_id: "c2",
          args: { request: { dataset_id: "candidates" } },
        },
      },
      {
        event: "tool_result",
        data: {
          subtask_id: "mol_1",
          tool_name: "filter_druglike",
          tool_call_id: "c2",
          status: "success",
          output: '{"passed_count":35}',
        },
      },
      { event: "node", data: { node: "finalize", subtask_id: "mol_1" } },
      {
        event: "tool_result",
        data: {
          subtask_id: "lit_1",
          tool_name: "search_evidence",
          tool_call_id: "c1",
          status: "success",
          output: '{"results":[]}',
        },
      },
      { event: "node", data: { node: "finalize", subtask_id: "lit_1" } },
      {
        event: "critic",
        data: {
          node: "Critic",
          passed: false,
          critique_passes: 1,
          will_retry: true,
          issues: [
            {
              subtask_id: "lit_1",
              kind: "unverified_ids",
              ids: ["PMID:99999999"],
              detail: "lit_1 的引用未出现在工具结果中（PMID:99999999）",
            },
          ],
          ae_comparison: null,
        },
      },
      {
        event: "critic",
        data: {
          node: "Critic",
          passed: true,
          critique_passes: 2,
          will_retry: false,
          issues: [],
          ae_comparison: null,
        },
      },
      { event: "node", data: { node: "Reporter" } },
      { event: "token", data: { content: "已完成" } },
      { event: "token", data: { content: "汇总。" } },
      {
        event: "done",
        data: { thread_id: "t-1", final_response: "已完成汇总。" },
      },
    ];

    let state = createInitialLiveRun("并行测试", "candidates");
    for (const ev of events) {
      state = reduceLiveRun(state, ev);
    }

    assert.equal(state.phase, "done");
    assert.equal(state.finalResponse, "已完成汇总。");
    assert.equal(state.streamedText, "已完成汇总。");
    assert.deepEqual(state.branchOrder, ["lit_1", "mol_1"]);
    assert.equal(state.branches.lit_1.status, "done");
    assert.equal(state.branches.mol_1.tools[0].status, "success");
    assert.equal(state.plan?.recalled_template?.target, "KRAS G12C");
    assert.equal(state.critiques.length, 2);
    assert.equal(state.critiques[0].will_retry, true);
    assert.equal(state.critiques[1].passed, true);
  });

  it("transitions to awaiting_approval on interrupt", () => {
    let state = createInitialLiveRun("分子改造");
    state = reduceLiveRun(state, {
      event: "node",
      data: { node: "approve_analogs", subtask_id: "mol" },
    });
    assert.equal(state.branches.mol.status, "awaiting_approval");

    state = reduceLiveRun(state, {
      event: "interrupt",
      data: {
        thread_id: "t-2",
        interrupt_id: "int-1",
        proposal: {
          parent: {
            smiles: "Cc1ccccc1",
            molecule_chembl_id: null,
            mw: 92.14,
            logp: 2.0,
            hbd: 0,
            hba: 0,
            tpsa: 0,
            qed: 0.46,
          },
          analogs: [],
          rationale: "优先引入氮原子",
          suggested_template: {
            target: "KRAS G12C",
            thresholds: {
              max_mw: 500,
              max_logp: 5,
              max_hbd: 5,
              max_hba: 10,
              max_violations: 0,
            },
            search_terms: [],
          },
          validation_error: null,
        },
      },
    });

    assert.equal(state.phase, "awaiting_approval");
    assert.equal(state.pendingApproval?.interrupt_id, "int-1");
  });
});

describe("filterHistoryDuringLiveRun", () => {
  const history: HistoryMessage[] = [
    { role: "human", content: "第一轮问题" },
    { role: "ai", content: "第一轮回答", tool_calls: [], invalid_tool_calls: [] },
    { role: "human", content: "第二轮并发问题" },
    {
      role: "ai",
      content: "",
      tool_calls: [{ id: "c1", name: "search_evidence", args: {} }],
      invalid_tool_calls: [],
    },
  ];

  it("trims the trailing incomplete turn when switching back to a live running thread", () => {
    const live = createInitialLiveRun("第二轮并发问题");
    const visible = filterHistoryDuringLiveRun(history, true, live);
    assert.equal(visible.length, 2);
    assert.equal(visible[0].role, "human");
    assert.equal(visible[1].role, "ai");
  });

  it("preserves full history when resuming an approval or when no live run is active", () => {
    const resumeLive = {
      ...createInitialLiveRun(null),
      phase: "running" as const,
    };
    assert.equal(filterHistoryDuringLiveRun(history, true, resumeLive).length, 4);
    assert.equal(filterHistoryDuringLiveRun(history, true, null).length, 4);
    assert.equal(
      filterHistoryDuringLiveRun(
        history,
        false,
        createInitialLiveRun("第二轮并发问题"),
      ).length,
      4,
    );
  });
});
