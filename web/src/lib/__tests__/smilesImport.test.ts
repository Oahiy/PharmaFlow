import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  parsePastedSmilesToCsv,
  SAMPLE_CSV_TEMPLATE,
  SAMPLE_PASTE_TEXT,
} from "../smilesImport.ts";

describe("parsePastedSmilesToCsv", () => {
  it("converts plain SMILES lines with auto-generated IDs and skips comments", () => {
    const parsed = parsePastedSmilesToCsv(
      "# comment line\n\nCCO\nCC(=O)O\n",
    );
    assert.equal(parsed.rowCount, 2);
    assert.equal(
      parsed.csv,
      "molecule_chembl_id,smiles\nMOL_001,CCO\nMOL_002,CC(=O)O\n",
    );
  });

  it("supports ID,SMILES comma, tab, and whitespace pairs", () => {
    const parsed = parsePastedSmilesToCsv(
      "CMPD-1,CCO\nCMPD-2\tc1ccccc1\nCMPD-3 CC(=O)O",
    );
    assert.equal(parsed.rowCount, 3);
    assert.equal(
      parsed.csv,
      "molecule_chembl_id,smiles\nCMPD-1,CCO\nCMPD-2,c1ccccc1\nCMPD-3,CC(=O)O\n",
    );
  });

  it("normalizes an explicit header containing SMILES", () => {
    const parsed = parsePastedSmilesToCsv(
      "Name,SMILES,Series\nLeadA,CCO,S1\n",
    );
    assert.equal(parsed.rowCount, 1);
    assert.equal(parsed.csv, "Name,smiles,Series\nLeadA,CCO,S1\n");
  });

  it("validates sample template and sample paste text cleanly", () => {
    assert.equal(parsePastedSmilesToCsv(SAMPLE_CSV_TEMPLATE).rowCount, 5);
    assert.equal(parsePastedSmilesToCsv(SAMPLE_PASTE_TEXT).rowCount, 4);
  });

  it("rejects empty input and mismatched column counts", () => {
    assert.throws(() => parsePastedSmilesToCsv("  \n# only comment\n"), /至少粘贴 1 条/);
    assert.throws(() => parsePastedSmilesToCsv("smiles\n"), /缺少分子数据行/);
    assert.throws(() => parsePastedSmilesToCsv("A,B,C"), /包含 3 列/);
  });
});
