from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from httpx_sse import EventSource
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError

from agent.config import GraphSettings
from agent.graph import build_graph
from api.main import claim_thread, router
from api.schemas import RunRequest
from mcp_servers.chem.models import LipinskiThresholds


def events(response):
    return [
        (event.event, event.json())
        for event in EventSource(response.raise_for_status()).iter_sse()
    ]


async def test_api_exposes_pending_approval_validates_and_resumes(
    task8_model, analog_replies, analog_tools
):
    tools, calls = analog_tools
    model = task8_model(replies=analog_replies())
    store = InMemoryStore()
    graph = build_graph(
        model,
        tools,
        InMemorySaver(),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
        store=store,
    )
    app = FastAPI()
    app.include_router(router)
    app.state.graph = graph
    app.state.trace_for_thread = None
    app.dependency_overrides[claim_thread] = lambda: None
    thread, user_id = uuid4(), str(uuid4())
    url = f"/api/threads/{thread}"
    question = {
        "message": "给出 KRAS_G12C 的改造候选。",
        "user_id": user_id,
        "max_steps": 2,
    }
    decision = {"user_id": user_id, "decision": {"approved_smiles": ["CCO"]}}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (
            await client.post(f"/api/threads/{uuid4()}/resume", json=decision)
        ).status_code == 404
        run = events(await client.post(url + "/runs", json=question))
        assert ("node", {"node": "approve_analogs", "subtask_id": "mol"}) in run
        kind, event = run[-1]
        assert kind == "interrupt"
        assert event["thread_id"] == str(thread)
        assert event["proposal"]["parent"]["smiles"] == "Cc1ccccc1"
        assert all(kind != "done" for kind, _ in run)

        history = (await client.get(url)).raise_for_status().json()
        assert history["next_nodes"] == ["MolAnalyst"]
        assert history["incomplete_turn"] and history["step_count"] == 2
        assert history["pending_approval"] == {
            name: event[name] for name in ("interrupt_id", "proposal")
        }
        assert [row["role"] for row in history["messages"]] == ["human", "ai", "tool"]
        assert history["messages"][-1]["name"] == "enumerate_analogs"

        assert (await client.post(url + "/runs", json=question)).status_code == 409
        rejected = await client.post(
            url + "/resume",
            json={
                "user_id": user_id,
                "decision": {"approved_smiles": ["CCO", "C1", "O\n"]},
            },
        )
        assert rejected.status_code == 422
        assert [item["loc"] for item in rejected.json()["detail"]] == [
            ["body", "decision", "approved_smiles", 1],
            ["body", "decision", "approved_smiles", 2],
        ]
        assert "C1" in rejected.json()["detail"][0]["msg"]
        assert (
            await client.post(
                url + "/resume", json={**decision, "user_id": str(uuid4())}
            )
        ).status_code == 409
        assert (await client.get(url)).json() == history
        assert list(calls) == ["enumerate_analogs"]

        resumed = events(await client.post(url + "/resume", json=decision))
        assert ("node", {"node": "recompute_approved", "subtask_id": "mol"}) in resumed
        assert [data["node"] for kind, data in resumed if kind == "node"].count(
            "Critic"
        ) == 1
        assert resumed[-1][0] == "done"
        assert "人工编辑后批准 | `CCO`" in resumed[-1][1]["final_response"]
        completed = (await client.get(url)).raise_for_status().json()
        assert "pending_approval" not in completed
        assert completed["messages"][-1]["content"] == resumed[-1][1]["final_response"]
        assert (await client.post(url + "/resume", json=decision)).status_code == 409

    assert calls["filter_druglike"][0].thresholds == LipinskiThresholds()
    assert await store.asearch((user_id, "templates")) == []


@pytest.mark.parametrize(
    "user_id", ["name.other", "langgraph", "nul\x00byte", "white space"]
)
def test_invalid_store_namespace_is_rejected_in_api_request(user_id):
    with pytest.raises(ValidationError, match="user_id"):
        RunRequest(message="分析请求", user_id=user_id)
