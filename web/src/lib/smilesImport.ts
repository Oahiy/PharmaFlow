export const MAX_PASTED_ROWS = 5000;

export const SAMPLE_CSV_TEMPLATE = [
  "molecule_chembl_id,smiles",
  "ASPIRIN,CC(=O)Oc1ccccc1C(=O)O",
  "CAFFEINE,Cn1cnc2c1c(=O)n(C)c(=O)n2C",
  "IBUPROFEN,CC(C)Cc1ccc(C(C)C(=O)O)cc1",
  "LEAD_HIGH_LOGP,CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1",
  "ETHANOL,CCO",
].join("\n") + "\n";

export const SAMPLE_PASTE_TEXT = [
  "ASPIRIN,CC(=O)Oc1ccccc1C(=O)O",
  "CAFFEINE,Cn1cnc2c1c(=O)n(C)c(=O)n2C",
  "IBUPROFEN,CC(C)Cc1ccc(C(C)C(=O)O)cc1",
  "LEAD_HIGH_LOGP,CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1",
].join("\n");

export interface ParsedSmilesCsv {
  csv: string;
  rowCount: number;
}

function escapeCsvCell(value: string): string {
  if (/[",\r\n]/.test(value)) {
    return `"${value.replace(/"/g, '""')}"`;
  }
  return value;
}

function splitLine(line: string): string[] {
  if (line.includes("\t")) {
    return line.split("\t").map((part) => part.trim());
  }
  if (line.includes(",")) {
    return line.split(",").map((part) => part.trim());
  }
  return line.split(/\s+/).filter(Boolean);
}

/**
 * Convert pasted SMILES lines (either one SMILES per line, `ID,SMILES`,
 * tab/space-separated pairs, or a simple CSV/TSV with a `smiles` header)
 * into a UTF-8 CSV matching the backend upload schema.
 */
export function parsePastedSmilesToCsv(raw: string): ParsedSmilesCsv {
  const lines = raw
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter((line) => line.length > 0 && !line.startsWith("#"));

  if (lines.length === 0) {
    throw new Error("请至少粘贴 1 条 SMILES。");
  }

  const firstParts = splitLine(lines[0]);
  const smilesColIndex = firstParts.findIndex(
    (col) => col.toLowerCase() === "smiles",
  );

  if (smilesColIndex !== -1) {
    const headers = firstParts.map((col, idx) =>
      idx === smilesColIndex ? "smiles" : col,
    );
    const dataLines = lines.slice(1);
    if (dataLines.length === 0) {
      throw new Error("检测到表头行，但缺少分子数据行。");
    }
    if (dataLines.length > MAX_PASTED_ROWS) {
      throw new Error(`最多支持粘贴 ${MAX_PASTED_ROWS} 条分子。`);
    }
    const rows: string[] = [headers.map(escapeCsvCell).join(",")];
    dataLines.forEach((line, index) => {
      const parts = splitLine(line);
      if (parts.length !== headers.length) {
        throw new Error(
          `第 ${index + 2} 行列数（${parts.length}）与表头（${headers.length}）不一致。`,
        );
      }
      if (!parts[smilesColIndex]) {
        throw new Error(`第 ${index + 2} 行的 smiles 列为空。`);
      }
      rows.push(parts.map(escapeCsvCell).join(","));
    });
    return { csv: rows.join("\n") + "\n", rowCount: dataLines.length };
  }

  if (lines.length > MAX_PASTED_ROWS) {
    throw new Error(`最多支持粘贴 ${MAX_PASTED_ROWS} 条分子。`);
  }

  const rows: string[] = ["molecule_chembl_id,smiles"];
  lines.forEach((line, index) => {
    const parts = splitLine(line);
    if (parts.length === 1) {
      const id = `MOL_${String(index + 1).padStart(3, "0")}`;
      rows.push(`${escapeCsvCell(id)},${escapeCsvCell(parts[0])}`);
      return;
    }
    if (parts.length === 2) {
      const [id, smiles] = parts;
      if (!smiles) {
        throw new Error(`第 ${index + 1} 行缺少 SMILES。`);
      }
      const resolvedId = id || `MOL_${String(index + 1).padStart(3, "0")}`;
      rows.push(`${escapeCsvCell(resolvedId)},${escapeCsvCell(smiles)}`);
      return;
    }
    throw new Error(
      `第 ${index + 1} 行包含 ${parts.length} 列，请使用「SMILES」或「分子ID,SMILES」格式，或在首行提供含 smiles 的表头。`,
    );
  });

  return { csv: rows.join("\n") + "\n", rowCount: lines.length };
}
