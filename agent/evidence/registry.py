"""Trial-level facts used to align sources and scope supplementary searches."""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from mcp_servers.lit.vocabulary import ALIAS_GROUPS, normalize_spelling

from .models import AEConditions, Indication, Phase
from .scope import POPULATIONS


@dataclass(frozen=True)
class TrialContext:
    """Trial metadata discovered from tool outputs outside the curated registry."""

    nct_id: str
    name: str | None = None
    phase: Phase | None = None
    indication: Indication | None = None
    aliases: tuple[str, ...] = ()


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


_PHASE_MAP: dict[frozenset[str], Phase] = {
    frozenset({"PHASE1"}): "PHASE1",
    frozenset({"PHASE1", "PHASE2"}): "PHASE1_PHASE2",
    frozenset({"PHASE2"}): "PHASE2",
    frozenset({"PHASE3"}): "PHASE3",
    frozenset({"PHASE4"}): "PHASE4",
}
_PHASE_GROUPS: dict[str, Phase] = {
    "PHASE1": "PHASE1",
    "PHASE1_PHASE2": "PHASE1_PHASE2",
    "PHASE2": "PHASE2",
    "PHASE3": "PHASE3",
    "PHASE4": "PHASE4",
}
_PHASE_TOKEN = r"(?:[1-4][ab]?|i{1,3}[ab]?|iv)"
_PHASE_RE = re.compile(
    rf"\bphase(?:\s+|-)(?:"
    rf"(?P<PHASE1_PHASE2>(?:1[ab]?|i[ab]?)\s*(?:/|-|–|—|\band\b)\s*(?:phase(?:\s+|-))?(?:2[ab]?|ii[ab]?)\b"
    rf"(?!\s*(?:/|-|–|—)\s*(?:phase(?:\s+|-))?{_PHASE_TOKEN}\b))"
    rf"|(?P<UNSUPPORTED>{_PHASE_TOKEN}\s*(?:/|-|–|—)\s*(?:phase(?:\s+|-))?{_PHASE_TOKEN}\b)"
    rf"|(?P<PHASE1>(?:1[ab]?|i[ab]?)\b)"
    rf"|(?P<PHASE2>(?:2[ab]?|ii[ab]?)\b)"
    rf"|(?P<PHASE3>(?:3[ab]?|iii[ab]?)\b)"
    rf"|(?P<PHASE4>(?:4|iv)\b)"
    r")",
    re.IGNORECASE,
)
_INDICATION_NAMES: dict[str, Indication] = {
    "NSCLC": "NSCLC",
    "CRC": "CRC",
    "PDAC": "PDAC",
    "SOLID_TUMORS": "SOLID_TUMORS",
}
_NCT_RE = re.compile(r"\bNCT[0-9]{8}\b", re.IGNORECASE)
_KNOWN_DRUG_NAMES = frozenset(
    name.casefold() for group in ALIAS_GROUPS for name in group
)
_ACRONYM_STOPLIST = frozenset(
    {
        "nsclc",
        "sclc",
        "crc",
        "mcrc",
        "pdac",
        "hcc",
        "rcc",
        "aml",
        "cll",
        "cml",
        "all",
        "dlbcl",
        "mm",
        "mds",
        "tnbc",
        "her2",
        "egfr",
        "kras",
        "nras",
        "braf",
        "alk",
        "ros1",
        "met",
        "ret",
        "ntrk",
        "fgfr",
        "pik3ca",
        "brca",
        "brca1",
        "brca2",
        "msi",
        "msi-h",
        "dmmr",
        "tmb",
        "tmb-h",
        "pd-1",
        "pd-l1",
        "ctla-4",
        "vegf",
        "vegfr",
        "tki",
        "tkis",
        "egfr-tki",
        "egfr-tkis",
        "parp",
        "btk",
        "jak",
        "mtor",
        "ctcae",
        "meddra",
        "nci",
        "fda",
        "ema",
        "who",
        "nih",
        "ecog",
        "recist",
        "sae",
        "saes",
        "trae",
        "traes",
        "teae",
        "teaes",
        "ae",
        "aes",
        "ild",
        "pfs",
        "os",
        "orr",
        "dor",
        "dcr",
        "dfs",
        "efs",
        "rfs",
        "itt",
        "fas",
        "pp",
        "usa",
        "uk",
        "eu",
        "china",
        "japan",
        "asia",
        "europe",
        "global",
        "placebo",
        "control",
        "chemotherapy",
        "monotherapy",
        "combination",
        "safety",
        "efficacy",
        "patients",
        "subjects",
        "participants",
        "adults",
        "children",
        "pediatric",
        "phase",
        "grade",
        "grades",
        "table",
        "figure",
        "study",
        "trial",
        "cohort",
        "arm",
        "group",
        "qd",
        "bid",
        "tid",
        "qid",
        "q2w",
        "q3w",
        "q4w",
        "iv",
        "po",
        "sc",
        "im",
        "alt",
        "ast",
        "uln",
        "lln",
        "cns",
        "hiv",
        "aids",
        "covid",
        "covid-19",
        "copd",
        "g12c",
        "t790m",
        "l858r",
        "c797s",
        "v600e",
    }
)
_GENERIC_PREFIXES = (
    "phase ",
    "grade ",
    "grades ",
    "table ",
    "figure ",
    "stage ",
    "cohort ",
    "group ",
    "arm ",
    "version ",
    "part ",
    "study ",
    "trial ",
    "line ",
    "type ",
    "cycle ",
    "day ",
    "week ",
    "month ",
    "year ",
    "dose ",
    "section ",
)
_ACRONYM_CANDIDATE = re.compile(r"^[A-Z][A-Za-z0-9 -]{2,31}$")
_ALL_CAPS_ACRONYM = re.compile(r"^[A-Z][A-Z0-9-]{3,}(?:\s+\d+[A-Z]?)?$")
_MIXED_CAPS_ACRONYM = re.compile(r"[a-z][A-Z]|[A-Z]{2,}[a-z]")
_NUMBERED_ACRONYM = re.compile(r"^[A-Z][A-Za-z]{2,}[- ]\d+[A-Za-z]?$")
_ACRONYM_TOKEN = r"[A-Z][A-Za-z0-9-]*(?:\s+\d+[A-Za-z]?)?"
_TRAILING_PARENS = re.compile(r"\(([^()]+)\)\s*\.?\s*$")
_LEADING_COLON = re.compile(r"^\s*([A-Z][A-Za-z0-9 -]{2,31})\s*[:–—]\s+")
_NAMED_STUDY = re.compile(
    rf"\b({_ACRONYM_TOKEN})\s+(?:phase(?:\s+|-)\S+\s+)?(?:trial|study)\b"
)
_CAPTION_IN_TRIAL = re.compile(
    rf"\bin\s+(?:the\s+)?(?:(?:study|trial)\s+)?({_ACRONYM_TOKEN})\b"
)
_CAPTION_PARENS_TRIAL = re.compile(r"\(([^()]+)\)")
_CAPTION_TABLE = re.compile(r"^\s*(Table\s+\d+[A-Za-z]?)\b", re.IGNORECASE)


def phase_from_list(phases: Iterable[str]) -> Phase | None:
    """Map ClinicalTrials.gov phase list to the single Phase enum when unambiguous."""
    normalized = frozenset(
        value for phase in phases if (value := phase.strip().upper()) and value != "NA"
    )
    return _PHASE_MAP.get(normalized)


def infer_phase(text: str) -> Phase | None:
    """Infer a single unambiguous trial phase from English text."""
    found = {match.lastgroup for match in _PHASE_RE.finditer(text)}
    if len(found) != 1:
        return None
    (group,) = found
    return None if group is None else _PHASE_GROUPS.get(group)


def indication_matches(text: str) -> set[Indication]:
    """Return all known cancer populations explicitly mentioned in text."""
    normalized = normalize_spelling(text)
    return {
        _INDICATION_NAMES[name]
        for name, pattern in POPULATIONS.items()
        if pattern.search(normalized)
    }


def infer_indication(text: str) -> Indication | None:
    """Infer a single known indication from text, or None if absent/ambiguous."""
    matched = indication_matches(text)
    return next(iter(matched)) if len(matched) == 1 else None


def infer_trial_indication(conditions: Iterable[str], title: str) -> Indication | None:
    """Infer trial indication from structured conditions and title, defaulting to OTHER."""
    condition_list = [item.strip() for item in conditions if item.strip()]
    if condition_list:
        matched = indication_matches(" ".join(condition_list))
        if len(matched) == 1:
            return next(iter(matched))
        if len(matched) > 1:
            return None
    title_matched = indication_matches(title)
    if len(title_matched) == 1:
        return next(iter(title_matched))
    if len(title_matched) > 1:
        return None
    return "OTHER" if condition_list else None


def is_trial_acronym(candidate: str, *, exclude: Iterable[str] = ()) -> bool:
    """Check whether a token looks like a clinical trial acronym rather than plain prose."""
    cleaned = " ".join(candidate.strip().split())
    if not _ACRONYM_CANDIDATE.fullmatch(cleaned) or _NCT_RE.search(cleaned):
        return False
    lower = cleaned.casefold()
    excluded = {name.casefold() for name in exclude if name.strip()}
    if (
        lower in _ACRONYM_STOPLIST
        or lower in _KNOWN_DRUG_NAMES
        or lower in excluded
        or lower.startswith(_GENERIC_PREFIXES)
    ):
        return False
    parts = [part for part in re.split(r"[- ]+", lower) if part]
    if not parts or all(part in _ACRONYM_STOPLIST for part in parts):
        return False
    return bool(
        _ALL_CAPS_ACRONYM.fullmatch(cleaned)
        or _MIXED_CAPS_ACRONYM.search(cleaned)
        or _NUMBERED_ACRONYM.fullmatch(cleaned)
    )


def _unique_acronyms(
    candidates: Iterable[str], *, exclude: Iterable[str] = ()
) -> list[str]:
    seen: set[str] = set()
    found: list[str] = []
    for raw in candidates:
        cleaned = " ".join(raw.strip().split())
        key = cleaned.casefold()
        if key not in seen and is_trial_acronym(cleaned, exclude=exclude):
            seen.add(key)
            found.append(cleaned)
    return found


def trial_acronyms_from_title(title: str, *, exclude: Iterable[str] = ()) -> list[str]:
    """Extract likely trial acronyms from a study or article title."""
    candidates: list[str] = []
    if trailing := _TRAILING_PARENS.search(title):
        candidates.extend(trailing[1].split("/"))
    if leading := _LEADING_COLON.match(title):
        candidates.append(leading[1])
    candidates.extend(match[1] for match in _NAMED_STUDY.finditer(title))
    return _unique_acronyms(candidates, exclude=exclude)


def trial_acronyms_from_pubmed(
    text: str, nct_id: str, *, exclude: Iterable[str] = ()
) -> list[str]:
    """Extract trial acronyms linked to a single NCT ID in a PubMed title/abstract."""
    escaped = re.escape(nct_id)
    candidates: list[str] = []
    # Journal footer pattern, e.g. "FLAURA ClinicalTrials.gov number, NCT02296125."
    footer = re.compile(
        rf"\b({_ACRONYM_TOKEN})[\s;,]+ClinicalTrials\.gov(?:\s+(?:number|ID|identifier))?\s*[,:]?\s*{escaped}\b",
        re.IGNORECASE,
    )
    paren_nct = re.compile(
        rf"\b({_ACRONYM_TOKEN})\s*\(\s*(?:ClinicalTrials\.gov\s*(?:number|ID|identifier)?\s*[:,]?\s*)?{escaped}\s*\)",
        re.IGNORECASE,
    )
    candidates.extend(match[1] for match in footer.finditer(text))
    candidates.extend(match[1] for match in paren_nct.finditer(text))
    candidates.extend(match[1] for match in _NAMED_STUDY.finditer(text))
    candidates.extend(
        trial_acronyms_from_title(text.partition("\n")[0], exclude=exclude)
    )
    return _unique_acronyms(candidates, exclude=exclude)


def caption_trial_name(
    caption: str, *, exclude: Iterable[str] = (), has_trial_id: bool = False
) -> str | None:
    """Extract a concise trial or table label from an openFDA table caption."""
    candidates: list[str] = []
    candidates.extend(match[1] for match in _CAPTION_IN_TRIAL.finditer(caption))
    candidates.extend(match[1] for match in _NAMED_STUDY.finditer(caption))
    for match in _CAPTION_PARENS_TRIAL.finditer(caption):
        candidates.extend(match[1].split("/"))
    acronyms = _unique_acronyms(candidates, exclude=exclude)
    if acronyms:
        return acronyms[0]
    if not has_trial_id and (table := _CAPTION_TABLE.match(caption)):
        return " ".join(table[1].split())
    return None


def _trial_pattern(names: Iterable[str]) -> re.Pattern[str]:
    escaped = "|".join(re.escape(name) for name in names)
    return re.compile(
        rf"(?<![A-Za-z0-9-])(?:{escaped})(?!(?:[A-Za-z0-9]|-\d))",
        re.IGNORECASE,
    )


def lookup_trial(
    text: str, extra: Iterable[TrialContext] = ()
) -> Trial | TrialContext | None:
    """Find a trial in the curated registry first, then in discovered contexts."""
    if (curated := find_trial(text)) is not None:
        return curated
    for trial in extra:
        names = tuple(
            name
            for name in (trial.nct_id, trial.name, *trial.aliases)
            if name is not None
        )
        if names and _trial_pattern(names).search(text):
            return trial
    return None
