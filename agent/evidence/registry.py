"""Trial-level facts used to align sources and scope supplementary searches."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from .models import AEConditions, Indication, Phase


@dataclass(frozen=True)
class Trial:
    name: str
    nct_id: str
    drug: str
    phase: Phase
    indication: Indication | None
    aliases: tuple[str, ...]
    primary_reports: tuple[str, ...]


TRIALS = (
    # PMID:32955176 (phase 1, solid tumors), PMID:34919824 (phase 2, CRC),
    # PMID:37098232 and set_id c80a362c-7ac3-4894-a076-0691e68ef8c1 (NSCLC).
    Trial(
        "CodeBreaK 100",
        "NCT03600883",
        "sotorasib",
        "PHASE1_PHASE2",
        None,
        ("CodeBreak 100", "CodeBreak-100", "CodeBreak100"),
        ("PMID:32955176", "PMID:34919824", "PMID:37098232"),
    ),
    # NCT04303780 in the trial search recording; PMID:36764316.
    Trial(
        "CodeBreaK 200",
        "NCT04303780",
        "sotorasib",
        "PHASE3",
        "NSCLC",
        ("CodeBreak 200", "CodeBreak-200", "CodeBreak200"),
        ("PMID:36764316",),
    ),
    # PMID:37870968 and set_id c80a362c-7ac3-4894-a076-0691e68ef8c1.
    Trial(
        "CodeBreaK 300",
        "NCT05198934",
        "sotorasib",
        "PHASE3",
        "CRC",
        ("CodeBreak 300", "CodeBreak-300", "CodeBreak300"),
        ("PMID:37870968",),
    ),
    # PMID:37099736 (phase Ib and II, multiple tumors); PMID:35658005 (NSCLC).
    Trial(
        "KRYSTAL-1",
        "NCT03785249",
        "adagrasib",
        "PHASE1_PHASE2",
        None,
        ("KRYSTAL 1",),
        ("PMID:35658005", "PMID:37099736"),
    ),
    # NCT04685135 in the trial search recording; PMID:40783289.
    Trial(
        "KRYSTAL-12",
        "NCT04685135",
        "adagrasib",
        "PHASE3",
        "NSCLC",
        ("KRYSTAL 12",),
        ("PMID:40783289",),
    ),
)

_TRIAL_PATTERNS = tuple(
    (
        trial,
        re.compile(
            r"\b(?:"
            + "|".join(
                re.escape(name) for name in (trial.nct_id, trial.name, *trial.aliases)
            )
            + r")\b",
            re.IGNORECASE,
        ),
    )
    for trial in TRIALS
)


def find_trial(text: str) -> Trial | None:
    return next(
        (trial for trial, pattern in _TRIAL_PATTERNS if pattern.search(text)), None
    )


def trial_for_primary_report(source_id: str) -> Trial | None:
    """Look up study metadata for a verified primary report."""
    return next((trial for trial in TRIALS if source_id in trial.primary_reports), None)


def trials_for(drugs: Iterable[str], conditions: AEConditions) -> list[Trial]:
    requested = set(drugs)
    return [
        trial
        for trial in TRIALS
        if trial.drug in requested
        and (conditions.indication is None or trial.indication == conditions.indication)
        and (conditions.phase is None or trial.phase == conditions.phase)
    ]
