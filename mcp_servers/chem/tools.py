"""Calculate RDKit molecular descriptors and screen for drug-likeness."""

import csv
from collections.abc import Iterable, Iterator
from io import StringIO
from typing import Literal

from rdkit import Chem
from rdkit.Chem import (
    QED,
    Crippen,
    Descriptors,
    Lipinski,
    rdChemReactions,
    rdMolDescriptors,
)
from rdkit.Chem.FilterCatalog import FilterCatalog, FilterCatalogParams

from .datasets import (
    DERIVED_PREFIX,
    PROJECT_ROOT,
    derived_directory,
    publish_dataset,
    read_dataset_csv,
    resolve_dataset,
)
from .models import (
    AnalogCandidate,
    DruglikeInput,
    DruglikeMolecule,
    DruglikeResult,
    EnumerateAnalogsInput,
    EnumerateAnalogsResult,
    ExportPropertiesInput,
    ExportPropertiesResult,
    InvalidMolecule,
    InvalidPropertyRow,
    LipinskiProperties,
    MoleculeInput,
    MoleculeProperties,
    MoleculeRecord,
    PropertiesResult,
)
from .smiles import parse_smiles

_DATA_DIR = PROJECT_ROOT / "data"
_PROPERTY_COLUMNS = [
    name
    for name in MoleculeProperties.model_fields
    if name not in MoleculeRecord.model_fields
]
_catalog_params = FilterCatalogParams()
_catalog_params.AddCatalog(FilterCatalogParams.FilterCatalogs.PAINS)
_PAINS_CATALOG = FilterCatalog(_catalog_params)
_ANALOG_RULES = tuple(
    (rule_id, description, rdChemReactions.ReactionFromSmarts(smarts))
    for rule_id, description, smarts in (
        ("aryl_ch_to_n", "芳环 CH 换为芳香 N", "[cH:1]>>[n:1]"),
        ("aryl_hydroxylation", "芳环引入酚羟基", "[cH:1]>>[c:1]O"),
        ("methyl_hydroxylation", "脂肪甲基氧化为羟甲基", "[CH3;X4:1]>>[CH2:1]O"),
        ("aryl_morpholine", "芳环引入吗啉环", "[cH:1]>>[c:1]N1CCOCC1"),
        ("aryl_carboxamide", "芳环引入甲酰胺基", "[cH:1]>>[c:1]C(=O)N"),
    )
)
for _, _, _reaction in _ANALOG_RULES:
    _reaction.Initialize()


def _load_dataset(dataset_id: str) -> tuple[list[str], list[dict[str, str]]]:
    path = resolve_dataset(dataset_id, _DATA_DIR)
    try:
        with path.open(encoding="utf-8-sig", newline="") as source:
            return read_dataset_csv(source, dataset_id)
    except FileNotFoundError as exc:
        raise ValueError(f"Unknown dataset ID: {dataset_id}") from exc
    except (OSError, UnicodeError, csv.Error) as exc:
        raise ValueError(f"Could not read CSV dataset {dataset_id}: {exc}") from exc


def _record_from_row(row: dict[str, str]) -> MoleculeRecord:
    return MoleculeRecord(
        smiles=row["smiles"], molecule_chembl_id=row.get("molecule_chembl_id") or None
    )


def _records(request: MoleculeInput) -> Iterable[MoleculeRecord]:
    if request.dataset_id is not None:
        _, rows = _load_dataset(request.dataset_id)
        return (_record_from_row(row) for row in rows)
    assert request.smiles is not None
    return (MoleculeRecord(smiles=smiles) for smiles in request.smiles)


def _molecules(
    records: Iterable[MoleculeRecord],
) -> Iterator[tuple[MoleculeRecord, Chem.Mol | None]]:
    for record in records:
        yield record, parse_smiles(record.smiles)


def _lipinski_properties(mol: Chem.Mol) -> LipinskiProperties:
    return LipinskiProperties(
        mw=Descriptors.MolWt(mol),
        logp=Crippen.MolLogP(mol),
        hbd=Lipinski.NumHDonors(mol),
        hba=Lipinski.NumHAcceptors(mol),
    )


def _properties(record: MoleculeRecord, mol: Chem.Mol) -> MoleculeProperties:
    return MoleculeProperties(
        **record.model_dump(),
        tpsa=rdMolDescriptors.CalcTPSA(mol),
        qed=QED.qed(mol),
        **_lipinski_properties(mol).model_dump(),
    )


def _pains_alerts(mol: Chem.Mol) -> list[str]:
    return [entry.GetDescription() for entry in _PAINS_CATALOG.GetMatches(mol)]


def enumerate_analogs(request: EnumerateAnalogsInput) -> EnumerateAnalogsResult:
    """Enumerate analogs using five predefined transformations that can lower LogP.

    Args:
        request: A single connected parent SMILES, a result limit, and whether
            to restrict results to analogs with lower LogP than the parent.

    Returns:
        Parent descriptors and unique canonical analogs with descriptors, LogP
        deltas, PAINS alerts and rule descriptions. Results are ranked by the
        presence of PAINS alerts, increasing LogP, decreasing QED and SMILES.
        The total counts qualifying analogs before the result limit is applied.

    Raises:
        ValueError: The parent SMILES is invalid or contains multiple fragments.
    """
    parent = parse_smiles(request.smiles)
    if parent is None or len(Chem.GetMolFrags(parent)) != 1:
        raise ValueError(f"Invalid single-molecule parent SMILES: {request.smiles!r}")
    parent_smiles = Chem.MolToSmiles(parent)
    parent_properties = _properties(MoleculeRecord(smiles=parent_smiles), parent)
    seen = {parent_smiles}
    analogs = []
    for rule_id, description, reaction in _ANALOG_RULES:
        for (product,) in reaction.RunReactants((parent,), maxProducts=0):
            if (
                Chem.SanitizeMol(product, catchErrors=True)
                != Chem.SanitizeFlags.SANITIZE_NONE
            ):
                continue
            smiles = Chem.MolToSmiles(product)
            if smiles in seen:
                continue
            mol = parse_smiles(smiles)
            if mol is None:
                continue
            seen.add(smiles)
            properties = _properties(MoleculeRecord(smiles=smiles), mol)
            delta_logp = properties.logp - parent_properties.logp
            if request.only_lower_logp and delta_logp >= 0:
                continue
            analogs.append(
                AnalogCandidate(
                    **properties.model_dump(),
                    rule_id=rule_id,
                    rule_description=description,
                    delta_logp=delta_logp,
                    pains_alerts=_pains_alerts(mol),
                )
            )
    analogs.sort(
        key=lambda row: (bool(row.pains_alerts), row.logp, -row.qed, row.smiles)
    )
    return EnumerateAnalogsResult(
        parent=parent_properties,
        analogs=analogs[: request.max_analogs],
        total_generated=len(analogs),
    )


def compute_properties(request: MoleculeInput) -> PropertiesResult:
    """Calculate RDKit molecular descriptors for a batch.

    Args:
        request: One non-empty list of SMILES or the ID of a CSV with a smiles column.

    Returns:
        MW (Da), Crippen LogP, TPSA (Å²), HBD, HBA, and QED for each molecule.
        HBD and HBA use RDKit Lipinski.NumHDonors and Lipinski.NumHAcceptors.
        All rows preserve the input order and optional molecule_chembl_id.
        Invalid SMILES have an error entry at the corresponding input position.
    """
    results: list[MoleculeProperties | InvalidMolecule] = []
    for record, mol in _molecules(_records(request)):
        if mol is None:
            results.append(InvalidMolecule(**record.model_dump()))
            continue

        results.append(_properties(record, mol))
    return PropertiesResult(results=results)


def export_properties(request: ExportPropertiesInput) -> ExportPropertiesResult:
    """Export RDKit properties for later sorting, statistics, and plotting with run_python.

    Args:
        request: The ID of a CSV dataset containing a smiles column. Original
            columns are preserved and must not conflict with the property names.

    Returns:
        The new dataset ID, columns including mw, logp, hbd, hba, tpsa and qed,
        the valid row count, and the 1-based data rows excluded for invalid SMILES.
        If there are no valid rows, the dataset ID is null and no CSV is created.
    """
    columns, rows = _load_dataset(request.dataset_id)
    conflicts = sorted(set(columns).intersection(_PROPERTY_COLUMNS))
    if conflicts:
        raise ValueError(
            f"Dataset {request.dataset_id}: existing property columns: {', '.join(conflicts)}"
        )

    columns.extend(_PROPERTY_COLUMNS)
    invalid_rows: list[InvalidPropertyRow] = []
    with StringIO(newline="") as output:
        writer = csv.DictWriter(output, fieldnames=columns)
        writer.writeheader()
        molecules = _molecules(_record_from_row(row) for row in rows)
        for position, (row, (record, mol)) in enumerate(
            zip(rows, molecules, strict=True), 1
        ):
            if mol is None:
                invalid_rows.append(InvalidPropertyRow(row=position))
                continue
            values = _properties(record, mol).model_dump(include=set(_PROPERTY_COLUMNS))
            writer.writerow({**row, **values})
        row_count = len(rows) - len(invalid_rows)
        dataset_id = (
            publish_dataset(
                derived_directory(),
                output.getvalue().encode("utf-8"),
                prefix=DERIVED_PREFIX,
            )
            if row_count
            else None
        )
    return ExportPropertiesResult(
        dataset_id=dataset_id,
        columns=columns,
        row_count=row_count,
        invalid_rows=invalid_rows,
    )


def filter_druglike(request: DruglikeInput) -> DruglikeResult:
    """Screen a batch using configurable Lipinski thresholds and RDKit PAINS alerts.

    Args:
        request: One non-empty list of SMILES or a CSV dataset ID, with optional
            thresholds and a maximum number of allowed Lipinski violations.

    Returns:
        Exact total_count and passed_count, plus each molecule's Lipinski
        violations, catalog alerts, pass status, and optional molecule_chembl_id.
        HBD and HBA use RDKit Lipinski.NumHDonors and Lipinski.NumHAcceptors.
        A molecule passes the combined filter when it passes Lipinski and has no
        PAINS alerts. Invalid SMILES have an error entry in input order.
    """
    thresholds = request.thresholds
    results: list[DruglikeMolecule | InvalidMolecule] = []
    passed_count = 0
    for record, mol in _molecules(_records(request)):
        if mol is None:
            results.append(InvalidMolecule(**record.model_dump()))
            continue

        values = _lipinski_properties(mol)
        checks: tuple[tuple[Literal["mw", "logp", "hbd", "hba"], bool], ...] = (
            ("mw", values.mw > thresholds.max_mw),
            ("logp", values.logp > thresholds.max_logp),
            ("hbd", values.hbd > thresholds.max_hbd),
            ("hba", values.hba > thresholds.max_hba),
        )
        violations = [name for name, violated in checks if violated]
        pains_alerts = _pains_alerts(mol)
        passes_lipinski = len(violations) <= thresholds.max_violations
        passes_filter = passes_lipinski and not pains_alerts
        if passes_filter:
            passed_count += 1
        results.append(
            DruglikeMolecule(
                **record.model_dump(),
                lipinski_violations=violations,
                passes_lipinski=passes_lipinski,
                pains_alerts=pains_alerts,
                passes_filter=passes_filter,
            )
        )
    return DruglikeResult(
        total_count=len(results),
        passed_count=passed_count,
        results=results,
    )
