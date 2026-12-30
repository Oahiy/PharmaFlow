"""Extract AE evidence incrementally from successful lit-mcp results."""

import asyncio
import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import (
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, ValidationError

from agent.context import DATA_INSTRUCTIONS, data_block, model_config
from agent.references import structured_result
from mcp_servers.lit.models import (
    LabelSectionResult,
    NonBlank,
    PubMedSearchResult,
    SearchEvidenceResult,
    TrialAdverseEventsResult,
    TrialSearchResult,
)
from mcp_servers.lit.vocabulary import (
    canonical_drug,
    drugs_in,
    normalize_dose,
    normalize_spelling,
    term_key,
)

from .models import (
    AEEvidence,
    AEQuery,
    Attribution,
    DiscardedExtraction,
    DiscardReason,
    EvidenceBatch,
    Indication,
    Phase,
    Severity,
    unique_evidence,
)
from .parsers import parse_label_evidence, parse_trial_evidence, trial_table_coverage
from .registry import (
    Trial,
    TrialContext,
    find_trial,
    infer_indication,
    infer_phase,
    infer_trial_indication,
    lookup_trial,
    phase_from_list,
    trial_acronyms_from_pubmed,
    trial_acronyms_from_title,
    trial_for_primary_report,
)
from .scope import mentions_adverse_events, quote_numbers, scope_error

AE_EXTRACTOR = "AEExtractor"
AE_EXTRACTOR_PROMPT = (
    "你是 PharmaFlow AEExtractor。按 ae_query 从 document 抽取实际报告的英文不良事件数据。"
    "只输出 ae_query.drugs 指定药物的记录。"
    "terms 为空时只抽取汇总发生率，所有记录的 term 必须是 JSON null。"
    "例如 grade 3 and above treatment-related adverse events 是汇总口径，"
    "用 severity=grade_3_or_higher、attribution=treatment_related、term=null 表达。"
    "terms 非空时只取指定事件，term 逐字复制引句中的事件名，保留英式或美式拼写及大小写。"
    "保留不同口径的记录供核查。"
    "区分 CTCAE ≥3 级、3–4 级和 serious。只有原文明确归因时才填写 attribution。"
    "多个分级共用同一个事件及归因短语时，保留含发生率和共享短语的完整句。"
    "归因和分级应对应本条记录的发生率，适应症依据该治疗组的人群或研究题名。"
    "仅在原文给出百分比或同时给出事件人数、风险人群人数时抽取。"
    "使用实际接受治疗的安全性人群人数填入 at_risk。发生率原句已包含该分母数字时，quotes 只放该句。"
    "若发生率原句未直接写出该分母数字（例如仅写 n=20 [12%] 或用 patients 指代前文治疗人群），"
    "quotes 中必须同时附上同文档前文报告该组接受治疗人数的完整原句，使 affected、at_risk、percent 均在 quotes 中出现。"
    "保留原文的数字、拼写和标点。"
    "arm 必填。分母句或发生率句有完整组名时逐字复制，包括 group、arm 或 cohort，勿简写成药名。"
    "原文只用药名指明目标组时逐字复制药名。只有一个治疗组且引句只写 patients 时，从方法段给药描述逐字复制研究药名。"
    "无法归到指定治疗组的数据不抽取。"
    "trial 只复制 document 原文中逐字出现的 NCT 号或试验名（优先单独 NCT 号）；若 document 原文未出现则必须填 null，禁止凭外部知识补写。"
    "dose 只复制 document 原文中逐字出现且同时覆盖剂量和频次的连续片段，原文未出现则填 null。"
    "对原文中没能核实的可选字段填 null，禁止估算分母、计数、百分比或药物剂量。"
    "省略死亡数据。文档没有可抽取的记录时返回空列表。" + DATA_INSTRUCTIONS
)
_NCT = re.compile(r"NCT[0-9]{8}", re.IGNORECASE)


class ExtractedAE(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drug: NonBlank
    arm: NonBlank | None = Field(
        description="Verbatim treatment arm wording from the rate or denominator sentences."
    )
    trial: NonBlank | None = Field(
        description="One exact NCT ID or verbatim trial name from the document."
    )
    indication: Indication | None
    dose: NonBlank | None = Field(
        description="A contiguous verbatim span with the dose and dosing frequency."
    )
    combination_with: list[NonBlank]
    term: NonBlank | None = Field(
        description="Verbatim event name from the quote. Use null for aggregate rates."
    )
    severity: Severity
    attribution: Attribution | None = Field(
        description="Reported attribution, including one shared by coordinated severity items."
    )
    affected: int | None
    at_risk: int | None
    percent: FiniteFloat | None
    quotes: list[NonBlank] = Field(
        min_length=1,
        description="Complete source sentences in source order. Add a denominator sentence only if the rate sentence lacks it.",
    )


class AEExtraction(BaseModel):
    """Adverse-event rates with verbatim supporting sentences from one document."""

    model_config = ConfigDict(extra="forbid")

    records: list[ExtractedAE]


@dataclass(frozen=True)
class PubMedDocument:
    source_id: str
    text: str


def merge_pubmed_chunks(
    chunks: Iterable[tuple[str, str, str]],
) -> list[PubMedDocument]:
    """Join (PMID, citation ID, text) chunks in source order."""
    by_pmid: dict[str, dict[int, str]] = defaultdict(dict)
    for pmid, citation_id, text in chunks:
        index = int(citation_id.rsplit(":", 1)[1])
        by_pmid[pmid][index] = text
    return [
        PubMedDocument(
            f"PMID:{pmid}", "\n\n".join(parts[index] for index in sorted(parts))
        )
        for pmid, parts in by_pmid.items()
    ]


def pubmed_chunks(messages: Iterable[BaseMessage]) -> Iterator[tuple[str, str, str]]:
    """Read the PubMed chunks retained in successful evidence-search tool results."""
    for message in messages:
        if (
            isinstance(message, ToolMessage)
            and message.name == "search_evidence"
            and message.status == "success"
        ):
            result = SearchEvidenceResult.model_validate(structured_result(message))
            for match in result.results:
                if match.source_type == "pubmed":
                    yield match.source_id, match.citation_id, match.text


def _relevant(document: PubMedDocument, query: AEQuery) -> bool:
    text = normalize_spelling(document.text)
    if not drugs_in(document.text, query.drugs).intersection(query.drugs):
        return False
    if "adverse" in text or mentions_adverse_events(text):
        return True
    for term in query.term_keys:
        if term is None:
            continue
        if term in text:
            return True
        name, _, change = term.rpartition(" ")
        if change in {"increased", "decreased"} and f"{change} {name}" in text:
            return True
    return False


def _collapsed(text: str) -> str:
    return " ".join(text.split())


def _single[T](values: set[T]) -> T | None:
    return next(iter(values)) if len(values) == 1 else None


def discover_trials(
    messages: Sequence[BaseMessage], query: AEQuery
) -> list[TrialContext]:
    """Derive trial metadata from successful search_trials and PubMed tool outputs."""
    exclude = list(query.drugs)
    summaries = []
    documents: list[PubMedDocument] = []
    for message in messages:
        if not isinstance(message, ToolMessage) or message.status != "success":
            continue
        match message.name:
            case "get_label_section":
                label_result = LabelSectionResult.model_validate(
                    structured_result(message)
                )
                for label in label_result.results:
                    exclude.extend(label.brand_names)
            case "search_trials":
                trials_result = TrialSearchResult.model_validate(
                    structured_result(message)
                )
                summaries.extend(trials_result.results)
            case "search_pubmed":
                pubmed = PubMedSearchResult.model_validate(structured_result(message))
                for article in pubmed.results:
                    parts = (
                        article.title,
                        None if article.abstract is None else article.abstract.text,
                    )
                    documents.append(
                        PubMedDocument(
                            f"PMID:{article.pmid}",
                            "\n".join(part for part in parts if part is not None),
                        )
                    )
    documents.extend(merge_pubmed_chunks(pubmed_chunks(messages)))

    nct_order: list[str] = []
    trial_phases: dict[str, set[Phase]] = defaultdict(set)
    trial_indications: dict[str, set[Indication]] = defaultdict(set)
    trial_acronyms: dict[str, list[str]] = defaultdict(list)
    for summary in summaries:
        nct_id = summary.nct_id.upper()
        if find_trial(nct_id) is not None:
            continue
        if nct_id not in nct_order:
            nct_order.append(nct_id)
        if summary.phases is not None:
            phase = phase_from_list(summary.phases.results)
            if phase is not None:
                trial_phases[nct_id].add(phase)
        conditions = () if summary.conditions is None else summary.conditions.results
        indication = infer_trial_indication(conditions, summary.title)
        if indication is not None:
            trial_indications[nct_id].add(indication)
        trial_acronyms[nct_id].extend(
            trial_acronyms_from_title(summary.title, exclude=exclude)
        )

    pubmed_phases: dict[str, set[Phase]] = defaultdict(set)
    pubmed_indications: dict[str, set[Indication]] = defaultdict(set)
    pubmed_acronyms: dict[str, list[str]] = defaultdict(list)
    for document in documents:
        ncts = {match.upper() for match in _NCT.findall(document.text)}
        if len(ncts) != 1:
            continue
        (nct_id,) = ncts
        if find_trial(nct_id) is not None:
            continue
        if nct_id not in nct_order:
            nct_order.append(nct_id)
        phase = infer_phase(document.text)
        if phase is not None:
            pubmed_phases[nct_id].add(phase)
        indication = infer_indication(document.text)
        if indication is not None:
            pubmed_indications[nct_id].add(indication)
        pubmed_acronyms[nct_id].extend(
            trial_acronyms_from_pubmed(document.text, nct_id, exclude=exclude)
        )

    discovered: list[TrialContext] = []
    for nct_id in nct_order:
        phase = (
            _single(trial_phases[nct_id])
            if trial_phases[nct_id]
            else _single(pubmed_phases[nct_id])
        )
        indication = (
            _single(trial_indications[nct_id])
            if trial_indications[nct_id]
            else _single(pubmed_indications[nct_id])
        )
        seen_names: set[str] = set()
        names: list[str] = []
        for candidate in (*trial_acronyms[nct_id], *pubmed_acronyms[nct_id]):
            key = candidate.casefold()
            if key not in seen_names:
                seen_names.add(key)
                names.append(candidate)
        name = names[0] if names else None
        if name is None and phase is None and indication is None:
            continue
        discovered.append(
            TrialContext(
                nct_id=nct_id,
                name=name,
                phase=phase,
                indication=indication,
                aliases=tuple(names[1:]),
            )
        )
    return discovered


def enrich_record(
    record: AEEvidence, dynamic_trials: Sequence[TrialContext]
) -> AEEvidence:
    """Fill missing trial metadata on a record using discovered trial contexts."""
    if not dynamic_trials:
        return record
    if record.trial_id is not None:
        trial = lookup_trial(record.trial_id, dynamic_trials)
    elif record.source_type == "label":
        trial = lookup_trial(record.quote.partition("\n")[0], dynamic_trials)
    elif record.trial_name is not None:
        trial = lookup_trial(record.trial_name, dynamic_trials)
    else:
        trial = None
    if trial is None:
        return record
    updates: dict[str, object] = {}
    if record.trial_id is None:
        updates["trial_id"] = trial.nct_id
    if record.trial_name is None and trial.name is not None:
        updates["trial_name"] = trial.name
    if record.phase is None and trial.phase is not None:
        updates["phase"] = trial.phase
    if record.indication is None and trial.indication is not None:
        updates["indication"] = trial.indication
    return record.model_copy(update=updates) if updates else record


def enrich_records(
    records: Iterable[AEEvidence], dynamic_trials: Sequence[TrialContext]
) -> list[AEEvidence]:
    """Return only records whose missing trial metadata was filled."""
    if not dynamic_trials:
        return []
    enriched = []
    for record in records:
        updated = enrich_record(record, dynamic_trials)
        if updated != record:
            enriched.append(updated)
    return enriched


def _verified_record(
    document: PubMedDocument,
    text: str,
    extracted: ExtractedAE,
    drug: str,
    dynamic_trials: Sequence[TrialContext] = (),
) -> AEEvidence | DiscardedExtraction:
    def discard(reason: DiscardReason, detail: str) -> DiscardedExtraction:
        return DiscardedExtraction(
            source_id=document.source_id, reason=reason, detail=detail
        )

    located = []
    for quote in extracted.quotes:
        position = text.find(_collapsed(quote))
        if position < 0:
            return discard("quote_not_found", quote)
        located.append((position, quote))
    quotes = [quote for _, quote in sorted(located, key=lambda item: item[0])]
    quote = " … ".join(quotes)
    numbers = quote_numbers(quote)
    for field, value in (
        ("affected", extracted.affected),
        ("at_risk", extracted.at_risk),
        ("percent", extracted.percent),
    ):
        if value is not None and Decimal(str(value)) not in numbers:
            return discard("number_not_in_quote", f"{field}={value}: {quote}")
    if extracted.trial is not None and _collapsed(extracted.trial) not in text:
        return discard("trial_not_found", extracted.trial)
    if extracted.dose is not None and _collapsed(extracted.dose) not in text:
        return discard("dose_not_found", extracted.dose)
    arm = extracted.arm
    if arm is None or _collapsed(arm) not in text:
        return discard("invalid_record", f"无法在文档中核实组名 {arm!r}。{quote}")
    if canonical_drug(arm) == drug:
        full_name = re.search(
            rf"\bthe ({re.escape(arm)} (?:group|arm|cohort))\b",
            _collapsed(quote),
            re.IGNORECASE,
        )
        if full_name is not None:
            arm = full_name[1]

    trial = (
        trial_for_primary_report(document.source_id)
        if extracted.trial is None
        else lookup_trial(extracted.trial, dynamic_trials)
    )
    trial_id = None if trial is None else trial.nct_id
    if (
        trial is None
        and extracted.trial is not None
        and _NCT.fullmatch(extracted.trial)
    ):
        trial_id = extracted.trial.upper()
    if isinstance(trial, Trial):
        registry_indication = trial.indication
        indication = (
            extracted.indication if registry_indication is None else registry_indication
        )
        trusted_indication = registry_indication is not None
    elif extracted.indication is not None:
        indication = extracted.indication
        trusted_indication = False
    elif trial is not None and trial.indication is not None:
        indication = trial.indication
        trusted_indication = True
    else:
        indication = None
        trusted_indication = False
    try:
        record = AEEvidence(
            drug=drug,
            combination_with=extracted.combination_with,
            source_type="pubmed",
            source_id=document.source_id,
            trial_id=trial_id,
            trial_name=None if trial is None else trial.name,
            phase=None if trial is None else trial.phase,
            indication=indication,
            arm=arm,
            dose=None if extracted.dose is None else normalize_dose(extracted.dose),
            sample_size=extracted.at_risk,
            term=extracted.term,
            severity=extracted.severity,
            attribution=extracted.attribution,
            affected=extracted.affected,
            percent=extracted.percent,
            quote=quote,
        )
    except ValidationError as exc:
        return discard("invalid_record", str(exc))
    if error := scope_error(
        record,
        quotes,
        document.text,
        registry_indication=trusted_indication,
    ):
        return discard("scope_not_verified", f"{error} · {quote}")
    return record


async def extract_pubmed_documents(
    documents: Iterable[PubMedDocument],
    query: AEQuery,
    model: BaseChatModel,
    config: RunnableConfig,
    *,
    seen: Iterable[str] = (),
    dynamic_trials: Sequence[TrialContext] = (),
) -> EvidenceBatch:
    hashes = dict.fromkeys(seen)
    pending = []
    for document in documents:
        digest = sha256(document.text.encode()).hexdigest()
        if digest not in hashes and _relevant(document, query):
            pending.append(document)
            hashes[digest] = None
    if not pending:
        return EvidenceBatch(documents=list(hashes))

    schema = convert_to_openai_tool(AEExtraction)
    structured = model.with_structured_output(
        schema, method="function_calling", include_raw=True
    )
    query_block = data_block("ae_query", query.model_dump(mode="json"))
    terms = set(query.term_keys)

    async def extract(
        document: PubMedDocument,
    ) -> list[AEEvidence | DiscardedExtraction]:
        inputs = [
            SystemMessage(
                content="\n\n".join(
                    (
                        AE_EXTRACTOR_PROMPT,
                        query_block,
                        data_block(
                            "document",
                            {"source_id": document.source_id, "text": document.text},
                        ),
                    )
                )
            ),
            HumanMessage(content="抽取这份文档中的不良事件记录。"),
        ]
        output = await structured.ainvoke(
            inputs, model_config(config, inputs, "extractor", [schema])
        )
        if output["parsing_error"] is not None:
            raise ValueError(
                f"AEExtractor 输出无效：{output['raw']!r}；{output['parsing_error']}"
            ) from output["parsing_error"]
        try:
            extraction = AEExtraction.model_validate(output["parsed"])
        except ValidationError as exc:
            raise ValueError(f"AEExtractor 输出无效：{output['raw']!r}；{exc}") from exc

        verified = []
        text = _collapsed(document.text)
        for record in extraction.records:
            drug = canonical_drug(record.drug)
            term = None if record.term is None else term_key(record.term)
            if drug in query.drugs and term in terms:
                verified.append(
                    _verified_record(document, text, record, drug, dynamic_trials)
                )
        return verified

    records, discarded = [], []
    for result in await asyncio.gather(*(extract(document) for document in pending)):
        for item in result:
            if isinstance(item, AEEvidence):
                records.append(item)
            else:
                discarded.append(item)
    return EvidenceBatch(
        records=unique_evidence(records), discarded=discarded, documents=list(hashes)
    )


async def extract_batch(
    messages: Sequence[BaseMessage],
    batch: EvidenceBatch | None,
    query: AEQuery,
    model: BaseChatModel,
    config: RunnableConfig,
) -> EvidenceBatch:
    """Extract new tool data, reusing earlier excerpts of any touched PubMed paper."""
    previous = EvidenceBatch() if batch is None else batch
    dynamic_trials = discover_trials(messages, query)
    records = [enrich_record(record, dynamic_trials) for record in previous.records]
    discarded = list(previous.discarded)
    coverage = list(previous.trial_table_coverage)
    documents: list[PubMedDocument] = []
    new_messages = messages[previous.through :]
    for message in new_messages:
        if not isinstance(message, ToolMessage) or message.status != "success":
            continue
        match message.name:
            case "get_trial_adverse_events":
                trial = TrialAdverseEventsResult.model_validate(
                    structured_result(message)
                )
                records.extend(
                    parse_trial_evidence(trial, query, dynamic_trials=dynamic_trials)
                )
                coverage.extend(
                    trial_table_coverage(trial, query, dynamic_trials=dynamic_trials)
                )
            case "get_label_section":
                label = LabelSectionResult.model_validate(structured_result(message))
                found, rejected = parse_label_evidence(
                    label, query, dynamic_trials=dynamic_trials
                )
                records.extend(found)
                discarded.extend(rejected)
            case "search_pubmed":
                pubmed = PubMedSearchResult.model_validate(structured_result(message))
                for article in pubmed.results:
                    parts = (
                        article.title,
                        None if article.abstract is None else article.abstract.text,
                    )
                    documents.append(
                        PubMedDocument(
                            f"PMID:{article.pmid}",
                            "\n".join(part for part in parts if part is not None),
                        )
                    )

    chunks = list(pubmed_chunks(new_messages))
    if chunks:
        touched_pmids = {pmid for pmid, _, _ in chunks}
        earlier_chunks = [
            chunk
            for chunk in pubmed_chunks(messages[: previous.through])
            if chunk[0] in touched_pmids
        ]
        documents.extend(merge_pubmed_chunks([*earlier_chunks, *chunks]))
    pubmed_batch = await extract_pubmed_documents(
        documents,
        query,
        model,
        config,
        seen=previous.documents,
        dynamic_trials=dynamic_trials,
    )
    return EvidenceBatch(
        records=unique_evidence([*records, *pubmed_batch.records]),
        discarded=[*discarded, *pubmed_batch.discarded],
        through=len(messages),
        documents=pubmed_batch.documents,
        trial_table_coverage=coverage,
    )
