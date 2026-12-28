"""RDKit 2D SVG rendering, MCS diff highlighting, and live molecule preview."""

from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, FiniteFloat
from rdkit import Chem
from rdkit.Chem import rdDepictor, rdFMCS
from rdkit.Chem.Draw import rdMolDraw2D

from mcp_servers.chem.models import (
    DruglikeInput,
    DruglikeMolecule,
    LipinskiThresholds,
    MoleculeInput,
    MoleculeProperties,
)
from mcp_servers.chem.smiles import parse_smiles
from mcp_servers.chem.tools import compute_properties, filter_druglike

_MCS_TIMEOUT_SECONDS = 2
_HIGHLIGHT_COLOUR = (0.12, 0.68, 0.52, 0.34)


def _validate_single_molecule(smiles: str) -> str:
    if "\n" in smiles or "\r" in smiles:
        raise ValueError(f"参考母核 SMILES 不可包含换行符：{smiles!r}")
    mol = parse_smiles(smiles)
    if mol is None or len(Chem.GetMolFrags(mol)) != 1:
        raise ValueError(f"参考母核 SMILES 无效或包含多片段：{smiles!r}")
    return Chem.MolToSmiles(mol)


ReferenceSmiles = Annotated[str, AfterValidator(_validate_single_molecule)]


class MoleculePreviewRequest(BaseModel):
    """Live validation, descriptor calculation, and 2D SVG preview request."""

    model_config = ConfigDict(extra="forbid")

    smiles: str = Field(min_length=1)
    reference_smiles: ReferenceSmiles | None = None
    thresholds: LipinskiThresholds = Field(default_factory=LipinskiThresholds)
    width: int = Field(default=320, ge=120, le=800)
    height: int = Field(default=220, ge=100, le=600)


class MoleculePreview(BaseModel):
    """Validation status, 2D SVG (with optional MCS diff highlight), and descriptors."""

    valid: bool
    error: str | None = None
    canonical_smiles: str | None = None
    svg: str | None = None
    properties: MoleculeProperties | None = None
    delta_logp: FiniteFloat | None = None
    screening: DruglikeMolecule | None = None
    highlighted_atoms: list[int] = Field(default_factory=list)


class BatchSvgRequest(BaseModel):
    """Render 2D SVGs for a batch of SMILES, optionally aligned to a parent scaffold."""

    model_config = ConfigDict(extra="forbid")

    smiles: list[str] = Field(min_length=1, max_length=100)
    reference_smiles: ReferenceSmiles | None = None
    width: int = Field(default=260, ge=120, le=600)
    height: int = Field(default=180, ge=100, le=500)


class MoleculeSvgItem(BaseModel):
    """One rendered 2D structure SVG or parse failure in input order."""

    smiles: str
    valid: bool
    canonical_smiles: str | None = None
    svg: str | None = None
    highlighted_atoms: list[int] = Field(default_factory=list)


class BatchSvgResponse(BaseModel):
    """Rendered SVG batch matching the requested input order."""

    items: list[MoleculeSvgItem]


def _render_svg(
    mol: Chem.Mol,
    reference: Chem.Mol | None,
    *,
    width: int,
    height: int,
) -> tuple[str, list[int]]:
    drawing_mol = Chem.Mol(mol)
    diff_atoms: list[int] = []
    diff_bonds: list[int] = []

    if reference is not None and Chem.MolToSmiles(drawing_mol) != Chem.MolToSmiles(
        reference
    ):
        mcs = rdFMCS.FindMCS(
            [reference, drawing_mol],
            timeout=_MCS_TIMEOUT_SECONDS,
            ringMatchesRingOnly=True,
            completeRingsOnly=False,
        )
        if mcs.numAtoms >= 2:
            query = Chem.MolFromSmarts(mcs.smartsString)
            assert query is not None
            aligned_ref = Chem.Mol(reference)
            rdDepictor.Compute2DCoords(aligned_ref)
            rdDepictor.GenerateDepictionMatching2DStructure(
                drawing_mol, aligned_ref, refPatt=query
            )
            matched = set(drawing_mol.GetSubstructMatch(query))
            diff_atoms = [
                index
                for index in range(drawing_mol.GetNumAtoms())
                if index not in matched
            ]
            diff_bonds = [
                bond.GetIdx()
                for bond in drawing_mol.GetBonds()
                if bond.GetBeginAtomIdx() not in matched
                or bond.GetEndAtomIdx() not in matched
            ]
        else:
            rdDepictor.Compute2DCoords(drawing_mol)
    else:
        rdDepictor.Compute2DCoords(drawing_mol)

    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    options = drawer.drawOptions()
    options.clearBackground = False
    options.padding = 0.08
    options.bondLineWidth = 1.6
    options.setHighlightColour(_HIGHLIGHT_COLOUR)
    rdMolDraw2D.PrepareAndDrawMolecule(
        drawer,
        drawing_mol,
        highlightAtoms=diff_atoms,
        highlightBonds=diff_bonds,
    )
    drawer.FinishDrawing()
    return drawer.GetDrawingText(), diff_atoms


def preview_molecule(request: MoleculePreviewRequest) -> MoleculePreview:
    """Validate one SMILES, render its 2D SVG, and compute descriptors and screening."""
    if "\n" in request.smiles or "\r" in request.smiles:
        return MoleculePreview(
            valid=False, error=f"SMILES 不可包含换行符：{request.smiles!r}"
        )
    mol = parse_smiles(request.smiles)
    if mol is None:
        return MoleculePreview(
            valid=False, error=f"无法解析 SMILES：{request.smiles!r}"
        )
    if len(Chem.GetMolFrags(mol)) != 1:
        return MoleculePreview(
            valid=False, error="请输入单一连通分子结构（不含盐或游离片段）。"
        )

    canonical = Chem.MolToSmiles(mol)
    (prop,) = compute_properties(MoleculeInput(smiles=[canonical])).results
    assert isinstance(prop, MoleculeProperties)
    (screening,) = filter_druglike(
        DruglikeInput(smiles=[canonical], thresholds=request.thresholds)
    ).results
    assert isinstance(screening, DruglikeMolecule)

    ref_mol = None
    delta_logp = None
    if request.reference_smiles is not None:
        ref_mol = parse_smiles(request.reference_smiles)
        assert ref_mol is not None
        (ref_prop,) = compute_properties(
            MoleculeInput(smiles=[request.reference_smiles])
        ).results
        assert isinstance(ref_prop, MoleculeProperties)
        delta_logp = prop.logp - ref_prop.logp

    svg, highlighted_atoms = _render_svg(
        mol, ref_mol, width=request.width, height=request.height
    )
    return MoleculePreview(
        valid=True,
        canonical_smiles=canonical,
        svg=svg,
        properties=prop,
        delta_logp=delta_logp,
        screening=screening,
        highlighted_atoms=highlighted_atoms,
    )


def render_batch_svg(request: BatchSvgRequest) -> BatchSvgResponse:
    """Render 2D SVGs for a list of SMILES, marking invalid entries in place."""
    ref_mol = (
        None
        if request.reference_smiles is None
        else parse_smiles(request.reference_smiles)
    )
    items: list[MoleculeSvgItem] = []
    for raw in request.smiles:
        mol = None if ("\n" in raw or "\r" in raw) else parse_smiles(raw)
        if mol is None:
            items.append(MoleculeSvgItem(smiles=raw, valid=False))
            continue
        canonical = Chem.MolToSmiles(mol)
        svg, highlighted_atoms = _render_svg(
            mol, ref_mol, width=request.width, height=request.height
        )
        items.append(
            MoleculeSvgItem(
                smiles=raw,
                valid=True,
                canonical_smiles=canonical,
                svg=svg,
                highlighted_atoms=highlighted_atoms,
            )
        )
    return BatchSvgResponse(items=items)
