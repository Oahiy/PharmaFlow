"""Read adverse-event rates from ClinicalTrials.gov results and SPL tables."""

import re
from collections.abc import Iterator
from dataclasses import dataclass

from pydantic import ValidationError

from mcp_servers.lit.models import (
    LabelSectionResult,
    TrialAdverseEventsResult,
    TrialEventGroup,
)
from mcp_servers.lit.vocabulary import (
    canonical_drug,
    drugs_in,
    normalize_dose,
    term_key,
)
from rag.label_tables import LabelTable, parse_label_tables

from .models import (
    AEEvidence,
    AEQuery,
    DiscardedExtraction,
    Indication,
    Severity,
    TrialTableCoverage,
)
from .registry import Trial, find_trial

_CROSSOVER = re.compile(r"switch|crossover", re.IGNORECASE)
_LABEL_N = re.compile(r"\bN\s*=\s*(\d+)", re.IGNORECASE)
_LABEL_COMBINATION = re.compile(r"\s+in combination with\s+", re.IGNORECASE)
_LABEL_NUMBER = re.compile(r"\d+(?:\.\d+)?%?")
_LABEL_COLUMNS: dict[str, Severity] = {
    "all grades": "any_grade",
    "grades 3 to 4": "grade_3_to_4",
    "grade 3 to 4": "grade_3_to_4",
    "grade 3 or 4": "grade_3_to_4",
}


def _trial_record(
    group: TrialEventGroup,
    trial: Trial | None,
    drug: str,
    combination_with: list[str],
    term: str | None,
    severity: Severity,
    affected: int,
    at_risk: int,
) -> AEEvidence:
    category = "Serious" if severity == "serious" else "Other"
    heading = category if term is None else f"{category} | {term}"
    return AEEvidence(
        drug=drug,
        combination_with=combination_with,
        source_type="trial",
        source_id=group.nct_id,
        trial_id=group.nct_id,
        trial_name=None if trial is None else trial.name,
        phase=None if trial is None else trial.phase,
        indication=None if trial is None else trial.indication,
        arm=group.title,
        dose=group.dose,
        sample_size=at_risk,
        term=term,
        severity=severity,
        # ClinicalTrials.gov Results Data Element Definitions, Adverse Event:
        # https://clinicaltrials.gov/policy/results-definitions
        # An event may occur whether or not it is related to the study.
        attribution="all_cause",
        affected=affected,
        percent=None,
        quote=f"{heading} | {group.title}: {affected}/{at_risk}",
    )


def parse_trial_evidence(
    result: TrialAdverseEventsResult, query: AEQuery
) -> list[AEEvidence]:
    tables = result.adverse_events
    if tables is None or tables.groups is None:
        return []
    trial = find_trial(result.nct_id)
    groups = {group.group_id: group for group in tables.groups.results}
    query_drugs = set(query.drugs)
    records = []

    def add(
        group: TrialEventGroup,
        term: str | None,
        severity: Severity,
        affected: int | None,
        at_risk: int | None,
    ) -> None:
        if _CROSSOVER.search(group.title):
            return
        if affected is None or at_risk is None or affected == at_risk == 0:
            return
        drugs = drugs_in(group.title)
        for drug in sorted(drugs & query_drugs):
            records.append(
                _trial_record(
                    group,
                    trial,
                    drug,
                    sorted(drugs - {drug}),
                    term,
                    severity,
                    affected,
                    at_risk,
                )
            )

    if not query.terms:
        # Other-event totals cover the events included under the trial's
        # reporting threshold. Aggregate evidence uses serious-event counts.
        for group in groups.values():
            add(
                group,
                None,
                "serious",
                group.serious_num_affected,
                group.serious_num_at_risk,
            )
        return records

    terms = set(query.term_keys)
    for severity, events in (
        ("serious", tables.serious),
        ("non_serious", tables.other),
    ):
        if events is None:
            continue
        for event in events.results:
            if event.stats is None or term_key(event.term) not in terms:
                continue
            for stat in event.stats.results:
                add(
                    groups[stat.group_id],
                    event.term,
                    severity,
                    stat.num_affected,
                    stat.num_at_risk,
                )
    return records


def trial_table_coverage(
    result: TrialAdverseEventsResult, query: AEQuery
) -> Iterator[TrialTableCoverage]:
    """Record whether a returned table could cover each requested term."""
    tables = result.adverse_events
    if not query.terms or tables is None or tables.groups is None:
        return
    if query.attribution not in (None, "all_cause"):
        return
    trial = find_trial(result.nct_id)
    if query.phase is not None and (trial is None or trial.phase != query.phase):
        return
    if query.indication is not None and (
        trial is None or trial.indication != query.indication
    ):
        return
    monotherapies = {
        drug
        for group in tables.groups.results
        if not _CROSSOVER.search(group.title)
        if len(drugs := drugs_in(group.title)) == 1
        for drug in drugs
    }
    drugs = [drug for drug in query.drugs if drug in monotherapies]
    if not drugs:
        return

    filter_key = None if result.term is None else term_key(result.term)
    for category, severity, events in (
        ("serious", "serious", tables.serious),
        ("other", "non_serious", tables.other),
    ):
        if events is None or query.severity not in (None, severity):
            continue
        for term in query.term_keys:
            if term is not None and (
                filter_key is None or (filter_key and filter_key in term)
            ):
                yield TrialTableCoverage(
                    nct_id=result.nct_id,
                    term=term,
                    category=category,
                    drugs=drugs,
                    returned_count=events.returned_count,
                    matched_count=events.matched_count,
                )


@dataclass(frozen=True)
class _LabelColumn:
    arm: str
    drug: str
    combination_with: list[str]
    dose: str | None
    sample_size: int | None
    severity: Severity


def _label_columns(
    table: LabelTable, query: AEQuery
) -> list[_LabelColumn | None] | None:
    if len(table.headers) != 2:
        return None
    arms, grades = table.grid[:2]
    if (
        len(arms) < 2
        or len(arms) != len(grades)
        or arms[0].casefold() not in {"adverse reaction", "adverse reactions"}
    ):
        return None

    columns = []
    for arm, grade in zip(arms[1:], grades[1:], strict=True):
        severity = _LABEL_COLUMNS.get(grade.casefold().removesuffix("(%)").strip())
        if not arm or severity is None:
            return None
        sample_size = _LABEL_N.search(arm)
        regimen = arm if sample_size is None else arm[: sample_size.start()].strip()
        main, *companions = _LABEL_COMBINATION.split(regimen, maxsplit=1)
        drugs = drugs_in(main)
        if not drugs.intersection(query.drugs):
            columns.append(None)
            continue
        if len(drugs) != 1:
            return None
        (drug,) = drugs
        columns.append(
            _LabelColumn(
                arm=arm,
                drug=drug,
                combination_with=[canonical_drug(name) for name in companions],
                dose=normalize_dose(arm),
                sample_size=None if sample_size is None else int(sample_size[1]),
                severity=severity,
            )
        )
    return columns


def _label_indication(caption: str) -> Indication | None:
    if re.search(r"\bNSCLC\b", caption, re.IGNORECASE):
        return "NSCLC"
    if re.search(r"\b(?:m?CRC|colorectal)\b", caption, re.IGNORECASE):
        return "CRC"
    return None


def _label_table_evidence(
    table: LabelTable, source_id: str, query: AEQuery
) -> tuple[list[AEEvidence], list[DiscardedExtraction]]:
    caption = "" if table.caption is None else table.caption
    if "laboratory abnormalities" in caption.casefold():
        return [], []

    def unparsed(text: str) -> DiscardedExtraction:
        return DiscardedExtraction(
            source_id=source_id,
            reason="label_table_unparsed",
            detail=f"{caption}\n{text}",
        )

    columns = _label_columns(table, query)
    if columns is None:
        return [], [unparsed("\n".join((*table.headers, *table.rows)))]

    trial = find_trial(caption)
    indication = _label_indication(caption)
    terms = set(query.term_keys)
    records, discarded = [], []
    for row, raw in zip(table.grid[2:], table.rows, strict=True):
        if len(row) != len(columns) + 1:
            discarded.append(unparsed(raw))
            continue
        term, *values = row
        term = term.rstrip(",").rstrip()
        # Some organ headings use one cell spanning all columns; others have empty cells.
        if term and (
            not any(values)
            or (" | " not in raw and all(value == row[0] for value in values))
        ):
            continue
        if not term or any(_LABEL_NUMBER.fullmatch(value) is None for value in values):
            discarded.append(unparsed(raw))
            continue
        if term_key(term) not in terms:
            continue
        try:
            row_records = [
                AEEvidence(
                    drug=column.drug,
                    combination_with=column.combination_with,
                    source_type="label",
                    source_id=source_id,
                    trial_id=None if trial is None else trial.nct_id,
                    trial_name=None if trial is None else trial.name,
                    phase=None if trial is None else trial.phase,
                    indication=indication,
                    arm=column.arm,
                    dose=column.dose,
                    sample_size=column.sample_size,
                    term=term,
                    severity=column.severity,
                    attribution=None,
                    affected=None,
                    percent=float(value.removesuffix("%")),
                    quote=f"{caption}\n{raw}",
                )
                for column, value in zip(columns, values, strict=True)
                if column is not None
            ]
        except ValidationError as exc:
            discarded.append(unparsed(f"{raw}\n{exc}"))
        else:
            records.extend(row_records)
    return records, discarded


def parse_label_evidence(
    result: LabelSectionResult, query: AEQuery
) -> tuple[list[AEEvidence], list[DiscardedExtraction]]:
    records, discarded = [], []
    for label in result.results:
        for section in label.sections.results:
            if (
                section.field != "adverse_reactions_table"
                or section.status != "present"
            ):
                continue
            for block in section.content.results:
                tables = parse_label_tables(block.text)
                if not tables:
                    discarded.append(
                        DiscardedExtraction(
                            source_id=section.set_id,
                            reason="label_table_unparsed",
                            detail=block.text,
                        )
                    )
                for table in tables:
                    found, rejected = _label_table_evidence(
                        table, section.set_id, query
                    )
                    records.extend(found)
                    discarded.extend(rejected)
    return records, discarded
