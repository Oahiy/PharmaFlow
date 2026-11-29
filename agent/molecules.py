"""Prepare enumerated analogs for approval and compare the approved structures."""

import re
from uuid import uuid4

from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from pydantic import BaseModel

from mcp_servers.chem.models import (
    DruglikeInput,
    DruglikeResult,
    EnumerateAnalogsResult,
    InvalidMolecule,
    LipinskiThresholds,
    MoleculeInput,
    MoleculeProperties,
    PropertiesResult,
)

from .approvals import (
    AnalogComparison,
    ApprovalDecision,
    ApprovalInterrupt,
    ApprovedAnalog,
    ProposedAnalog,
)
from .references import structured_result
from .state import ChatMessage
from .templates import DEFAULT_TARGET, ScreeningTemplate

ENUMERATE_ANALOGS = "enumerate_analogs"


def prepare_approval(
    messages: list[ChatMessage], rationale: str, recalled: ScreeningTemplate | None
) -> ApprovalInterrupt | None:
    for message in reversed(messages):
        if (
            isinstance(message, ToolMessage)
            and message.name == ENUMERATE_ANALOGS
            and message.status == "success"
        ):
            result = EnumerateAnalogsResult.model_validate(structured_result(message))
            break
    else:
        return None
    if not result.analogs:
        return None

    candidates = {row.smiles: row for row in result.analogs}
    # Recognize complete SMILES, including when they are quoted in Markdown.
    alternatives = "|".join(
        re.escape(smiles) for smiles in sorted(candidates, key=len, reverse=True)
    )
    left = r"A-Za-z0-9@+*%./\\=#:\-\[\]"
    right = left + r"("
    mentions = re.finditer(rf"(?<![{left}])(?:{alternatives})(?![{right}])", rationale)
    recommended = dict.fromkeys(match[0] for match in mentions)
    return ApprovalInterrupt(
        parent=result.parent,
        analogs=[
            ProposedAnalog(
                **candidates[smiles].model_dump(), recommended=smiles in recommended
            )
            for smiles in dict.fromkeys([*recommended, *candidates])
        ],
        rationale=rationale if rationale.strip() else None,
        suggested_template=(
            ScreeningTemplate(target=DEFAULT_TARGET, thresholds=LipinskiThresholds())
            if recalled is None
            else recalled
        ),
    )


async def _chem_result[ResultT: BaseModel](
    tool: BaseTool,
    request: BaseModel,
    result_type: type[ResultT],
    config: RunnableConfig,
) -> ResultT:
    message: ToolMessage = await tool.ainvoke(
        {
            "type": "tool_call",
            "name": tool.name,
            "args": {"request": request.model_dump(mode="json")},
            "id": f"approval-{uuid4().hex}",
        },
        config,
    )
    if message.status == "error":
        raise ValueError(f"{tool.name} 重算失败：{message.text}")
    return result_type.model_validate(structured_result(message))


async def compare_approved(
    proposal: ApprovalInterrupt,
    decision: ApprovalDecision,
    recalled: ScreeningTemplate | None,
    tools: dict[str, BaseTool],
    config: RunnableConfig,
) -> AnalogComparison:
    template = decision.template if decision.template is not None else recalled
    thresholds = LipinskiThresholds() if template is None else template.thresholds
    properties = await _chem_result(
        tools["compute_properties"],
        MoleculeInput(smiles=decision.approved_smiles),
        PropertiesResult,
        config,
    )
    screening = await _chem_result(
        tools["filter_druglike"],
        DruglikeInput(smiles=decision.approved_smiles, thresholds=thresholds),
        DruglikeResult,
        config,
    )
    enumerated = {row.smiles for row in proposal.analogs}
    approved: list[ApprovedAnalog] = []
    for smiles, values, screen in zip(
        decision.approved_smiles, properties.results, screening.results, strict=True
    ):
        if isinstance(values, InvalidMolecule) or isinstance(screen, InvalidMolecule):
            raise TypeError(
                f"chem-mcp 为已批准的 SMILES {smiles!r} 返回了无效分子结果。"
            )
        approved.append(
            ApprovedAnalog(
                **(values.model_dump() | screen.model_dump()),
                delta_logp=values.logp - proposal.parent.logp,
                edited=smiles not in enumerated,
            )
        )
    return AnalogComparison(
        parent=proposal.parent, approved=approved, thresholds=thresholds
    )


def _property_cells(row: MoleculeProperties) -> str:
    smiles = row.smiles.replace("|", r"\|")
    return (
        f"`{smiles}` | {row.mw:.2f} | {row.logp:.3f} | {row.tpsa:.2f} | "
        f"{row.hbd} | {row.hba} | {row.qed:.3f}"
    )


def render_analog_comparison(comparison: AnalogComparison) -> str:
    thresholds = comparison.thresholds
    rows = [
        "### 人工审批后的性质对比",
        "",
        (
            f"筛选阈值为 MW ≤ {thresholds.max_mw:g} Da、LogP ≤ {thresholds.max_logp:g}、"
            f"HBD ≤ {thresholds.max_hbd}、HBA ≤ {thresholds.max_hba}，"
            f"允许 {thresholds.max_violations} 项 Lipinski 违规。"
        ),
        "",
        "| 分子 | SMILES | MW (Da) | LogP | TPSA (Å²) | HBD | HBA | QED | ΔLogP | Lipinski | PAINS |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |",
        f"| 母核 | {_property_cells(comparison.parent)} | — | — | — |",
    ]
    for row in comparison.approved:
        label = "人工编辑后批准" if row.edited else "已批准"
        lipinski = "通过" if row.passes_lipinski else "未通过"
        if row.lipinski_violations:
            lipinski += f"（{', '.join(row.lipinski_violations)}）"
        pains = (
            "通过" if not row.pains_alerts else "命中 " + "、".join(row.pains_alerts)
        )
        rows.append(
            f"| {label} | {_property_cells(row)} | {row.delta_logp:+.3f} | {lipinski} | {pains} |"
        )
    return "\n".join(rows)
