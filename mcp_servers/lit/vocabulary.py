"""Drug aliases, dosing schedules and AE term spelling shared by retrieval and extraction."""

import re
from collections.abc import Iterable

ALIAS_GROUPS = (
    ("sotorasib", "AMG 510", "LUMAKRAS"),
    ("adagrasib", "MRTX849", "KRAZATI"),
)


def _alias_pattern(name: str) -> re.Pattern[str]:
    parts = re.findall(r"[a-zA-Z]+|[0-9]+", name)
    return re.compile(r"\b" + r"[\s‐‑-]*".join(parts) + r"\b", re.IGNORECASE)


ALIAS_PATTERNS = tuple(
    tuple((name, _alias_pattern(name)) for name in group) for group in ALIAS_GROUPS
)
_DOSE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(mg(?:\s*/\s*m\\?\^?[2²])?)\b", re.IGNORECASE)
_FREQUENCIES = (
    ("QD", re.compile(r"\b(?:once\s+(?:daily|a\s+day)|QD)\b", re.IGNORECASE)),
    ("BID", re.compile(r"\b(?:twice\s+(?:daily|a\s+day)|BID)\b", re.IGNORECASE)),
    ("Q3W", re.compile(r"\b(?:every\s+3\s+weeks|Q3W)\b", re.IGNORECASE)),
)
_AE_AFFIXES = {
    "aemia": "emia",
    "aemic": "emic",
    "pnoea": "pnea",
    "rrhoea": "rrhea",
    "haem": "hem",
    "ischaem": "ischem",
    "oedem": "edem",
    "oesoph": "esoph",
    "leucocyt": "leukocyt",
    "leucopen": "leukopen",
    "tumour": "tumor",
}
_AE_AFFIX = re.compile("|".join(_AE_AFFIXES))

# Preserve the spelling rules that were used to hash existing evidence IDs.
_CHECKPOINT_SPELLINGS = {
    "diarrhoea": "diarrhea",
    "anaemia": "anemia",
    "oedema": "edema",
    "haemorrhage": "hemorrhage",
    "oesophag": "esophag",
}
_CHECKPOINT_SPELLING = re.compile(r"\b(?:" + "|".join(_CHECKPOINT_SPELLINGS) + ")")
_AE_CHANGE = re.compile(r"^(increased|decreased) (.+)$")


def _candidate_pattern(name: str) -> re.Pattern[str] | None:
    if re.fullmatch(r"[a-zA-Z0-9\s‐‑-]+", name):
        parts = re.findall(r"[a-zA-Z]+|[0-9]+", name)
        if not parts:
            return None
        return re.compile(r"\b" + r"[\s‐‑-]*".join(parts) + r"\b", re.IGNORECASE)
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", re.IGNORECASE)


def drugs_in(text: str, candidates: Iterable[str] = ()) -> set[str]:
    """Return canonical names of known or candidate drugs mentioned in text."""
    found = {
        group[0][0]
        for group in ALIAS_PATTERNS
        if any(pattern.search(text) for _, pattern in group)
    }
    for candidate in candidates:
        name = canonical_drug(candidate)
        if not name or name in found:
            continue
        pattern = _candidate_pattern(name)
        if pattern is not None and pattern.search(text):
            found.add(name)
    return found


def canonical_drug(name: str) -> str:
    """Map a complete alias to its generic name."""
    name = name.strip()
    for group in ALIAS_PATTERNS:
        if any(pattern.fullmatch(name) for _, pattern in group):
            return group[0][0]
    return name.casefold()


def normalize_dose(text: str) -> str | None:
    """Normalize the first amount and frequency explicitly present in text."""
    dose = _DOSE.search(text)
    if dose is None:
        return None
    frequencies = [
        (match.start(), code)
        for code, pattern in _FREQUENCIES
        if (match := pattern.search(text)) is not None
    ]
    if not frequencies:
        return None
    _, code = min(frequencies)
    unit = "mg/m2" if "/" in dose[2] else "mg"
    return f"{dose[1]} {unit} {code}"


def normalize_spelling(text: str) -> str:
    """Normalize British medical affixes, case and whitespace."""
    collapsed = " ".join(text.casefold().split())
    return _AE_AFFIX.sub(lambda match: _AE_AFFIXES[match[0]], collapsed)


def _event_key(normalized: str) -> str:
    return _AE_CHANGE.sub(r"\2 \1", normalized.rstrip(",").rstrip())


def term_key(term: str) -> str:
    """Normalize AE terms without merging synonyms such as ALT and its full name."""
    return _event_key(normalize_spelling(term))


def checkpoint_term_key(term: str) -> str:
    """Recreate the term component of an evidence ID written before affix normalization."""
    collapsed = " ".join(term.casefold().split())
    normalized = _CHECKPOINT_SPELLING.sub(
        lambda match: _CHECKPOINT_SPELLINGS[match[0]], collapsed
    )
    return _event_key(normalized)
