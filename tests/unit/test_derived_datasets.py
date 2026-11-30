from io import BytesIO
from tarfile import open as tar_open

import pytest

from mcp_servers.chem.datasets import resolve_dataset
from mcp_servers.chem.models import ExportPropertiesInput, MoleculeInput
from mcp_servers.chem.tools import compute_properties, export_properties
from sandbox.executor import write_input_archive
from sandbox.models import RunPythonRequest


def test_export_writes_to_the_derived_directory_with_readonly_uploads(
    monkeypatch, tmp_path
):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    csv = b"smiles\nCCO\n"
    source = uploads / "upload_source.csv"
    source.write_bytes(csv)
    source.chmod(0o444)
    uploads.chmod(0o555)
    derived = tmp_path / "derived"
    monkeypatch.setenv("UPLOAD_DIR", str(uploads))
    monkeypatch.setenv("DERIVED_DIR", str(derived))

    try:
        exported = export_properties(ExportPropertiesInput(dataset_id="upload_source"))
        assert resolve_dataset("upload_source") == source
        assert source.read_bytes() == csv
        assert list(uploads.iterdir()) == [source]
    finally:
        uploads.chmod(0o755)

    dataset_id = exported.dataset_id
    assert dataset_id is not None and dataset_id.startswith("upload_derived_")
    assert exported.row_count == 1
    path = resolve_dataset(dataset_id)
    assert path == derived / f"{dataset_id}.csv"
    (row,) = compute_properties(MoleculeInput(dataset_id=dataset_id)).results
    assert row.mw == pytest.approx(46.069)

    archive = BytesIO()
    write_input_archive(
        RunPythonRequest(code="pass", dataset_ids=[dataset_id]), archive
    )
    with tar_open(fileobj=archive) as entries:
        assert (
            entries.extractfile(f"input/{dataset_id}.csv").read() == path.read_bytes()
        )
