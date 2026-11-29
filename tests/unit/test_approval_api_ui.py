import json
from functools import partial
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from httpx_sse import EventSource
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from pydantic import ValidationError
from streamlit.testing.v1 import AppTest

from agent.approvals import ApprovalInterrupt, ProposedAnalog
from agent.config import GraphSettings
from agent.graph import build_graph
from agent.templates import ScreeningTemplate
from api.main import claim_thread, router
from api.schemas import InterruptEvent, RunRequest
from mcp_servers.chem.models import EnumerateAnalogsInput, LipinskiThresholds
from mcp_servers.chem.tools import enumerate_analogs

APP = Path(__file__).resolve().parents[2] / "ui" / "app.py"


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


def test_ui_refreshes_for_approval_and_retries_edited_smiles(monkeypatch):
    thread, new_thread, user_id = str(uuid4()), str(uuid4()), str(uuid4())
    url = f"/api/threads/{thread}"
    enumeration = enumerate_analogs(
        EnumerateAnalogsInput(smiles="Cc1ccccc1", max_analogs=2)
    )
    proposal = ApprovalInterrupt(
        parent=enumeration.parent,
        analogs=[
            ProposedAnalog(**row.model_dump(), recommended=index == 0)
            for index, row in enumerate(enumeration.analogs)
        ],
        rationale="按 ΔLogP 说明选项。",
        suggested_template=ScreeningTemplate(
            target="KRAS G12C", thresholds=LipinskiThresholds()
        ),
    )
    event = InterruptEvent(
        thread_id=thread, interrupt_id="test-approval", proposal=proposal
    )
    state = {"next_nodes": [], "messages": []}
    submissions = []

    def api(request):
        path = request.url.path
        if path == url:
            return httpx.Response(200, json=state)
        if path == f"{url}/runs":
            assert json.loads(request.content)["user_id"] == user_id
            state["pending_approval"] = event.model_dump(
                exclude={"thread_id"}, mode="json"
            )
            state["next_nodes"] = ["MolAnalyst"]
            return httpx.Response(
                200, text=event.encode(), headers={"content-type": "text/event-stream"}
            )
        if path == f"{url}/resume":
            data = json.loads(request.content)
            submissions.append(data)
            if data["decision"]["approved_smiles"] == ["C1"]:
                return httpx.Response(
                    422,
                    json={
                        "detail": [
                            {
                                "loc": ["body", "decision", "approved_smiles", 0],
                                "msg": "非法 SMILES C1",
                            }
                        ]
                    },
                )
            del state["pending_approval"]
            state.update(
                next_nodes=[],
                messages=[
                    {
                        "role": "ai",
                        "content": "重算完成",
                        "tool_calls": [],
                        "invalid_tool_calls": [],
                    }
                ],
            )
            return httpx.Response(
                200,
                text='event: done\ndata: {"final_response":"重算完成"}\n\n',
                headers={"content-type": "text/event-stream"},
            )
        if path == "/api/threads":
            return httpx.Response(200, json={"thread_id": new_thread})
        assert path == f"/api/threads/{new_thread}"
        return httpx.Response(200, json={"next_nodes": [], "messages": []})

    monkeypatch.setattr(
        httpx, "Client", partial(httpx.Client, transport=httpx.MockTransport(api))
    )
    ui = AppTest.from_file(str(APP))
    ui.query_params["thread_id"] = thread
    ui.query_params["user_id"] = user_id
    ui.run()
    ui.chat_input[0].set_value("降低 LogP").run()
    assert not ui.exception
    assert ui.text_input[0].value == enumeration.analogs[0].smiles
    ui.checkbox[0].check()
    ui.text_input[0].set_value("C1")
    submit = next(button for button in ui.button if button.label == "提交审批")
    submit.click().run()
    assert not ui.exception
    assert ui.text_input[0].value == "C1"
    assert any("非法 SMILES C1" in error.value for error in ui.error)

    ui.text_input[0].set_value("CCO")
    next(
        checkbox for checkbox in ui.checkbox if checkbox.label == "保存为筛选模板"
    ).check()
    ui.number_input[0].set_value(620.0)
    ui.text_area[0].set_value("KRAS inhibitor\nNSCLC")
    next(button for button in ui.button if button.label == "提交审批").click().run()
    assert not ui.exception
    assert submissions[-1] == {
        "user_id": user_id,
        "decision": {
            "approved_smiles": ["CCO"],
            "save_template": True,
            "template": {
                "target": "KRAS G12C",
                "thresholds": LipinskiThresholds(max_mw=620).model_dump(),
                "search_terms": ["KRAS inhibitor", "NSCLC"],
            },
        },
    }
    assert ui.chat_message[0].markdown[0].value == "重算完成"
    ui.sidebar.button[0].click().run()
    assert ui.query_params["thread_id"] == new_thread
    assert ui.query_params["user_id"] == user_id
