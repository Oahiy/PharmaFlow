"""Typed evidence and assessment records shared by extractors and the graph."""

import json
from collections import defaultdict
from collections.abc import Iterable
from hashlib import sha256
from typing import Annotated, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
    field_validator,
    model_validator,
)

from mcp_servers.lit.models import NctId, NonBlank, SourceType
from mcp_servers.lit.vocabulary import canonical_drug, checkpoint_term_key, term_key

type Phase = Literal["PHASE1", "PHASE1_PHASE2", "PHASE2", "PHASE3", "PHASE4"]
type Indication = Literal["NSCLC", "CRC", "PDAC", "SOLID_TUMORS", "OTHER"]
type Severity = Literal[
    "any_grade", "grade_3_or_higher", "grade_3_to_4", "serious", "non_serious"
]
type Attribution = Literal["treatment_related", "all_cause"]
type Dimension = Literal[
    "regimen",
    "dose",
    "trial",
    "phase",
    "indication",
    "severity",
    "attribution",
    "sample_size",
]
type DiscardReason = Literal[
    "quote_not_found",
    "number_not_in_quote",
    "trial_not_found",
    "dose_not_found",
    "scope_not_verified",
    "invalid_record",
    "label_table_unparsed",
]
type AEIssueKind = Literal[
    "missing_evidence", "unexplained_conflict", "trial_table_truncated"
]


class AEConditions(BaseModel):
    model_config = ConfigDict(extra="forbid")

    indication: Indication | None = None
    phase: Phase | None = None
    severity: Severity | None = None
    attribution: Attribution | None = None


class AEQuery(AEConditions):
    """Adverse-event comparison criteria. Empty terms request aggregate rates."""

    drugs: list[NonBlank] = Field(min_length=1)
    terms: list[NonBlank]

    @field_validator("drugs")
    @classmethod
    def normalize_drugs(cls, drugs: list[str]) -> list[str]:
        return list(dict.fromkeys(canonical_drug(drug) for drug in drugs))

    @property
    def term_keys(self) -> tuple[str | None, ...]:
        if not self.terms:
            return (None,)
        return tuple(dict.fromkeys(term_key(term) for term in self.terms))


type EvidenceScopeKey = tuple[
    str,
    str,
    tuple[str, ...],
    str | None,
    Severity,
    Attribution | None,
]
type EvidenceKey = tuple[*EvidenceScopeKey, int | None, int | None, float | None]
type ReportedRateKey = tuple[
    SourceType, EvidenceScopeKey, tuple[str | None, ...], str, float
]


def _evidence_id(key: EvidenceKey) -> str:
    payload = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
    return "ae-" + sha256(payload.encode()).hexdigest()[:10]


class AEEvidence(BaseModel):
    """One observed rate for one drug, source, population and AE definition."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    drug: NonBlank
    combination_with: list[NonBlank]
    source_type: SourceType
    source_id: NonBlank
    trial_id: NctId | None
    trial_name: str | None
    phase: Phase | None
    indication: Indication | None
    arm: NonBlank
    dose: str | None
    sample_size: PositiveInt | None
    term: str | None
    severity: Severity
    attribution: Attribution | None
    affected: NonNegativeInt | None
    percent: Annotated[float, Field(ge=0, le=100)] | None
    quote: NonBlank
    evidence_id: str = Field(default="", pattern=r"^ae-[0-9a-f]{10}$")

    @field_validator("drug")
    @classmethod
    def normalize_drug(cls, drug: str) -> str:
        return canonical_drug(drug)

    @field_validator("combination_with")
    @classmethod
    def normalize_combination(cls, drugs: list[str]) -> list[str]:
        return sorted({canonical_drug(drug) for drug in drugs})

    @model_validator(mode="after")
    def validate_rate_and_id(self) -> Self:
        if self.affected is not None and self.sample_size is not None:
            if self.affected > self.sample_size:
                raise ValueError("affected must be <= sample_size")
            computed = 100 * self.affected / self.sample_size
            if self.percent is not None and abs(self.percent - computed) > 1:
                raise ValueError(
                    f"percent {self.percent:g} differs from {computed:g} by > 1 point"
                )
        elif self.percent is None:
            raise ValueError("provide percent or both affected and sample_size")

        identifier = _evidence_id(self.dedup_key)
        if not self.evidence_id:
            object.__setattr__(self, "evidence_id", identifier)
        elif self.evidence_id != identifier and (
            self.term is None
            or self.evidence_id
            != _evidence_id(self._dedup_key(checkpoint_term_key(self.term)))
        ):
            raise ValueError(f"evidence_id must be {identifier}")
        return self

    @property
    def term_key(self) -> str | None:
        return None if self.term is None else term_key(self.term)

    @property
    def rate(self) -> float:
        if self.affected is not None and self.sample_size is not None:
            return self.affected / self.sample_size
        assert self.percent is not None
        return self.percent / 100

    @property
    def dedup_key(self) -> EvidenceKey:
        return self._dedup_key(self.term_key)

    def _scope_key(self, event: str | None) -> EvidenceScopeKey:
        return (
            self.source_id,
            self.drug,
            tuple(self.combination_with),
            event,
            self.severity,
            self.attribution,
        )

    def _dedup_key(self, event: str | None) -> EvidenceKey:
        return (
            *self._scope_key(event),
            self.affected,
            self.sample_size,
            0.0 if self.percent == 0 else self.percent,
        )

    @property
    def trial_context(self) -> tuple[str | None, ...]:
        return self.trial_id, self.trial_name, self.phase, self.indication, self.dose

    def _reported_rate_key(self) -> ReportedRateKey:
        assert self.percent is not None
        return (
            self.source_type,
            self._scope_key(self.term_key),
            self.trial_context,
            " ".join(self.arm.casefold().split()),
            self.percent,
        )


def unique_evidence(records: Iterable[AEEvidence]) -> list[AEEvidence]:
    by_key: dict[EvidenceKey, AEEvidence] = {}
    for record in records:
        key = record.dedup_key
        previous = by_key.setdefault(key, record)
        before, after = previous.trial_context, record.trial_context
        # A later excerpt of the same source can supply missing methods metadata.
        if before != after and all(
            old is None or old == new for old, new in zip(before, after, strict=True)
        ):
            by_key[key] = record
    with_sample_size: dict[ReportedRateKey, list[AEEvidence]] = defaultdict(list)
    for record in by_key.values():
        if record.sample_size is not None and record.percent is not None:
            with_sample_size[record._reported_rate_key()].append(record)

    retained = []
    for record in by_key.values():
        if record.sample_size is None:
            candidates = with_sample_size[record._reported_rate_key()]
            compatible = [
                candidate
                for candidate in candidates
                if record.affected is None or candidate.affected == record.affected
            ]
            # Drop the percentage-only report only when it identifies one cohort rate.
            if len(compatible) == 1:
                continue
        retained.append(record)
    return retained


class DiscardedExtraction(BaseModel):
    source_id: str
    reason: DiscardReason
    detail: str


class TrialTableCoverage(BaseModel):
    """Coverage of one requested term in one ClinicalTrials.gov event category."""

    nct_id: NctId
    term: str
    category: Literal["serious", "other"]
    drugs: list[NonBlank]
    returned_count: NonNegativeInt
    matched_count: NonNegativeInt

    @field_validator("term")
    @classmethod
    def normalize_term(cls, term: str) -> str:
        return term_key(term)

    @property
    def key(self) -> str:
        return f"trial:{self.nct_id}:{self.category}:{self.term}"


class EvidenceBatch(BaseModel):
    records: list[AEEvidence] = Field(default_factory=list)
    discarded: list[DiscardedExtraction] = Field(default_factory=list)
    # Number of messages consumed, i.e. the next index to process.
    through: NonNegativeInt = 0
    documents: list[str] = Field(default_factory=list)
    trial_table_coverage: list[TrialTableCoverage] = Field(default_factory=list)


class NearMiss(BaseModel):
    evidence_id: str
    reasons: list[Dimension]


class EvidenceGap(BaseModel):
    drug: str
    term_key: str | None
    near_misses: list[NearMiss]


class PairFinding(BaseModel):
    drug: str
    term_key: str | None
    left_id: str
    right_id: str
    reasons: list[Dimension]
    intervals_overlap: bool | None
    verdict: Literal["consistent", "conflict", "not_comparable"]


class AEComparison(BaseModel):
    query: AEQuery
    records: list[AEEvidence]
    matching_ids: list[str]
    pairs: list[PairFinding]
    gaps: list[EvidenceGap]
    head_to_head_trials: list[NctId]
    incomplete_trial_tables: list[TrialTableCoverage] = Field(default_factory=list)


class KnownTrial(BaseModel):
    trial_name: str
    trial_id: NctId


class AERetrievalRequest(BaseModel):
    key: str
    drug: str
    term: str | None
    need: AEConditions
    evidence_ids: list[str]
    near_misses: list[NearMiss]
    known_trials: list[KnownTrial]
    suggested_queries: list[str]
