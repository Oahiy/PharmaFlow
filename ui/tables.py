"""Convert Markdown tables and structured chemistry results to DataFrames."""

import json
from collections import Counter
from collections.abc import Iterable, Iterator
from typing import Any

import pandas as pd
from markdown_it import MarkdownIt
from markdown_it.token import Token

from mcp_servers.chem.models import (
    DruglikeResult,
    EnumerateAnalogsResult,
    InvalidMolecule,
    PropertiesResult,
)

_MARKDOWN = MarkdownIt("commonmark").enable("table")
_CHEM_RESULT_MODELS = {
    "compute_properties": PropertiesResult,
    "filter_druglike": DruglikeResult,
    "enumerate_analogs": EnumerateAnalogsResult,
}
_MOLECULE_COLUMNS = {
    "rule_description": "改造规则",
    "smiles": "SMILES",
    "molecule_chembl_id": "ChEMBL ID",
    "mw": "MW (Da)",
    "logp": "LogP",
    "delta_logp": "ΔLogP",
    "tpsa": "TPSA (Å²)",
    "hbd": "HBD",
    "hba": "HBA",
    "qed": "QED",
    "lipinski_violations": "Lipinski 违规项",
    "passes_lipinski": "通过 Lipinski",
    "pains_alerts": "PAINS",
    "passes_filter": "通过筛选",
    "recommended": "推荐",
}


def _cell_text(token: Token) -> str:
    assert token.children is not None
    parts: list[str] = []
    href = None
    link_start = 0
    for child in token.children:
        match child.type:
            case "text" | "code_inline" | "html_inline" | "image":
                parts.append(child.content)
            case "link_open":
                href = child.attrGet("href")
                link_start = len(parts)
            case "link_close":
                if href is not None and href != "".join(parts[link_start:]):
                    parts.append(f" ({href})")
    return "".join(parts)


def _unique_columns(header: list[str]) -> list[str]:
    # GFM allows duplicate headings, but Streamlit's Arrow table requires unique names.
    reserved = set(header)
    counts: Counter[str] = Counter()
    columns = []
    for name in header:
        counts[name] += 1
        if counts[name] == 1:
            columns.append(name)
            continue
        label = f"{name} ({counts[name]})"
        while label in reserved:
            counts[name] += 1
            label = f"{name} ({counts[name]})"
        columns.append(label)
    return columns


def markdown_parts(text: str) -> Iterator[str | pd.DataFrame]:
    """Yield unchanged prose and fenced blocks, interleaved with GFM tables."""
    lines = text.splitlines(keepends=True)
    after_table = 0
    tokens = iter(_MARKDOWN.parse(text))
    for token in tokens:
        if token.type != "table_open":
            continue
        assert token.map is not None
        first_line, end_line = token.map
        before = "".join(lines[after_table:first_line])
        if before.strip():
            yield before
        rows: list[list[str]] = []
        for cell in tokens:
            match cell.type:
                case "tr_open":
                    rows.append([])
                case "inline":
                    rows[-1].append(_cell_text(cell))
                case "table_close":
                    break
        header, *body = rows
        yield pd.DataFrame(body, columns=_unique_columns(header))
        after_table = end_line
    suffix = "".join(lines[after_table:])
    if after_table == 0 or suffix.strip():
        yield suffix


def _molecule_table(rows: Iterable[dict[str, Any]]) -> pd.DataFrame:
    records = []
    for row in rows:
        values = {
            key: row[key]
            for key in _MOLECULE_COLUMNS
            if key in row and row[key] is not None
        }
        for key in ("lipinski_violations", "pains_alerts"):
            if key in values:
                values[key] = "、".join(values[key]) if values[key] else "无"
        records.append(values)
    table = pd.DataFrame(records)
    return table[[key for key in _MOLECULE_COLUMNS if key in table]].rename(
        columns=_MOLECULE_COLUMNS
    )


def approval_table(proposal: dict) -> pd.DataFrame:
    """Display the parent alongside the proposed analogs and recommendations."""
    return _molecule_table(
        [{"rule_description": "母核", **proposal["parent"]}, *proposal["analogs"]]
    )


def chemistry_table(
    name: str | None, output: str | list[str | dict]
) -> pd.DataFrame | None:
    """Decode successful MCP results as carried by history or SSE."""
    model = _CHEM_RESULT_MODELS.get(name)
    if model is None:
        return None
    payload = json.loads(output) if isinstance(output, str) else output
    if isinstance(payload, list):
        # FastMCP sends the JSON object in a single text block.
        (block,) = payload
        payload = json.loads(block["text"])
    result = model.model_validate(payload)
    if isinstance(result, EnumerateAnalogsResult):
        return _molecule_table(
            [
                {"rule_description": "母核", **result.parent.model_dump()},
                *(row.model_dump() for row in result.analogs),
            ]
        )
    table = _molecule_table(
        row.model_dump()
        for row in result.results
        if not isinstance(row, InvalidMolecule)
    )
    return None if table.empty else table
