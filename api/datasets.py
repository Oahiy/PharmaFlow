"""List, preview, and download built-in, uploaded, and derived CSV datasets."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from mcp_servers.chem.datasets import (
    DERIVED_PREFIX,
    PROJECT_ROOT,
    UPLOAD_PREFIX,
    derived_directory,
    read_dataset_csv,
    resolve_dataset,
    upload_directory,
)
from mcp_servers.chem.models import DatasetId

type DatasetKind = Literal["builtin", "uploaded", "derived"]
_BUILTIN_ID = "candidates"


class DatasetSummary(BaseModel):
    """Metadata for one available CSV dataset."""

    dataset_id: DatasetId
    kind: DatasetKind
    filename: str
    row_count: int
    columns: list[str]
    size_bytes: int
    updated_at: datetime


class DatasetListResponse(BaseModel):
    """Available built-in, uploaded, and derived datasets."""

    datasets: list[DatasetSummary]


class DatasetPreview(BaseModel):
    """Paginated row preview for one CSV dataset."""

    dataset_id: DatasetId
    kind: DatasetKind
    columns: list[str]
    total_rows: int
    offset: int
    limit: int
    rows: list[dict[str, str]]


def dataset_kind(dataset_id: str) -> DatasetKind:
    if dataset_id.startswith(DERIVED_PREFIX):
        return "derived"
    if dataset_id.startswith(UPLOAD_PREFIX):
        return "uploaded"
    return "builtin"


def _summarize_csv(dataset_id: str, kind: DatasetKind, path: Path) -> DatasetSummary:
    stat = path.stat()
    with path.open(encoding="utf-8-sig", newline="") as source:
        columns, rows = read_dataset_csv(source, dataset_id)
    return DatasetSummary(
        dataset_id=dataset_id,
        kind=kind,
        filename=path.name,
        row_count=len(rows),
        columns=columns,
        size_bytes=stat.st_size,
        updated_at=datetime.fromtimestamp(stat.st_mtime, tz=UTC),
    )


def list_datasets(
    *, limit: int = 50, data_directory: Path = PROJECT_ROOT / "data"
) -> DatasetListResponse:
    """List built-in candidates first, followed by recent uploaded and derived CSVs."""
    summaries: list[DatasetSummary] = []
    builtin = data_directory / f"{_BUILTIN_ID}.csv"
    if builtin.is_file():
        summaries.append(_summarize_csv(_BUILTIN_ID, "builtin", builtin))

    dynamic: list[tuple[float, str, DatasetKind, Path]] = []
    uploads_dir = upload_directory()
    if uploads_dir.is_dir():
        for path in uploads_dir.glob(f"{UPLOAD_PREFIX}*.csv"):
            if path.is_file() and not path.stem.startswith(DERIVED_PREFIX):
                dynamic.append((path.stat().st_mtime, path.stem, "uploaded", path))

    derived_dir = derived_directory()
    if derived_dir.is_dir():
        for path in derived_dir.glob(f"{DERIVED_PREFIX}*.csv"):
            if path.is_file():
                dynamic.append((path.stat().st_mtime, path.stem, "derived", path))

    dynamic.sort(key=lambda item: (-item[0], item[1]))
    remaining = max(0, limit - len(summaries))
    for _, dataset_id, kind, path in dynamic[:remaining]:
        summaries.append(_summarize_csv(dataset_id, kind, path))
    return DatasetListResponse(datasets=summaries)


def dataset_file_path(
    dataset_id: str, *, data_directory: Path = PROJECT_ROOT / "data"
) -> Path:
    """Resolve one dataset ID to an existing CSV path or raise FileNotFoundError."""
    path = resolve_dataset(dataset_id, data_directory)
    if not path.is_file():
        raise FileNotFoundError(f"数据集不存在：{dataset_id}")
    return path


def preview_dataset(
    dataset_id: str,
    *,
    limit: int = 20,
    offset: int = 0,
    data_directory: Path = PROJECT_ROOT / "data",
) -> DatasetPreview:
    """Read a paginated slice of rows from one CSV dataset."""
    path = dataset_file_path(dataset_id, data_directory=data_directory)
    with path.open(encoding="utf-8-sig", newline="") as source:
        columns, rows = read_dataset_csv(source, dataset_id)
    return DatasetPreview(
        dataset_id=dataset_id,
        kind=dataset_kind(dataset_id),
        columns=columns,
        total_rows=len(rows),
        offset=offset,
        limit=limit,
        rows=rows[offset : offset + limit],
    )
