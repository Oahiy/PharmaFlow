import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  buildApprovalDecisionPayload,
  buildPropertyRadar,
  createEditableCandidates,
  pointsToPolygon,
} from "../approval.ts";
import type {
  LipinskiThresholds,
  MoleculeProperties,
  ProposedAnalog,
} from "../../types/api.ts";

const PARENT: MoleculeProperties = {
  smiles: "CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1",
  molecule_chembl_id: null,
  mw: 238.37,
  logp: 5.42,
  hbd: 0,
  hba: 0,
  tpsa: 0,
  qed: 0.62,
};

const TARGET: MoleculeProperties = {
  smiles: "COc1ccc(-c2ccc(O)cc2)cc1",
  molecule_chembl_id: null,
  mw: 200.24,
  logp: 3.06,
  hbd: 1,
  hba: 2,
  tpsa: 29.46,
  qed: 0.78,
};

const THRESHOLDS: LipinskiThresholds = {
  max_mw: 500,
  max_logp: 5,
  max_hbd: 5,
  max_hba: 10,
  max_violations: 0,
};

describe("buildPropertyRadar", () => {
  it("normalizes all 6 descriptors and outputs valid SVG polygon coordinates", () => {
    const model = buildPropertyRadar(PARENT, TARGET, THRESHOLDS);
    assert.equal(model.metrics.length, 6);
    assert.equal(model.parentPoints.length, 6);
    assert.equal(model.targetPoints.length, 6);

    const logpMetric = model.metrics.find((m) => m.key === "logp");
    assert.ok(logpMetric !== undefined);
    assert.ok(logpMetric.targetNorm < logpMetric.parentNorm);

    const polygon = pointsToPolygon(model.targetPoints);
    assert.equal(polygon.split(" ").length, 6);
  });
});

describe("buildApprovalDecisionPayload", () => {
  const analogs: ProposedAnalog[] = [
    {
      ...TARGET,
      rule_id: "aryl_hydroxylation",
      rule_description: "芳环引入酚羟基",
      delta_logp: -2.36,
      pains_alerts: [],
      recommended: true,
    },
  ];

  it("builds a clean decision without template when saveTemplate is false", () => {
    const rows = createEditableCandidates(analogs);
    const { decision, error } = buildApprovalDecisionPayload(rows, false, {
      target: "KRAS G12C",
      thresholds: THRESHOLDS,
      search_terms: ["KRAS G12C"],
    });
    assert.equal(error, null);
    assert.deepEqual(decision, {
      approved_smiles: [TARGET.smiles],
      save_template: false,
      template: null,
    });
  });

  it("includes normalized template when saveTemplate is true and rejects invalid inputs", () => {
    const rows = createEditableCandidates(analogs);
    const withTemplate = buildApprovalDecisionPayload(rows, true, {
      target: " KRAS G12C ",
      thresholds: { ...THRESHOLDS, max_mw: 620 },
      search_terms: [" KRAS G12C ", ""],
    });
    assert.equal(withTemplate.error, null);
    assert.deepEqual(withTemplate.decision?.template, {
      target: "KRAS G12C",
      thresholds: { ...THRESHOLDS, max_mw: 620 },
      search_terms: ["KRAS G12C"],
    });

    const emptySelection = buildApprovalDecisionPayload(
      rows.map((r) => ({ ...r, selected: false })),
      false,
      { target: "KRAS G12C", thresholds: THRESHOLDS, search_terms: [] },
    );
    assert.equal(emptySelection.decision, null);
    assert.match(emptySelection.error ?? "", /至少勾选一个/);

    const newlineSmiles = buildApprovalDecisionPayload(
      [{ ...rows[0], smiles: "CCO\n" }],
      false,
      { target: "KRAS G12C", thresholds: THRESHOLDS, search_terms: [] },
    );
    assert.equal(newlineSmiles.decision, null);
    assert.match(newlineSmiles.error ?? "", /换行符/);
  });
});
