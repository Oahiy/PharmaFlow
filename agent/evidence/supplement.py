"""Build targeted retrieval requests for unresolved AE gaps and conflicts."""

from collections.abc import Iterator

from .models import (
    AEComparison,
    AEConditions,
    AEIssueKind,
    AERetrievalRequest,
    KnownTrial,
    NearMiss,
    TrialTableCoverage,
)
from .registry import trials_for

_SEVERITIES = {
    "any_grade": "all-grade",
    "grade_3_or_higher": "grade 3 or higher",
    "grade_3_to_4": "grade 3 to 4",
    "serious": "serious",
    "non_serious": "non-serious",
}
_ATTRIBUTION = {"treatment_related": "treatment-related", "all_cause": "all-cause"}
_PHASES = {
    "PHASE1": "phase 1",
    "PHASE1_PHASE2": "phase 1/2",
    "PHASE2": "phase 2",
    "PHASE3": "phase 3",
    "PHASE4": "phase 4",
}


def _request(
    *,
    key: str,
    drug: str,
    term: str | None,
    need: AEConditions,
    evidence_ids: list[str],
    near_misses: list[NearMiss],
    search_scope: AEConditions,
    focus_trial: str | None = None,
) -> AERetrievalRequest:
    trials = [
        KnownTrial(trial_name=trial.name, trial_id=trial.nct_id)
        for trial in trials_for([drug], need)
    ]
    population = (
        None
        if search_scope.indication is None
        else search_scope.indication.replace("_", " ")
    )
    phase = None if search_scope.phase is None else _PHASES[search_scope.phase]
    severity = (
        None if search_scope.severity is None else _SEVERITIES[search_scope.severity]
    )
    attribution = (
        None
        if search_scope.attribution is None
        else _ATTRIBUTION[search_scope.attribution]
    )
    topic = " ".join(
        part
        for part in (severity, attribution, term, "adverse events")
        if part is not None
    )
    scopes = [
        focus_trial,
        *(trial.trial_name for trial in trials),
        " ".join(part for part in (population, phase) if part is not None),
    ]
    return AERetrievalRequest(
        key=key,
        drug=drug,
        term=term,
        need=need,
        evidence_ids=evidence_ids,
        near_misses=near_misses,
        known_trials=trials,
        suggested_queries=list(
            dict.fromkeys(
                " ".join(part for part in (drug, scope, topic) if part)
                for scope in scopes
                if scope is not None
            )
        ),
    )


def supplementary_requests(
    comparison: AEComparison, requested: set[str]
) -> Iterator[tuple[AEIssueKind, AERetrievalRequest | TrialTableCoverage]]:
    for table in comparison.incomplete_trial_tables:
        if table.key not in requested:
            yield "trial_table_truncated", table

    query = comparison.query
    need = AEConditions(
        indication=query.indication,
        phase=query.phase,
        severity=query.severity,
        attribution=query.attribution,
    )
    for gap in comparison.gaps:
        term = "*" if gap.term_key is None else gap.term_key
        key = f"gap:{gap.drug}:{term}"
        if key not in requested:
            yield (
                "missing_evidence",
                _request(
                    key=key,
                    drug=gap.drug,
                    term=gap.term_key,
                    need=need,
                    evidence_ids=[miss.evidence_id for miss in gap.near_misses],
                    near_misses=gap.near_misses,
                    search_scope=need,
                ),
            )

    evidence = {record.evidence_id: record for record in comparison.records}
    for pair in comparison.pairs:
        if pair.verdict != "conflict":
            continue
        key = f"conflict:{pair.left_id}:{pair.right_id}"
        if key not in requested:
            record = evidence[pair.left_id]
            yield (
                "unexplained_conflict",
                _request(
                    key=key,
                    drug=pair.drug,
                    term=pair.term_key,
                    need=need,
                    evidence_ids=[pair.left_id, pair.right_id],
                    near_misses=[],
                    search_scope=AEConditions(
                        indication=record.indication,
                        phase=record.phase,
                        severity=record.severity,
                        attribution=record.attribution,
                    ),
                    focus_trial=record.trial_id,
                ),
            )
