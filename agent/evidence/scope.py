"""Check PubMed scope claims against the quoted rate and study population."""

import re
from collections.abc import Iterator
from decimal import Decimal

from mcp_servers.lit.vocabulary import normalize_spelling

from .models import AEEvidence

_NUMBER = re.compile(
    r"(?<![\d.·])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:[.·]\d+)?(?!\d|[.·]\d)"
)
_STATEMENTS = re.compile(
    r"(?<=[.!?])\s+|\b(?:whereas|however|while|but)\b"
    # Keep an explicitly graded subset attached to the preceding event total.
    r"|;(?!\s*\d[\d,]*\s+(?:patients?|participants?)\s*\([\d.·]+\s*%\)\s+(?:had|experienced) grades?\b)"
    r"|,\s*(?=(?:of whom|of which|including)\b)"
)
_GRADE_THREE = r"(?:3|three)"
_AT_LEAST = r"(?:≥|>=)"
_SEVERITY = re.compile(
    rf"(?P<grade_3_to_4>\bgrades?[- ]*{_GRADE_THREE}\s*(?:or|to|through|[-–—/])\s*(?:4|four)\b)"
    rf"|(?P<grade_3_or_higher>\bgrades?[- ]*{_GRADE_THREE}\s*"
    r"(?:(?:or|and)\s+(?:above|higher|worse|greater)\b|\+|(?:to|through|[-–—])\s*(?:5|five)\b)"
    rf"|\bgrades?\s*{_AT_LEAST}\s*{_GRADE_THREE}\b"
    rf"|{_AT_LEAST}\s*grades?\s+{_GRADE_THREE}\b"
    rf"|{_AT_LEAST}\s*{_GRADE_THREE}(?=\s+(?:grades?\b|adverse\b|aes?\b|treatment[- ]related\b)))"
    r"|(?P<any_grade>\b(?:any|all)[ -]grades?\b)"
    r"|(?P<unsupported_grade>\bgrades?[- ]*(?:[1-5]|one|two|three|four|five)\b"
    r"(?:\s*(?:or|to|[-–—/])\s*(?:[1-5]|one|two|three|four|five)\b)?)"
    r"|(?P<non_serious>\b(?:non[ -]?|not )serious\b)"
    r"|(?P<serious>\bserious\b)"
)
_TREATMENT_RELATED = (
    r"(?:(?:treatment|drug|therapy)[- ]related|traes?"
    r"|(?:related|attribut(?:ed|able)) to (?:the )?(?:study )?(?:treatment|drug|therapy))"
)
_ATTRIBUTION = re.compile(
    rf"(?P<unrelated>\b(?:not (?:(?:considered|deemed|judged|assessed) )?(?:to be )?{_TREATMENT_RELATED}|unrelated to)\b)"
    rf"|(?P<treatment_related>\b{_TREATMENT_RELATED}\b)"
    r"|(?P<all_cause>\b(?:(?:all|any)[- ]cause"
    r"|(?:regardless|irrespective) of (?:causality|attribution|relatedness))\b)"
)
_EVENT = re.compile(
    r"\b(?:adverse[- ]events?|toxic effects?|toxicit(?:y|ies)|(?:tr)?aes?)\b"
)
_TREATMENT_CHANGE = re.compile(
    r"\b(?:discontinu(?:ations?|e[ds]?|ing)|"
    r"interruptions? of (?:the )?(?:dose|dosing|drug|treatment|therapy)|"
    r"(?:dose|dosing|drug|treatment|therapy) (?:(?:was|were) )?(?:reduc\w*|interrupt\w*))\b"
)
_CONSEQUENCE = re.compile(r"\b(?:(?:led|leads?|leading) to|result(?:ed|s|ing)? in)\b")
_OCCURRENCE = re.compile(
    r"\b(?:occurr\w*|report\w*|experienc\w*|affect\w*|observ\w*)\b"
)
_TRAILING_SCOPE = re.compile(r"\b(?:had|were|was|experienced|developed|reported)\b")
_PERCENTAGE = re.compile(r"\d+(?:[.·]\d+)?\s*%")
_PRECEDES_OUTCOME_RATE = re.compile(r"\b(?:in|for|among)\s*$")
_COORDINATED_GRADES = re.compile(r"\s*\([^()]*\d[^()]*\)\s*,?\s+and\s+")
POPULATIONS = {
    "NSCLC": re.compile(
        r"\b(?:nsclcs?|non[- ]small[- ]cell lung (?:cancers?|carcinomas?)"
        r"|carcinoma,\s*non[- ]small[- ]cell lung)\b"
    ),
    "CRC": re.compile(
        r"\b(?:m?crc|colorectal (?:cancers?|carcinomas?|adenocarcinomas?|neoplasms?))\b"
    ),
    "PDAC": re.compile(r"\b(?:pdac|pancreatic ductal adenocarcinomas?)\b"),
    "SOLID_TUMORS": re.compile(r"\bsolid tumou?rs?\b"),
}


def _number(token: str) -> Decimal:
    return Decimal(token.replace(",", "").replace("·", "."))


def quote_numbers(text: str) -> set[Decimal]:
    return {_number(match[0]) for match in _NUMBER.finditer(text)}


def mentions_adverse_events(normalized_text: str) -> bool:
    return _EVENT.search(normalized_text) is not None


def _severity_at_rate(
    statement: str, markers: list[re.Match[str]], rate: re.Match[str]
) -> int:
    """Return the applicable severity marker index, or -1 for unqualified totals."""
    for index in range(len(markers) - 1, -1, -1):
        if markers[index].end() <= rate.start():
            return index
    if markers:
        to_first_marker = statement[rate.end() : markers[0].start()].lstrip("% ")
        if _TRAILING_SCOPE.search(to_first_marker) and not _PERCENTAGE.search(
            to_first_marker
        ):
            return 0
    return -1


def _attributions(
    statement: str, fragment: str, markers: list[re.Match[str]], index: int
) -> set[str | None]:
    attribution = {match.lastgroup for match in _ATTRIBUTION.finditer(fragment)}
    if attribution or not markers:
        return attribution

    # A dash can introduce grades of the overall outcome named before it.
    intro = statement[: markers[0].start()].rstrip()
    if intro.endswith(("-", "–", "—")) and _EVENT.search(intro):
        return {match.lastgroup for match in _ATTRIBUTION.finditer(intro)}

    # Coordinated grades can share the event definition after the second grade.
    if 0 <= index < len(markers) - 1:
        first, second = markers[index : index + 2]
        if _COORDINATED_GRADES.fullmatch(statement[first.end() : second.start()]):
            suffix = statement[second.end() :].lstrip()
            match = _ATTRIBUTION.match(suffix)
            if match is not None and _EVENT.match(suffix[match.end() :].lstrip()):
                return {match.lastgroup}
    return attribution


def _is_consequence_rate(
    statement: str, rate: re.Match[str], event: re.Pattern[str]
) -> bool:
    before = statement[: rate.start()]
    # An earlier percentage can describe the incidence while a later one describes an action.
    clause = before.rpartition("%")[2]
    if _TREATMENT_CHANGE.search(clause):
        return True
    cause = _CONSEQUENCE.search(clause)
    if cause is not None and event.search(
        before, 0, len(before) - len(clause) + cause.start()
    ):
        return event.search(clause, cause.end()) is None
    if event.search(clause):
        return False

    # The denominator may be introduced before the adverse event, e.g. "In 7% of patients".
    after = statement[rate.end() :].lstrip("% ")
    next_rate = _PERCENTAGE.search(after)
    action = _TREATMENT_CHANGE.search(
        after, 0, len(after) if next_rate is None else next_rate.start()
    )
    if action is None or _OCCURRENCE.search(after, 0, action.start()):
        return False
    return next_rate is None or not _PRECEDES_OUTCOME_RATE.search(
        after[action.end() : next_rate.start()]
    )


def _rate_scopes(
    statement: str, record: AEEvidence, event: re.Pattern[str]
) -> Iterator[str]:
    rate = record.affected if record.percent is None else record.percent
    assert rate is not None
    amount = Decimal(str(rate))
    markers = list(_SEVERITY.finditer(statement))
    for match in _NUMBER.finditer(statement):
        if _number(match[0]) != amount:
            continue
        percent = statement[match.end() :].lstrip().startswith("%")
        if percent != (record.percent is not None) or any(
            marker.start() <= match.start() < marker.end() for marker in markers
        ):
            continue
        if _is_consequence_rate(statement, match, event):
            continue
        index = _severity_at_rate(statement, markers, match)
        severity = markers[index].lastgroup if index >= 0 else "any_grade"
        if severity != record.severity:
            continue
        start = markers[index].start() if index > 0 else 0
        end = markers[index + 1].start() if index + 1 < len(markers) else len(statement)
        fragment = statement[start:end]
        if record.term is not None and not event.search(fragment):
            continue
        if record.attribution is None or _attributions(
            statement, fragment, markers, index
        ) == {record.attribution}:
            yield fragment


def scope_error(
    record: AEEvidence, quotes: list[str], document: str, *, registry_indication: bool
) -> str | None:
    """Return the scope fields that could not be tied to the reported rate."""
    term = record.term_key
    terms = () if term is None else (term,)
    if term is not None:
        name, _, change = term.rpartition(" ")
        if change in {"increased", "decreased"}:
            terms += (f"{change} {name}",)
    event = (
        re.compile(
            r"(?<!\w)(?:" + "|".join(re.escape(name) for name in terms) + r")(?!\w)"
        )
        if terms
        else _EVENT
    )
    fragments = [
        fragment
        for quote in quotes
        for part in _STATEMENTS.split(normalize_spelling(quote))
        if event.search(part)
        for fragment in _rate_scopes(part, record, event)
    ]
    if not fragments:
        return f"severity={record.severity}, attribution={record.attribution}"
    if record.indication is None or registry_indication:
        return None
    for text in (" ".join(fragments), normalize_spelling(document.partition("\n")[0])):
        populations = {
            name for name, pattern in POPULATIONS.items() if pattern.search(text)
        }
        if populations:
            if populations == {record.indication}:
                return None
            return f"indication={record.indication}"
    if record.indication == "OTHER":
        return None
    return f"indication={record.indication}"
