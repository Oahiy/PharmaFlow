"""Typed molecular approval and post-approval comparison payloads."""

from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    model_validator,
)

from mcp_servers.chem.models import (
    AnalogCandidate,
    DruglikeMolecule,
    LipinskiThresholds,
    MoleculeProperties,
)
from mcp_servers.chem.smiles import parse_smiles

from .templates import ScreeningTemplate


class ProposedAnalog(AnalogCandidate):
    """An enumerated analog with the model's recommendation status."""

    recommended: bool


class ApprovalInterrupt(BaseModel):
    """The parent, ranked analogs and defaults shown to the approver."""

    parent: MoleculeProperties
    analogs: list[ProposedAnalog] = Field(min_length=1)
    rationale: str | None
    suggested_template: ScreeningTemplate
    validation_error: str | None = None


def _validate_approved_smiles(smiles: str) -> str:
    if "\n" in smiles or "\r" in smiles or parse_smiles(smiles) is None:
        raise ValueError(f"非法 SMILES：{smiles!r}")
    return smiles


class ApprovalDecision(BaseModel):
    """Final SMILES submitted by the approver and an optional confirmed template."""

    model_config = ConfigDict(extra="forbid")

    approved_smiles: list[Annotated[str, AfterValidator(_validate_approved_smiles)]] = (
        Field(min_length=1)
    )
    save_template: bool = False
    template: ScreeningTemplate | None = None

    @model_validator(mode="after")
    def check_template(self) -> Self:
        if self.save_template != (self.template is not None):
            raise ValueError(
                "save_template 为 true 时必须提供 template，为 false 时须省略或传 null。"
            )
        return self


class ApprovedAnalog(MoleculeProperties, DruglikeMolecule):
    """Fresh descriptors and screening results for a human-approved SMILES."""

    delta_logp: FiniteFloat
    edited: bool


class AnalogComparison(BaseModel):
    """Before-and-after properties and the thresholds used after approval."""

    parent: MoleculeProperties
    approved: list[ApprovedAnalog]
    thresholds: LipinskiThresholds
