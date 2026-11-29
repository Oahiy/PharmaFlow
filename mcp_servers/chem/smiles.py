"""Parse SMILES without accepting a name or a valid prefix before a newline."""

from rdkit import Chem


def parse_smiles(smiles: str) -> Chem.Mol | None:
    cleaned = smiles.strip()
    if "\n" in cleaned or "\r" in cleaned:
        return None
    params = Chem.SmilesParserParams()
    params.parseName = False
    mol = Chem.MolFromSmiles(cleaned, params)
    if mol is None or mol.GetNumAtoms() == 0:
        return None
    return mol
