import os
from collections import defaultdict
from collections.abc import Iterator
from io import BytesIO

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.language_models.fake_chat_models import FakeMessagesListChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.tools import tool
from PIL import Image
from pydantic import Field

os.environ["FASTMCP_ENV_FILE"] = os.devnull
os.environ["LANGGRAPH_STRICT_MSGPACK"] = "true"


class FakeChatModel(FakeMessagesListChatModel):
    received: list[list[BaseMessage]] = Field(default_factory=list)

    def bind_tools(self, tools, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.received.append(messages)
        return super()._generate(messages, stop, run_manager, **kwargs)


@pytest.fixture
def fake_chat_model():
    return FakeChatModel


class Task8Model(BaseChatModel):
    replies: dict[str, list[AIMessage | None]]
    received: dict[str, list[tuple[list[BaseMessage], tuple[str, ...]]]] = Field(
        default_factory=dict
    )
    disable_streaming: bool = True

    @property
    def _llm_type(self) -> str:
        return "task-8-fake"

    def bind_tools(self, tools, **kwargs):
        names = tuple(
            tool["function"]["name"] if isinstance(tool, dict) else tool.name
            for tool in tools
        )
        return self.bind(tools=names)

    def _reply(self, messages, tools):
        text = messages[0].text
        role = next(
            (
                role
                for role in (
                    "Planner",
                    "LitResearcher",
                    "MolAnalyst",
                    "Reporter",
                    "AEExtractor",
                )
                if text.startswith(f"你是 PharmaFlow {role}")
            ),
            None,
        )
        if role is None:
            role = "summary" if text.startswith("用中文简要概括") else "single"
        calls = self.received.setdefault(role, [])
        reply = self.replies[role][len(calls)]
        calls.append((messages, tools))
        if reply is None:
            raise RuntimeError(f"{role} 中断")
        return reply.model_copy(deep=True)

    def _generate(self, messages, stop=None, run_manager=None, *, tools=(), **kwargs):
        return ChatResult(
            generations=[ChatGeneration(message=self._reply(messages, tools))]
        )

    def _stream(
        self, messages, stop=None, run_manager=None, *, tools=(), **kwargs
    ) -> Iterator[ChatGenerationChunk]:
        reply = self._reply(messages, tools)
        yield ChatGenerationChunk(
            message=AIMessageChunk(
                content=reply.content,
                tool_calls=reply.tool_calls,
                invalid_tool_calls=reply.invalid_tool_calls,
            )
        )


@pytest.fixture
def task8_model():
    return Task8Model


@pytest.fixture
def plan_reply():
    def reply(*tasks, ae_query=None):
        args = {"tasks": list(tasks)}
        if ae_query is not None:
            args["ae_query"] = ae_query
        return AIMessage(
            content="规划原始回复",
            tool_calls=[
                {
                    "id": "plan",
                    "name": "Plan",
                    "args": args,
                }
            ],
        )

    return reply


@pytest.fixture
def extraction_reply():
    def reply(*records):
        return AIMessage(
            content="抽取原始回复",
            tool_calls=[
                {
                    "id": "extract",
                    "name": "AEExtraction",
                    "args": {"records": list(records)},
                }
            ],
        )

    return reply


@pytest.fixture
def mcp_tool():
    from agent.mcp_client import MCP_SERVER

    def for_server(server, **kwargs):
        def decorate(function):
            result = tool(**kwargs)(function)
            result.metadata = {MCP_SERVER: server}
            return result

        return decorate

    return for_server


@pytest.fixture
def analog_tools(mcp_tool):
    from mcp_servers.chem import tools
    from mcp_servers.chem.models import (
        DruglikeInput,
        EnumerateAnalogsInput,
        MoleculeInput,
    )

    calls = defaultdict(list)

    def run(operation, request):
        calls[operation.__name__].append(request)
        result = operation(request)
        return result.model_dump_json(), {
            "structured_content": result.model_dump(mode="json")
        }

    @mcp_tool("chem", response_format="content_and_artifact")
    def enumerate_analogs(request: EnumerateAnalogsInput):
        """Enumerate analogs with the local RDKit rules."""
        return run(tools.enumerate_analogs, request)

    @mcp_tool("chem", response_format="content_and_artifact")
    def compute_properties(request: MoleculeInput):
        """Compute descriptors with local RDKit."""
        return run(tools.compute_properties, request)

    @mcp_tool("chem", response_format="content_and_artifact")
    def filter_druglike(request: DruglikeInput):
        """Run local Lipinski and PAINS screening."""
        return run(tools.filter_druglike, request)

    return [enumerate_analogs, compute_properties, filter_druglike], calls


@pytest.fixture
def analog_replies(plan_reply):
    def replies(*tasks, parent="Cc1ccccc1", rationale="建议优先考虑增加极性基团。"):
        return {
            "Planner": [
                plan_reply(
                    {
                        "id": "mol",
                        "kind": "mol",
                        "goal": "为母核降低 LogP",
                        "tools": ["enumerate_analogs"],
                    },
                    *tasks,
                )
            ],
            "MolAnalyst": [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "enumerate_analogs",
                            "id": "enumerate",
                            "args": {"request": {"smiles": parent}},
                        }
                    ],
                ),
                AIMessage(content=rationale),
            ],
            "Reporter": [AIMessage(content="已经汇总分子性质。")],
        }

    return replies


@pytest.fixture
async def replayed_tool_message(evidence_chunks):
    from contextlib import nullcontext
    from unittest.mock import Mock

    from fastmcp import Client
    from langchain_core.messages import ToolMessage

    from mcp_servers.lit.config import LitSettings
    from mcp_servers.lit.http import open_http
    from mcp_servers.lit.server import create_server
    from rag.retrieval import RetrievalResult, Retriever, SearchHit

    settings = LitSettings(mode="replay")
    retriever = Mock(spec=Retriever)

    def search(query):
        return RetrievalResult(
            query,
            query,
            [
                SearchHit(chunk, 1.0)
                for chunk in reversed(evidence_chunks)
                if chunk.source_id in query.split()
            ],
        )

    retriever.search.side_effect = search
    server = create_server(
        lambda: open_http(settings),
        retriever_factory=lambda: nullcontext(retriever),
    )
    async with Client(server) as client:

        async def call(name, **request):
            result = await client.call_tool(name, {"request": request})
            assert result.structured_content is not None
            return ToolMessage(
                name=name,
                content=result.content[0].text,
                tool_call_id=name,
                artifact={"structured_content": result.structured_content},
            )

        yield call


@pytest.fixture
def ae_tools(mcp_tool, replayed_tool_message):
    @mcp_tool("lit", response_format="content_and_artifact")
    async def search_evidence(request: dict[str, str]):
        """Return local PubMed chunks selected by the query's source IDs."""
        message = await replayed_tool_message("search_evidence", **request)
        return message.content, message.artifact

    @mcp_tool("lit", response_format="content_and_artifact")
    async def get_trial_adverse_events(request: dict[str, str]):
        """Return the replayed ClinicalTrials.gov adverse-event results."""
        message = await replayed_tool_message("get_trial_adverse_events", **request)
        return message.content, message.artifact

    @mcp_tool("lit", response_format="content_and_artifact")
    async def get_label_section(request: dict[str, str | list[str]]):
        """Return the replayed openFDA label sections."""
        message = await replayed_tool_message("get_label_section", **request)
        return message.content, message.artifact

    return [search_evidence, get_trial_adverse_events, get_label_section]


@pytest.fixture(scope="session")
def evidence_chunks():
    from rag.chunks import parse_chunks
    from rag.config import CHUNKS_PATH

    return parse_chunks(CHUNKS_PATH.read_bytes())


@pytest.fixture
def corpus_matches(evidence_chunks):
    from mcp_servers.lit.models import EvidenceMatch, SearchEvidenceResult

    def payload(*source_ids):
        matches = [
            EvidenceMatch(
                **chunk.model_dump(exclude={"chunk_id"}),
                citation_id=chunk.chunk_id,
                rerank_score=1.0,
            )
            for chunk in reversed(evidence_chunks)
            if chunk.source_id in source_ids
        ]
        return SearchEvidenceResult(
            query="KRAS adverse events",
            expanded_query="KRAS adverse events",
            results=matches,
        ).model_dump(mode="json")

    return payload


@pytest.fixture
def pubmed_excerpt_tool(mcp_tool, corpus_matches):
    @mcp_tool("lit", response_format="content_and_artifact")
    async def search_evidence(request: dict[str, str]):
        """Return exactly one PubMed passage selected by citation ID."""
        citation = request["query"]
        _, pmid, _ = citation.split(":")
        result = corpus_matches(pmid)
        result["results"] = [
            item for item in result["results"] if item["citation_id"] == citation
        ]
        return "已找到片段", {"structured_content": result}

    return search_evidence


@pytest.fixture
def annotated_pubmed_record():
    from eval.conflicts.dataset import load_extraction

    records = {
        (record.source_id, record.term_key, record.severity): record
        for record in load_extraction()
        if record.source_type == "pubmed"
    }

    def find(pmid, term=None, severity="grade_3_or_higher"):
        expected = records[f"PMID:{pmid}", term, severity]
        extracted = expected.model_dump(
            include={
                "drug",
                "arm",
                "indication",
                "combination_with",
                "term",
                "severity",
                "attribution",
                "affected",
                "percent",
            },
        )
        extracted.update(
            trial=expected.trial_id,
            dose={
                "36764316": "960 mg once daily",
                "40783289": "600 mg adagrasib (twice a day orally)",
            }[pmid],
            at_risk=expected.sample_size,
            quotes=expected.quote.split(" … "),
        )
        return expected, extracted

    return find


@pytest.fixture
def png_bytes():
    with BytesIO() as output, Image.new("RGB", (2, 2), "white") as image:
        image.save(output, format="PNG")
        return output.getvalue()


@pytest.fixture
def python_call():
    def call(tool_call_id, code, dataset_ids=()):
        return {
            "name": "run_python",
            "id": tool_call_id,
            "args": {"request": {"code": code, "dataset_ids": list(dataset_ids)}},
        }

    return call
