import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  extractAttachedDataset,
  splitCitationSegments,
} from "../citations.ts";

describe("splitCitationSegments", () => {
  it("extracts and normalizes PMID, NCT, pubmed chunk, and label citations", () => {
    const text =
      "主论文见 PMID 36764316（片段 pubmed:36764316:2），登记表见 nct04303780，说明书见 label:11111111-2222-3333-4444-555555555555:adverse_reactions:0。";
    const segments = splitCitationSegments(text);
    const citations = segments
      .filter((seg) => seg.type === "citation")
      .map((seg) => seg.citation);

    assert.deepEqual(
      citations.map((item) => [item.kind, item.canonicalId]),
      [
        ["pmid", "PMID:36764316"],
        ["pubmed_chunk", "pubmed:36764316:2"],
        ["nct", "NCT04303780"],
        [
          "label_chunk",
          "label:11111111-2222-3333-4444-555555555555:adverse_reactions:0",
        ],
      ],
    );
  });

  it("leaves plain prose untouched when no citations exist", () => {
    assert.deepEqual(splitCitationSegments("普通分子分析结论"), [
      { type: "text", value: "普通分子分析结论" },
    ]);
  });
});

describe("extractAttachedDataset", () => {
  it("separates user prompt from appended dataset suffix", () => {
    const raw =
      "筛选前十名候选分子\n\n本轮候选分子数据集 dataset_id：upload_abc123";
    assert.deepEqual(extractAttachedDataset(raw), {
      prompt: "筛选前十名候选分子",
      datasetId: "upload_abc123",
    });
  });

  it("returns null datasetId when no suffix is present", () => {
    assert.deepEqual(extractAttachedDataset("计算 CCO 分子量"), {
      prompt: "计算 CCO 分子量",
      datasetId: null,
    });
  });
});
