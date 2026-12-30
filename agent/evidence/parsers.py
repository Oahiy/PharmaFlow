"""Read adverse-event rates from ClinicalTrials.gov results and SPL tables."""

import re
from collections.abc import Iterable, Iterator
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
    Severity,
    TrialTableCoverage,
)
from .registry import (
    Trial,
    TrialContext,
    caption_trial_name,
    infer_indication,
    infer_phase,
    lookup_trial,
)

_CROSSOVER = re.compile(r"switch|crossover", re.IGNORECASE)
_TRIAL_COMBINATION = re.compile(r"\s+(?:\+|plus|in combination with)\s+", re.IGNORECASE)
_PLACEBO = re.compile(r"^(?:matching\s+)?placebo\b", re.IGNORECASE)
_NCT = re.compile(r"\bNCT[0-9]{8}\b", re.IGNORECASE)
_LABEL_N = re.compile(r"\(?\s*\bN\s*=\s*(\d+)\s*\)?", re.IGNORECASE)
_LABEL_COMBINATION = re.compile(r"\s+(?:in combination with|\+|plus)\s+", re.IGNORECASE)
_LABEL_WITH = re.compile(r"\s+with\s+", re.IGNORECASE)
_NON_DRUG_WITH_PREFIX = re.compile(
    r"\b(?:treated|patients?|subjects?|participants?)\s*$", re.IGNORECASE
)
_LABEL_NUMBER = re.compile(r"\d+(?:\.\d+)?%?")
_LABEL_FIRST_HEADERS = {
    "adverse reaction",
    "adverse reactions",
    "adverse event",
    "adverse events",
}
_LABEL_COLUMNS: dict[str, Severity] = {
    "all grades": "any_grade",
    "all grade": "any_grade",
    "any grade": "any_grade",
    "grades 3 to 4": "grade_3_to_4",
    "grade 3 to 4": "grade_3_to_4",
    "grade 3 or 4": "grade_3_to_4",
    "grades 3 or 4": "grade_3_to_4",
    "grades 3-4": "grade_3_to_4",
    "grade 3-4": "grade_3_to_4",
    "grade 3/4": "grade_3_to_4",
    "grades 3/4": "grade_3_to_4",
    "grade 3 or higher": "grade_3_or_higher",
    "grades 3 or higher": "grade_3_or_higher",
    "grade 3 or above": "grade_3_or_higher",
    "grades 3 or above": "grade_3_or_higher",
    "grade >=3": "grade_3_or_higher",
    "grades >=3": "grade_3_or_higher",
    "grade >= 3": "grade_3_or_higher",
    "grades >= 3": "grade_3_or_higher",
    "grade ≥3": "grade_3_or_higher",
    "grades ≥3": "grade_3_or_higher",
    "grade ≥ 3": "grade_3_or_higher",
    "grades ≥ 3": "grade_3_or_higher",
    "grade 3+": "grade_3_or_higher",
    "grades 3+": "grade_3_or_higher",
    "grades 3 to 5": "grade_3_or_higher",
    "grade 3 to 5": "grade_3_or_higher",
    "grades 3-5": "grade_3_or_higher",
    "grade 3-5": "grade_3_or_higher",
}


def _trial_arm_companions(
    title: str, drug: str, matched_drugs: set[str], candidates: list[str]
) -> list[str]:
    companions = set(matched_drugs - {drug})
    parts = [part.strip() for part in _TRIAL_COMBINATION.split(title) if part.strip()]
    if len(parts) <= 1:
        return sorted(companions)
    for part in parts:
        if _PLACEBO.match(part):
            continue
        part_drugs = drugs_in(part, candidates)
        if part_drugs:
            companions.update(part_drugs - {drug})
        else:
            companions.add(canonical_drug(part))
    return sorted(companions)


def _normalize_label_grade(header: str) -> str:
    cleaned = " ".join(header.casefold().split())
    cleaned = cleaned.replace("–", "-").replace("—", "-")
    cleaned = cleaned.rstrip("*†‡§ ").removesuffix("(%)").removesuffix("%").strip()
    return cleaned.rstrip("*†‡§ ")


def _trial_record(
    group: TrialEventGroup,
    trial: Trial | TrialContext | None,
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
    result: TrialAdverseEventsResult,
    query: AEQuery,
    *,
    dynamic_trials: Iterable[TrialContext] = (),
) -> list[AEEvidence]:
    tables = result.adverse_events
    if tables is None or tables.groups is None:
        return []
    trial = lookup_trial(result.nct_id, dynamic_trials)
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
        drugs = drugs_in(group.title, query.drugs)
        for drug in sorted(drugs & query_drugs):
            records.append(
                _trial_record(
                    group,
                    trial,
                    drug,
                    _trial_arm_companions(group.title, drug, drugs, query.drugs),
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
    result: TrialAdverseEventsResult,
    query: AEQuery,
    *,
    dynamic_trials: Iterable[TrialContext] = (),
) -> Iterator[TrialTableCoverage]:
    """Record whether a returned table could cover each requested term."""
    tables = result.adverse_events
    if not query.terms or tables is None or tables.groups is None:
        return
    if query.attribution not in (None, "all_cause"):
        return
    trial = lookup_trial(result.nct_id, dynamic_trials)
    if isinstance(trial, Trial):
        if query.phase is not None and trial.phase != query.phase:
            return
        if query.indication is not None and trial.indication != query.indication:
            return
    elif trial is not None:
        if (
            query.phase is not None
            and trial.phase is not None
            and trial.phase != query.phase
        ):
            return
        if (
            query.indication is not None
            and trial.indication is not None
            and trial.indication != query.indication
        ):
            return
    monotherapies = {
        drug
        for group in tables.groups.results
        if not _CROSSOVER.search(group.title)
        if len(drugs := drugs_in(group.title, query.drugs)) == 1
        for drug in drugs
        if not _trial_arm_companions(group.title, drug, drugs, query.drugs)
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


def _split_label_regimen(regimen: str) -> list[str]:
    parts: list[str] = []
    for chunk in _LABEL_COMBINATION.split(regimen):
        chunk = chunk.strip()
        if not chunk:
            continue
        while match := _LABEL_WITH.search(chunk):
            left = chunk[: match.start()].strip()
            right = chunk[match.end() :].strip()
            if _NON_DRUG_WITH_PREFIX.search(left):
                chunk = right
                continue
            if left:
                parts.append(left)
            chunk = right
        if chunk:
            parts.append(chunk)
    return parts


def _label_columns(
    table: LabelTable,
    query: AEQuery,
    label_aliases: dict[str, str],
) -> list[_LabelColumn | None] | None:
    if len(table.headers) != 2:
        return None
    arms, grades = table.grid[:2]
    first_header = arms[0].casefold().rstrip("*†‡§ ").strip() if arms else ""
    if (
        len(arms) < 2
        or len(arms) != len(grades)
        or first_header not in _LABEL_FIRST_HEADERS
    ):
        return None

    candidates = [*query.drugs, *label_aliases]
    columns = []
    for arm, grade in zip(arms[1:], grades[1:], strict=True):
        severity = _LABEL_COLUMNS.get(_normalize_label_grade(grade))
        if not arm or severity is None:
            return None
        sample_size = _LABEL_N.search(arm)
        regimen = arm if sample_size is None else arm[: sample_size.start()].strip()
        parts = _split_label_regimen(regimen)
        part_drugs = [
            {label_aliases.get(name, name) for name in drugs_in(part, candidates)}
            for part in parts
        ]
        all_drugs = {drug for matched in part_drugs for drug in matched}
        query_matches = all_drugs.intersection(query.drugs)
        if not query_matches:
            columns.append(None)
            continue
        if len(query_matches) != 1:
            return None
        (drug,) = query_matches
        companions = set(all_drugs - {drug})
        for part, matched in zip(parts, part_drugs, strict=True):
            if drug in matched or _PLACEBO.match(part):
                continue
            if matched:
                companions.update(matched - {drug})
            else:
                companions.add(canonical_drug(part))
        columns.append(
            _LabelColumn(
                arm=arm,
                drug=drug,
                combination_with=sorted(companions),
                dose=normalize_dose(arm),
                sample_size=None if sample_size is None else int(sample_size[1]),
                severity=severity,
            )
        )
    return columns


def _label_table_evidence(
    table: LabelTable,
    source_id: str,
    query: AEQuery,
    label_aliases: dict[str, str],
    dynamic_trials: Iterable[TrialContext] = (),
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

    columns = _label_columns(table, query, label_aliases)
    if columns is None:
        return [], [unparsed("\n".join((*table.headers, *table.rows)))]

    exclude = (*query.drugs, *label_aliases)
    trial = lookup_trial(caption, dynamic_trials)
    if trial is not None:
        trial_id = trial.nct_id
        trial_name = trial.name or caption_trial_name(
            caption, exclude=exclude, has_trial_id=True
        )
        phase = trial.phase or infer_phase(caption)
    else:
        nct = _NCT.search(caption)
        trial_id = None if nct is None else nct[0].upper()
        trial_name = caption_trial_name(
            caption, exclude=exclude, has_trial_id=trial_id is not None
        )
        phase = infer_phase(caption)
    indication = infer_indication(caption)
    if indication is None and trial is not None:
        indication = trial.indication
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
                    trial_id=trial_id,
                    trial_name=trial_name,
                    phase=phase,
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
    result: LabelSectionResult,
    query: AEQuery,
    *,
    dynamic_trials: Iterable[TrialContext] = (),
) -> tuple[list[AEEvidence], list[DiscardedExtraction]]:
    records, discarded = [], []
    requested_drug = canonical_drug(result.request.drug)
    trials = tuple(dynamic_trials)
    for label in result.results:
        label_aliases = (
            {
                alias: requested_drug
                for brand in label.brand_names
                if (alias := canonical_drug(brand)) and alias != requested_drug
            }
            if requested_drug in query.drugs
            else {}
        )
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
                        table, section.set_id, query, label_aliases, trials
                    )
                    records.extend(found)
                    discarded.extend(rejected)
    return records, discarded
