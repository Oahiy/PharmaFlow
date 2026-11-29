"""Assess adverse-event comparability and evidence coverage deterministically."""

from collections import defaultdict
from collections.abc import Iterable
from itertools import combinations
from math import sqrt

from .models import (
    AEComparison,
    AEEvidence,
    AEQuery,
    Dimension,
    EvidenceGap,
    NearMiss,
    PairFinding,
    TrialTableCoverage,
    unique_evidence,
)

_Z = 1.959963984540054
type Interval = tuple[float, float]


def wilson_interval(rate: float, sample_size: int) -> Interval:
    """Return the two-sided Wilson 95% confidence interval for a proportion."""
    spread = _Z**2 / sample_size
    midpoint = (rate + spread / 2) / (1 + spread)
    half_width = (
        _Z * sqrt((rate * (1 - rate) + spread / 4) / sample_size) / (1 + spread)
    )
    return max(0.0, midpoint - half_width), min(1.0, midpoint + half_width)


def evidence_interval(record: AEEvidence) -> Interval | None:
    if record.sample_size is None:
        return None
    return wilson_interval(record.rate, record.sample_size)


def intervals_overlap(left: Interval, right: Interval) -> bool:
    return left[0] <= right[1] and right[0] <= left[1]


def _pair(left: AEEvidence, right: AEEvidence) -> PairFinding:
    reasons: list[Dimension] = []
    if left.combination_with != right.combination_with:
        reasons.append("regimen")
    if left.dose is None or left.dose != right.dose:
        reasons.append("dose")
    if left.trial_id is None or left.trial_id != right.trial_id:
        reasons.append("trial")
        if left.phase is None or left.phase != right.phase:
            reasons.append("phase")
    if left.indication in {None, "OTHER"} or left.indication != right.indication:
        reasons.append("indication")
    if left.severity != right.severity:
        reasons.append("severity")
    if left.attribution is None or left.attribution != right.attribution:
        reasons.append("attribution")
    left_interval = evidence_interval(left)
    right_interval = evidence_interval(right)
    overlap = None
    if left_interval is None or right_interval is None:
        reasons.append("sample_size")
    else:
        overlap = intervals_overlap(left_interval, right_interval)
    return PairFinding(
        drug=left.drug,
        term_key=left.term_key,
        left_id=left.evidence_id,
        right_id=right.evidence_id,
        reasons=reasons,
        intervals_overlap=overlap,
        verdict="not_comparable"
        if reasons
        else "consistent"
        if overlap
        else "conflict",
    )


def _query_mismatches(query: AEQuery, record: AEEvidence) -> list[Dimension]:
    reasons: list[Dimension] = []
    if record.combination_with:
        reasons.append("regimen")
    if query.phase is not None and record.phase != query.phase:
        reasons.append("phase")
    if query.indication is not None and record.indication != query.indication:
        reasons.append("indication")
    if query.severity is not None and record.severity != query.severity:
        reasons.append("severity")
    if query.attribution is not None and record.attribution != query.attribution:
        reasons.append("attribution")
    return reasons


def _record_order(record: AEEvidence) -> tuple[str, str, str, str, str]:
    return (
        record.drug,
        "" if record.term_key is None else record.term_key,
        record.source_type,
        record.source_id,
        record.arm,
    )


def assess(
    query: AEQuery,
    records: Iterable[AEEvidence],
    *,
    trial_table_coverage: Iterable[TrialTableCoverage] = (),
) -> AEComparison:
    """Find comparable pairs, rate disagreements and gaps in the requested scope."""
    ordered = sorted(unique_evidence(records), key=_record_order)
    by_drug_term: dict[tuple[str, str | None], list[AEEvidence]] = defaultdict(list)
    drugs_by_trial: dict[str, set[str]] = defaultdict(set)
    for record in ordered:
        by_drug_term[record.drug, record.term_key].append(record)
        if record.trial_id is not None:
            drugs_by_trial[record.trial_id].add(record.drug)

    pairs = [
        _pair(left, right)
        for group in by_drug_term.values()
        for left, right in combinations(group, 2)
        if left.source_id != right.source_id
    ]
    clipped = {}
    complete = set()
    for table in trial_table_coverage:
        if table.returned_count < table.matched_count:
            clipped[table.key] = table
        else:
            complete.add(table.key)
    incomplete = [table for key, table in clipped.items() if key not in complete]
    unconfirmed = {(drug, table.term) for table in incomplete for drug in table.drugs}
    terms = query.term_keys
    matching = set()
    gaps = []
    for drug in query.drugs:
        for term in terms:
            near_misses = []
            has_match = False
            for record in by_drug_term[drug, term]:
                reasons = _query_mismatches(query, record)
                if reasons:
                    near_misses.append(
                        NearMiss(evidence_id=record.evidence_id, reasons=reasons)
                    )
                else:
                    matching.add(record.evidence_id)
                    has_match = True
            if not has_match and (drug, term) not in unconfirmed:
                gaps.append(
                    EvidenceGap(drug=drug, term_key=term, near_misses=near_misses)
                )

    drugs = set(query.drugs)
    return AEComparison(
        query=query,
        records=ordered,
        matching_ids=[
            record.evidence_id for record in ordered if record.evidence_id in matching
        ],
        pairs=pairs,
        gaps=gaps,
        head_to_head_trials=sorted(
            trial
            for trial, present in drugs_by_trial.items()
            if len(drugs) >= 2 and drugs <= present
        ),
        incomplete_trial_tables=incomplete,
    )
