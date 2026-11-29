"""Compare real-model PubMed extractions against the local Task 9 annotations."""

import argparse
import asyncio
import sys
from collections import defaultdict
from pathlib import Path

from langchain_core.language_models import BaseChatModel
from pydantic import ValidationError

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.config import LLMSettings, load_environment
from agent.evidence.extraction import (
    extract_pubmed_documents,
    merge_pubmed_chunks,
)
from agent.evidence.models import AEEvidence, AEQuery
from agent.llm import create_llm
from eval.conflicts.dataset import EXTRACTION_PATH, PUBMED_HOLDOUT_PATH, load_extraction
from rag.chunks import parse_chunks
from rag.config import CHUNKS_PATH


def compare(
    expected: list[AEEvidence], actual: list[AEEvidence], *, exact_quotes: bool = True
) -> int:
    excluded = None if exact_quotes else {"quote"}

    def scope(record: AEEvidence) -> tuple:
        return record.drug, record.term_key, record.severity, record.attribution

    pairs = []
    unmatched = []
    remaining = list(actual)
    for target in expected:
        found = next(
            (record for record in remaining if scope(record) == scope(target)), None
        )
        if found is None:
            unmatched.append(target)
        else:
            remaining.remove(found)
            pairs.append((target, found))

    differences = 0
    for target in unmatched:
        if remaining:
            fields = target.model_dump(exclude=excluded)
            closest = min(
                remaining,
                key=lambda record: sum(
                    value != fields[field]
                    for field, value in record.model_dump(exclude=excluded).items()
                ),
            )
            remaining.remove(closest)
            pairs.append((target, closest))
        else:
            print(f"  缺少记录 {target.model_dump_json()}")
            differences += 1
    for target, found in pairs:
        observed = found.model_dump()
        for field, value in target.model_dump(exclude=excluded).items():
            if observed[field] != value:
                print(
                    f"  {scope(target)} {field}\n    标注 {value!r}\n    抽取 {observed[field]!r}"
                )
                differences += 1
    for record in remaining:
        print(f"  多出记录 {record.model_dump_json()}")
        differences += 1
    return differences


async def check(model: BaseChatModel, annotations: Path = EXTRACTION_PATH) -> int:
    cases: dict[tuple[str, str | None], list[AEEvidence]] = defaultdict(list)
    for record in load_extraction(annotations):
        if record.source_type == "pubmed":
            cases[record.source_id, record.term_key].append(record)
    sources = {source_id for source_id, _ in cases}
    documents = {
        document.source_id: document
        for document in merge_pubmed_chunks(
            (chunk.source_id, chunk.chunk_id, chunk.text)
            for chunk in parse_chunks(CHUNKS_PATH.read_bytes())
            if chunk.source_type == "pubmed" and f"PMID:{chunk.source_id}" in sources
        )
    }
    differences = 0
    for (source_id, term), expected in cases.items():
        topic = "汇总" if term is None else term
        print(f"{source_id} {topic}")
        query = AEQuery(
            drugs=[record.drug for record in expected],
            terms=[] if term is None else [term],
        )
        batch = await extract_pubmed_documents([documents[source_id]], query, model, {})
        count = compare(
            expected, batch.records, exact_quotes=annotations != PUBMED_HOLDOUT_PATH
        )
        for discarded in batch.discarded:
            print(f"  丢弃记录 {discarded.reason} {discarded.detail}")
        if not count and not batch.discarded:
            print(f"  {len(expected)} 条记录与标注一致")
        differences += count + len(batch.discarded)
    return int(differences != 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--holdout", action="store_true", help="核对独立标注的留出摘要")
    options = parser.parse_args()
    load_environment()
    try:
        settings = LLMSettings.extraction_from_env()
    except ValidationError as exc:
        parser.error(str(exc))
    annotations = PUBMED_HOLDOUT_PATH if options.holdout else EXTRACTION_PATH
    return asyncio.run(check(create_llm(settings), annotations))


if __name__ == "__main__":
    raise SystemExit(main())
