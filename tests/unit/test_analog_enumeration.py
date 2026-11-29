import pytest
from pydantic import ValidationError
from rdkit import Chem

from mcp_servers.chem.models import EnumerateAnalogsInput, MoleculeInput
from mcp_servers.chem.tools import compute_properties, enumerate_analogs


def test_enumerates_all_rules_and_ranks_unique_canonical_products():
    result = enumerate_analogs(EnumerateAnalogsInput(smiles="c1ccccc1C"))
    analogs = result.analogs
    assert result.parent.smiles == "Cc1ccccc1"
    assert result.total_generated == len(analogs) == 13
    assert {row.rule_id for row in analogs} == {
        "aryl_ch_to_n",
        "aryl_hydroxylation",
        "methyl_hydroxylation",
        "aryl_morpholine",
        "aryl_carboxamide",
    }
    smiles = [row.smiles for row in analogs]
    assert len(set(smiles)) == len(smiles)
    assert result.parent.smiles not in smiles
    assert all(row.rule_description for row in analogs)
    assert all(Chem.MolToSmiles(Chem.MolFromSmiles(value)) == value for value in smiles)
    assert all(row.logp < result.parent.logp for row in analogs)
    assert [row.delta_logp for row in analogs] == pytest.approx(
        [row.logp - result.parent.logp for row in analogs]
    )
    assert any(row.pains_alerts for row in analogs)
    ranking = [
        (bool(row.pains_alerts), row.logp, -row.qed, row.smiles) for row in analogs
    ]
    assert ranking == sorted(ranking)
    assert compute_properties(MoleculeInput(smiles=[result.parent.smiles])).results == [
        result.parent
    ]
    limited = enumerate_analogs(
        EnumerateAnalogsInput(smiles=result.parent.smiles, max_analogs=3)
    )
    assert limited.analogs == analogs[:3]
    assert limited.total_generated == result.total_generated


@pytest.mark.parametrize(
    "smiles", ["not-a-smiles", " ", "CCO ethanol", "CCO\nC1", "CCO\rC1", "CCO.O"]
)
def test_invalid_parent_reports_the_smiles(smiles):
    with pytest.raises(
        ValueError, match="Invalid single-molecule parent SMILES"
    ) as error:
        enumerate_analogs(EnumerateAnalogsInput(smiles=smiles))
    assert repr(smiles) in str(error.value)


@pytest.mark.parametrize(
    "kwargs", [{"smiles": ""}, {"max_analogs": 0}, {"max_analogs": 51}]
)
def test_enumeration_request_validates_input_bounds(kwargs):
    with pytest.raises(ValidationError):
        EnumerateAnalogsInput.model_validate({"smiles": "Cc1ccccc1"} | kwargs)
