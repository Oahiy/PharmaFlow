import httpx
import pytest
from pydantic import ValidationError

from mcp_servers.lit.http import make_client
from rag.chunks import Chunk, parse_chunks, write_chunks
from rag.config import CHUNKS_PATH, resolve_chunks_path
from rag.ingest import IngestRequest, ingest_corpus


def _word_tokens(text: str) -> int:
    return len(text.split())


def test_ingest_request_validates_sources_and_nct_format():
    with pytest.raises(ValidationError, match="至少需要提供"):
        IngestRequest()
    with pytest.raises(ValidationError):
        IngestRequest(nct_ids=["INVALID"])
    valid = IngestRequest(
        pubmed_queries=["osimertinib EGFR"],
        max_pubmed=25,
        drugs=["osimertinib"],
        nct_ids=["nct02296125"],
    )
    assert valid.nct_ids == ["NCT02296125"]


def test_resolve_chunks_path_respects_env_override(monkeypatch, tmp_path):
    monkeypatch.delenv("RAG_CHUNKS_PATH", raising=False)
    assert resolve_chunks_path(CHUNKS_PATH) == CHUNKS_PATH
    custom = tmp_path / "custom.jsonl"
    monkeypatch.setenv("RAG_CHUNKS_PATH", str(custom))
    assert resolve_chunks_path(CHUNKS_PATH) == custom.resolve()


async def test_ingest_corpus_combines_pubmed_trial_label_and_builtin(tmp_path):
    builtin = tmp_path / "builtin.jsonl"
    builtin_chunk = Chunk(
        chunk_id="pubmed:100:0",
        source_type="pubmed",
        source_id="100",
        title="Existing study",
        year=2024,
        section="Abstract",
        text="Existing KRAS chunk.",
        source_url="https://pubmed.ncbi.nlm.nih.gov/100/",
    )
    write_chunks(builtin, [builtin_chunk])

    pubmed_xml = """\
<?xml version="1.0" encoding="UTF-8"?>
<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation>
      <PMID>999001</PMID>
      <Article>
        <ArticleTitle>Osimertinib in EGFR-mutated NSCLC</ArticleTitle>
        <Abstract>
          <AbstractText Label="RESULTS">Grade 3 or higher adverse events occurred in 34% of patients.</AbstractText>
        </Abstract>
      </Article>
      <DateCompleted><Year>2025</Year></DateCompleted>
    </MedlineCitation>
  </PubmedArticle>
  <PubmedArticle>
    <MedlineCitation>
      <PMID>999002</PMID>
      <Article>
        <ArticleTitle>Editorial without abstract</ArticleTitle>
      </Article>
    </MedlineCitation>
  </PubmedArticle>
</PubmedArticleSet>
"""
    trial_with_results = {
        "protocolSection": {"identificationModule": {"nctId": "NCT02296125"}},
        "hasResults": True,
        "resultsSection": {
            "adverseEventsModule": {
                "frequencyThreshold": "5",
                "timeFrame": "Up to 28 days",
                "eventGroups": [
                    {
                        "id": "EG000",
                        "title": "Osimertinib",
                        "seriousNumAffected": 60,
                        "seriousNumAtRisk": 279,
                    }
                ],
                "seriousEvents": [
                    {
                        "term": "Pneumonitis",
                        "organSystem": "Respiratory disorders",
                        "stats": [
                            {"groupId": "EG000", "numAffected": 6, "numAtRisk": 279}
                        ],
                    }
                ],
            }
        },
    }
    trial_no_results = {
        "protocolSection": {"identificationModule": {"nctId": "NCT00000001"}},
        "hasResults": False,
    }
    openfda_label = {
        "meta": {"results": {"total": 1}},
        "results": [
            {
                "set_id": "tagrisso-set-id",
                "effective_time": "20260101",
                "openfda": {"brand_name": ["TAGRISSO"]},
                "warnings_and_cautions": [
                    "5.1 Interstitial Lung Disease/Pneumonitis occurred in 3.8% of patients."
                ],
                "adverse_reactions_table": [
                    (
                        "<table><caption>FLAURA NSCLC</caption><thead>"
                        "<tr><th rowspan='2'>Adverse Reactions</th><th colspan='2'>TAGRISSO N = 279</th></tr>"
                        "<tr><th>All Grades</th><th>Grade >=3</th></tr></thead>"
                        "<tr><td>Diarrhea</td><td>58</td><td>2.2</td></tr></table>"
                    )
                ],
            }
        ],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "esearch.fcgi" in url:
            return httpx.Response(
                200,
                json={"esearchresult": {"count": "2", "idlist": ["999001", "999002"]}},
            )
        if "efetch.fcgi" in url:
            return httpx.Response(200, text=pubmed_xml)
        if "/studies/NCT02296125" in url:
            return httpx.Response(200, json=trial_with_results)
        if "/studies/NCT00000001" in url:
            return httpx.Response(200, json=trial_no_results)
        if "OSIMERTINIB" in url:
            return httpx.Response(200, json=openfda_label)
        if "UNKNOWNDRUG" in url:
            return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})
        raise AssertionError(f"Unexpected URL: {url}")

    output_path = tmp_path / "custom_chunks.jsonl"
    async with make_client(httpx.MockTransport(handler)) as http:
        report = await ingest_corpus(
            IngestRequest(
                pubmed_queries=["osimertinib EGFR"],
                max_pubmed=10,
                drugs=["osimertinib", "unknowndrug"],
                nct_ids=["NCT02296125", "NCT00000001"],
                append_builtin=True,
            ),
            output_path=output_path,
            count_tokens=_word_tokens,
            http=http,
            builtin_path=builtin,
        )

    assert report.pubmed_articles == 2
    assert report.pubmed_without_abstract == ["999002"]
    assert report.trials_ingested == ["NCT02296125"]
    assert report.trials_without_results == ["NCT00000001"]
    assert report.labels_ingested == ["osimertinib"]
    assert report.labels_not_found == ["unknowndrug"]
    assert {item.field for item in report.missing_label_sections} == {
        "boxed_warning",
        "adverse_reactions",
    }

    written = parse_chunks(output_path.read_bytes())
    assert len(written) == report.chunk_count
    ids = {chunk.chunk_id for chunk in written}
    assert "pubmed:100:0" in ids
    assert "pubmed:999001:0" in ids
    assert any(cid.startswith("trial:NCT02296125:serious:") for cid in ids)
    assert any(
        cid.startswith("label:tagrisso-set-id:adverse_reactions_table:") for cid in ids
    )


async def test_ingest_corpus_rejects_empty_result(tmp_path):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": {"code": "NOT_FOUND"}})

    async with make_client(httpx.MockTransport(handler)) as http:
        with pytest.raises(ValueError, match="未获取到任何可入库的证据片段"):
            await ingest_corpus(
                IngestRequest(drugs=["unknowndrug"]),
                output_path=tmp_path / "empty.jsonl",
                count_tokens=_word_tokens,
                http=http,
            )
    assert not (tmp_path / "empty.jsonl").exists()
