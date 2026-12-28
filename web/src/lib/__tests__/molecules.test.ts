import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  extractChemistryWorkspace,
  filterAndSortMolecules,
  moleculesToCsv,
} from "../molecules.ts";
import type { HistoryMessage } from "../../types/api.ts";

describe("extractChemistryWorkspace", () => {
  it("merges filter_druglike and compute_properties results, derived IDs, and sandbox self-healing runs", () => {
    const messages: HistoryMessage[] = [
      {
        role: "tool",
        name: "filter_druglike",
        tool_call_id: "c-filter",
        status: "success",
        content: JSON.stringify({
          total_count: 3,
          passed_count: 1,
          results: [
            {
              smiles: "CCO",
              molecule_chembl_id: "CHEMBL1",
              lipinski_violations: [],
              passes_lipinski: true,
              pains_alerts: [],
              passes_filter: true,
            },
            {
              smiles: "O=C1C=CC(=O)C=C1",
              molecule_chembl_id: "CHEMBL2",
              lipinski_violations: [],
              passes_lipinski: true,
              pains_alerts: ["quinone_A(370)"],
              passes_filter: false,
            },
            {
              smiles: "not-a-smiles",
              molecule_chembl_id: "CHEMBL3",
              error: "invalid_smiles",
            },
          ],
        }),
      },
      {
        role: "tool",
        name: "compute_properties",
        tool_call_id: "c-props",
        status: "success",
        content: JSON.stringify({
          results: [
            {
              smiles: "CCO",
              molecule_chembl_id: "CHEMBL1",
              mw: 46.069,
              logp: -0.001,
              tpsa: 20.23,
              hbd: 1,
              hba: 1,
              qed: 0.407,
            },
            {
              smiles: "O=C1C=CC(=O)C=C1",
              molecule_chembl_id: "CHEMBL2",
              mw: 108.096,
              logp: 0.25,
              tpsa: 34.14,
              hbd: 0,
              hba: 2,
              qed: 0.45,
            },
          ],
        }),
      },
      {
        role: "tool",
        name: "export_properties",
        tool_call_id: "c-export",
        status: "success",
        content: JSON.stringify({
          dataset_id: "upload_derived_abc123",
          columns: ["smiles", "mw", "qed"],
          row_count: 2,
          invalid_rows: [{ row: 3, error: "invalid_smiles" }],
        }),
      },
      {
        role: "ai",
        content: "",
        tool_calls: [
          {
            id: "py-1",
            name: "run_python",
            args: {
              request: {
                code: "print(df['QED'])",
                dataset_ids: ["upload_derived_abc123"],
              },
            },
          },
        ],
        invalid_tool_calls: [],
      },
      {
        role: "tool",
        name: "run_python",
        tool_call_id: "py-1",
        status: "error",
        content: JSON.stringify({
          stdout: "",
          stderr: "KeyError: 'QED'",
          exit_code: 1,
          error: { kind: "code", message: "请修正列名" },
          files: [],
        }),
      },
      {
        role: "ai",
        content: "",
        tool_calls: [
          {
            id: "py-2",
            name: "run_python",
            args: {
              request: {
                code: "print(df['qed'])",
                dataset_ids: ["upload_derived_abc123"],
              },
            },
          },
        ],
        invalid_tool_calls: [],
      },
      {
        role: "tool",
        name: "run_python",
        tool_call_id: "py-2",
        status: "success",
        content: JSON.stringify({
          stdout: "done\n",
          stderr: "",
          exit_code: 0,
          error: null,
          files: [
            {
              filename: "mw-logp.png",
              size_bytes: 12345,
              media_type: "image/png",
            },
          ],
        }),
        files: [
          {
            artifact_id: "art-1",
            filename: "mw-logp.png",
            size_bytes: 12345,
            media_type: "image/png",
          },
        ],
      },
    ];

    const workspace = extractChemistryWorkspace(messages, []);
    assert.equal(workspace.molecules.length, 3);
    assert.equal(workspace.molecules[0].mw, 46.069);
    assert.equal(workspace.molecules[0].passesFilter, true);
    assert.deepEqual(workspace.molecules[1].painsAlerts, ["quinone_A(370)"]);
    assert.equal(workspace.molecules[2].valid, false);
    assert.deepEqual(workspace.screeningSummary, {
      totalCount: 3,
      passedCount: 1,
      invalidCount: 1,
      painsCount: 1,
    });
    assert.deepEqual(workspace.derivedDatasetIds, ["upload_derived_abc123"]);
    assert.equal(workspace.sandboxRuns.length, 2);
    assert.equal(workspace.sandboxRuns[0].errorKind, "code");
    assert.equal(workspace.sandboxRuns[1].status, "success");
    assert.equal(workspace.allArtifacts.length, 1);

    const onlyPains = filterAndSortMolecules(workspace.molecules, {
      search: "",
      statusFilter: "pains",
      sortBy: "index",
      sortDir: "asc",
    });
    assert.deepEqual(
      onlyPains.map((row) => row.chemblId),
      ["CHEMBL2"],
    );

    const byQedDesc = filterAndSortMolecules(workspace.molecules, {
      search: "",
      statusFilter: "all",
      sortBy: "qed",
      sortDir: "desc",
    });
    assert.deepEqual(
      byQedDesc.map((row) => row.chemblId),
      ["CHEMBL2", "CHEMBL1", "CHEMBL3"],
    );

    const csv = moleculesToCsv(byQedDesc);
    assert.ok(csv.startsWith("\uFEFFchembl_id,smiles,valid,"));
    assert.ok(csv.includes("CHEMBL2,O=C1C=CC(=O)C=C1,true,108.096,0.250"));
  });
});
