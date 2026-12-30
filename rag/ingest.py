"""Ingest custom target PubMed, ClinicalTrials.gov, and openFDA evidence into a local corpus."""

import argparse
import asyncio
import logging
from contextlib import closing
from itertools import batched
from pathlib import Path
from typing import Self

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from qdrant_client import QdrantClient

from agent.config import load_environment
from mcp_servers.lit.config import LitSettings
from mcp_servers.lit.http import open_http
from mcp_servers.lit.labels import fetch_label
from mcp_servers.lit.models import (
    LabelSectionInput,
    NctId,
    NonBlank,
    TrialAdverseEventsInput,
    TrialSummary,
)
from mcp_servers.lit.pubmed import (
    PubMedArticleRecord,
    PubMedSearchResponse,
    parse_pubmed_articles,
)
from mcp_servers.lit.requests import (
    pubmed_corpus_search_url,
    pubmed_fetch_url,
    trial_adverse_events_url,
)
from mcp_servers.lit.trials import parse_adverse_events_response

from .build_corpus import (
    MissingLabelSection,
    label_chunks,
    pubmed_chunks,
    trial_chunks,
)
from .chunks import Chunk, TokenCounter, parse_chunks, write_chunks
from .config import CHUNKS_PATH, PROJECT_ROOT, RagSettings
from .embedding import load_chunk_token_counter
from .index import build_index
from .record_corpus import PUBMED_BATCH_SIZE

DEFAULT_CUSTOM_CHUNKS = PROJECT_ROOT / "data/corpus/custom_chunks.jsonl"
_ALL_LABEL_FIELDS = [
    "boxed_warning",
    "warnings_and_cautions",
    "adverse_reactions",
    "adverse_reactions_table",
]


class IngestRequest(BaseModel):
    """Validated parameters for building a user-specified local evidence corpus."""

    model_config = ConfigDict(extra="forbid")

    pubmed_queries: list[NonBlank] = Field(default_factory=list)
    max_pubmed: int = Field(default=50, ge=1, le=200)
    drugs: list[NonBlank] = Field(default_factory=list)
    nct_ids: list[NctId] = Field(default_factory=list)
    append_builtin: bool = False

    @field_validator("nct_ids", mode="before")
    @classmethod
    def normalize_nct_ids(cls, value: object) -> object:
        if isinstance(value, list):
            return [
                item.strip().upper() if isinstance(item, str) else item
                for item in value
            ]
        return value

    @model_validator(mode="after")
    def require_at_least_one_source(self) -> Self:
        if not (self.pubmed_queries or self.drugs or self.nct_ids):
            raise ValueError("至少需要提供 --pubmed-query、--drug 或 --nct 中的一项。")
        return self


class IngestReport(BaseModel):
    """Summary of chunks written and any unavailable upstream sources."""

    output_path: str
    chunk_count: int
    corpus_sha256: str
    pubmed_articles: int
    pubmed_without_abstract: list[str]
    trials_ingested: list[str]
    trials_without_results: list[str]
    labels_ingested: list[str]
    labels_not_found: list[str]
    missing_label_sections: list[MissingLabelSection]
    indexed: bool = False


async def _fetch_pubmed_queries(
    queries: list[str], max_pubmed: int, http: httpx.AsyncClient
) -> list[PubMedArticleRecord]:
    pmids: list[str] = []
    seen: set[str] = set()
    for query in queries:
        response = await http.get(pubmed_corpus_search_url(query, max_pubmed))
        for pmid in PubMedSearchResponse.model_validate_json(
            response.content
        ).hits.pmids:
            if pmid not in seen:
                seen.add(pmid)
                pmids.append(pmid)
    articles: list[PubMedArticleRecord] = []
    for batch in batched(pmids, PUBMED_BATCH_SIZE):
        response = await http.get(pubmed_fetch_url(batch))
        articles.extend(parse_pubmed_articles(response.content, batch))
    return articles


def _dedupe_chunks(chunks: list[Chunk]) -> list[Chunk]:
    unique: dict[str, Chunk] = {}
    for chunk in chunks:
        unique.setdefault(chunk.chunk_id, chunk)
    return list(unique.values())


async def ingest_corpus(
    request: IngestRequest,
    *,
    output_path: Path,
    count_tokens: TokenCounter,
    http: httpx.AsyncClient,
    builtin_path: Path = CHUNKS_PATH,
) -> IngestReport:
    """Fetch requested public evidence via lit-mcp's HTTP layer and write chunks JSONL."""
    chunks: list[Chunk] = []
    if request.append_builtin:
        chunks.extend(parse_chunks(builtin_path.read_bytes()))

    pubmed_without_abstract: list[str] = []
    articles = (
        await _fetch_pubmed_queries(request.pubmed_queries, request.max_pubmed, http)
        if request.pubmed_queries
        else []
    )
    for article in articles:
        built = pubmed_chunks(article, count_tokens)
        if built:
            chunks.extend(built)
        else:
            pubmed_without_abstract.append(article.pmid)

    trials_ingested: list[str] = []
    trials_without_results: list[str] = []
    for nct_id in dict.fromkeys(request.nct_ids):
        trial_request = TrialAdverseEventsInput(nct_id=nct_id)
        response = await http.get(trial_adverse_events_url(trial_request))
        parsed = parse_adverse_events_response(response.content, nct_id)
        if parsed.adverse_events is None:
            trials_without_results.append(nct_id)
            continue
        summary = TrialSummary(
            nct_id=nct_id,
            title=nct_id,
            overall_status=None,
            conditions=None,
            interventions=None,
            phases=None,
        )
        chunks.extend(trial_chunks(summary, parsed.adverse_events, count_tokens))
        trials_ingested.append(nct_id)

    labels_ingested: list[str] = []
    labels_not_found: list[str] = []
    missing_label_sections: list[MissingLabelSection] = []
    for drug in dict.fromkeys(request.drugs):
        label_request = LabelSectionInput(drug=drug, fields=_ALL_LABEL_FIELDS)
        fetched = await fetch_label(label_request, http)
        if fetched is None:
            labels_not_found.append(drug)
            continue
        (label,) = fetched.results
        built, missing = label_chunks(drug, label, count_tokens)
        chunks.extend(built)
        labels_ingested.append(drug)
        missing_label_sections.extend(
            MissingLabelSection(set_id=label.set_id, drug=drug, field=field)
            for field in missing
        )

    deduped = _dedupe_chunks(chunks)
    if not deduped:
        raise ValueError(
            "未获取到任何可入库的证据片段，请调整检索词、药物名或 NCT 号。"
        )
    digest = write_chunks(output_path, deduped)
    return IngestReport(
        output_path=str(output_path),
        chunk_count=len(deduped),
        corpus_sha256=digest,
        pubmed_articles=len(articles),
        pubmed_without_abstract=pubmed_without_abstract,
        trials_ingested=trials_ingested,
        trials_without_results=trials_without_results,
        labels_ingested=labels_ingested,
        labels_not_found=labels_not_found,
        missing_label_sections=missing_label_sections,
    )


async def _run_cli(
    request: IngestRequest, *, output_path: Path, rebuild_index: bool
) -> IngestReport:
    rag_settings = RagSettings.from_env()
    count_tokens = load_chunk_token_counter(rag_settings.cache_path)
    lit_settings = LitSettings.from_env()
    if lit_settings.mode == "replay":
        lit_settings = lit_settings.model_copy(update={"mode": "live"})
    async with open_http(lit_settings) as http:
        report = await ingest_corpus(
            request,
            output_path=output_path,
            count_tokens=count_tokens,
            http=http,
        )
    if rebuild_index:
        corpus_bytes = output_path.read_bytes()
        with closing(QdrantClient(url=str(rag_settings.qdrant_url))) as client:
            build_index(client, corpus_bytes, rag_settings.cache_path)
        report = report.model_copy(update={"indexed": True})
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pubmed-query",
        action="append",
        default=[],
        help="PubMed 英文检索式（可重复多次传入）。",
    )
    parser.add_argument(
        "--max-pubmed",
        type=int,
        default=50,
        help="每条 PubMed 检索式最多拉取的论文数（1–200，默认 50）。",
    )
    parser.add_argument(
        "--drug",
        action="append",
        default=[],
        help="需要拉取 openFDA 说明书的英文通用药名（可重复多次传入）。",
    )
    parser.add_argument(
        "--nct",
        action="append",
        default=[],
        help="需要拉取 ClinicalTrials.gov 不良事件表的 NCT 号（可重复多次传入）。",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_CUSTOM_CHUNKS,
        help=f"输出语料 JSONL 路径（默认 {DEFAULT_CUSTOM_CHUNKS.relative_to(PROJECT_ROOT)}）。",
    )
    parser.add_argument(
        "--append-builtin",
        action="store_true",
        help="保留并合并仓库内置语料（按 chunk_id 去重）。",
    )
    parser.add_argument(
        "--index",
        action="store_true",
        help="拉取完成后立即重建本地 Qdrant 混合检索索引。",
    )
    args = parser.parse_args()
    load_environment()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    request = IngestRequest(
        pubmed_queries=args.pubmed_query,
        max_pubmed=args.max_pubmed,
        drugs=args.drug,
        nct_ids=args.nct,
        append_builtin=args.append_builtin,
    )
    output_path = (PROJECT_ROOT / args.output).resolve()
    report = asyncio.run(
        _run_cli(request, output_path=output_path, rebuild_index=args.index)
    )
    print(report.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
