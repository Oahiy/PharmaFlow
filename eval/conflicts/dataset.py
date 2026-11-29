"""Load the manually annotated Task 9 fixtures."""

from collections import Counter
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, RootModel, TypeAdapter, model_validator

from agent.evidence.models import AEComparison, AEEvidence, AEQuery

EXTRACTION_PATH = Path(__file__).with_name("extraction.yaml")
PUBMED_HOLDOUT_PATH = Path(__file__).with_name("pubmed_holdout.yaml")
SAMPLES_PATH = Path(__file__).with_name("samples.yaml")
type ConflictLabel = Literal["conflict", "false_conflict", "missing"]


class ConflictSample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    label: ConflictLabel
    origin: Literal["recorded", "synthetic"]
    note: str
    query: AEQuery
    records: list[AEEvidence]


class ConflictDataset(RootModel[list[ConflictSample]]):
    @model_validator(mode="after")
    def check_samples(self) -> Self:
        ids = [sample.id for sample in self.root]
        if len(ids) != len(set(ids)):
            raise ValueError(f"Duplicate conflict sample IDs: {ids}")
        counts = Counter(sample.label for sample in self.root)
        if counts != {"conflict": 2, "false_conflict": 2, "missing": 2}:
            raise ValueError(f"Expected two samples per class, got {dict(counts)}")
        return self


def load_samples(path: Path = SAMPLES_PATH) -> list[ConflictSample]:
    return ConflictDataset.model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    ).root


def sample_class(comparison: AEComparison) -> ConflictLabel | Literal["consistent"]:
    if any(pair.verdict == "conflict" for pair in comparison.pairs):
        return "conflict"
    if comparison.gaps:
        return "missing"
    if any(
        pair.verdict == "not_comparable" and pair.intervals_overlap is False
        for pair in comparison.pairs
    ):
        return "false_conflict"
    return "consistent"


def load_extraction(path: Path = EXTRACTION_PATH) -> list[AEEvidence]:
    return TypeAdapter(list[AEEvidence]).validate_python(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )
