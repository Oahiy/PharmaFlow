from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import FastAPI
from httpx_sse import EventSource
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.store.memory import InMemoryStore
from test_multi_graph import request as tool_request
from test_multi_graph import task

from agent.config import GraphSettings
from agent.graph import build_graph
from agent.templates import ScreeningTemplate
from api.main import claim_thread, router
from api.uploads import UploadSettings
from mcp_servers.chem.models import ExportPropertiesInput, LipinskiThresholds
from mcp_servers.chem.tools import export_properties
from sandbox import artifacts

SOTORASIB_QUERY = {
    "drugs": ["sotorasib"],
    "terms": [],
    "indication": "NSCLC",
    "phase": "PHASE3",
    "severity": "grade_3_or_higher",
    "attribution": "treatment_related",
}


def sse_events(response: httpx.Response) -> list[tuple[str, dict]]:
    return [
        (event.event, event.json())
        for event in EventSource(response.raise_for_status()).iter_sse()
    ]


def build_workbench_app(graph, *, upload_settings: UploadSettings | None = None):
    app = FastAPI()
    app.include_router(router)
    app.state.graph = graph
    app.state.trace_for_thread = None
    if upload_settings is not None:
        app.state.upload_settings = upload_settings
    app.dependency_overrides[claim_thread] = lambda: None
    return app


async def test_molecule_preview_renders_mcs_diff_highlight_and_descriptors():
    app = FastAPI()
    app.include_router(router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/molecules/preview",
            json={
                "smiles": "Cc1ccccn1",
                "reference_smiles": "Cc1ccccc1",
                "thresholds": {"max_mw": 200, "max_logp": 3.0},
            },
        )
        data = response.raise_for_status().json()
        assert data["valid"] is True
        assert data["error"] is None
        assert data["canonical_smiles"] == "Cc1ccccn1"
        assert "<svg" in data["svg"] and "</svg>" in data["svg"]
        assert len(data["highlighted_atoms"]) == 1
        assert data["delta_logp"] < 0
        assert data["properties"]["mw"] == pytest.approx(93.129, abs=0.05)
        assert data["screening"]["passes_filter"] is True

        edited = await client.post(
            "/api/molecules/preview",
            json={
                "smiles": "COc1ccc(-c2ccc(O)cc2)cc1",
                "reference_smiles": "CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1",
            },
        )
        edited_data = edited.raise_for_status().json()
        assert edited_data["valid"] is True
        assert len(edited_data["highlighted_atoms"]) == 3
        assert edited_data["delta_logp"] < -2.0


async def test_molecule_preview_reports_invalid_and_multifragment_smiles():
    app = FastAPI()
    app.include_router(router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for invalid in ("C1", "CCO\n", "CCO.Cl"):
            data = (
                (await client.post("/api/molecules/preview", json={"smiles": invalid}))
                .raise_for_status()
                .json()
            )
            assert data["valid"] is False
            assert data["error"] is not None
            assert data["svg"] is None

        bad_ref = await client.post(
            "/api/molecules/preview",
            json={"smiles": "CCO", "reference_smiles": "C1"},
        )
        assert bad_ref.status_code == 422


async def test_batch_svg_preserves_order_and_marks_invalid_entries():
    app = FastAPI()
    app.include_router(router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        payload = (
            (
                await client.post(
                    "/api/molecules/batch-svg",
                    json={
                        "smiles": ["Cc1ccccn1", "not-a-smiles", "CCO"],
                        "reference_smiles": "Cc1ccccc1",
                    },
                )
            )
            .raise_for_status()
            .json()
        )
        items = payload["items"]
        assert [item["smiles"] for item in items] == [
            "Cc1ccccn1",
            "not-a-smiles",
            "CCO",
        ]
        assert items[0]["valid"] is True
        assert "<svg" in items[0]["svg"]
        assert len(items[0]["highlighted_atoms"]) == 1
        assert items[1] == {
            "smiles": "not-a-smiles",
            "valid": False,
            "canonical_smiles": None,
            "svg": None,
            "highlighted_atoms": [],
        }
        assert items[2]["valid"] is True
        assert "<svg" in items[2]["svg"]


async def test_datasets_list_preview_and_download_across_builtin_uploaded_and_derived(
    tmp_path, monkeypatch
):
    uploads = tmp_path / "uploads"
    derived = tmp_path / "derived"
    monkeypatch.setenv("UPLOAD_DIR", str(uploads))
    monkeypatch.setenv("DERIVED_DIR", str(derived))
    app = FastAPI()
    app.include_router(router)
    app.state.upload_settings = UploadSettings.from_env()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        upload = (
            await client.post(
                "/api/datasets/upload",
                files={
                    "file": (
                        "batch.csv",
                        b"name,smiles\nethanol,CCO\ntoluene,Cc1ccccc1\n",
                        "text/csv",
                    )
                },
            )
        ).raise_for_status()
        uploaded_id = upload.json()["dataset_id"]
        exported = export_properties(ExportPropertiesInput(dataset_id=uploaded_id))
        derived_id = exported.dataset_id
        assert derived_id is not None

        listing = (await client.get("/api/datasets")).raise_for_status().json()
        datasets = listing["datasets"]
        assert datasets[0]["dataset_id"] == "candidates"
        assert datasets[0]["kind"] == "builtin"
        by_id = {item["dataset_id"]: item for item in datasets}
        assert by_id[uploaded_id]["kind"] == "uploaded"
        assert by_id[uploaded_id]["row_count"] == 2
        assert by_id[derived_id]["kind"] == "derived"
        assert "qed" in by_id[derived_id]["columns"]

        preview = (
            (
                await client.get(
                    f"/api/datasets/{uploaded_id}/preview",
                    params={"limit": 1, "offset": 1},
                )
            )
            .raise_for_status()
            .json()
        )
        assert preview == {
            "dataset_id": uploaded_id,
            "kind": "uploaded",
            "columns": ["name", "smiles"],
            "total_rows": 2,
            "offset": 1,
            "limit": 1,
            "rows": [{"name": "toluene", "smiles": "Cc1ccccc1"}],
        }

        download = await client.get(f"/api/datasets/{derived_id}/download")
        assert download.status_code == 200
        assert download.headers["x-content-type-options"] == "nosniff"
        assert "smiles,mw,logp" in download.text or "qed" in download.text

        assert (
            await client.get("/api/datasets/upload_missing/preview")
        ).status_code == 404
        assert (
            await client.get("/api/datasets/upload_missing/download")
        ).status_code == 404
        assert (await client.get("/api/datasets/bad.id/preview")).status_code == 422
        assert (await client.get("/api/datasets/-invalid/download")).status_code == 422
        assert (
            await client.get("/api/datasets/..%2Fpyproject/preview")
        ).status_code == 404


async def test_user_templates_crud_normalizes_target_and_isolates_users(
    fake_chat_model,
):
    store = InMemoryStore()
    graph = build_graph(fake_chat_model(responses=[]), [], InMemorySaver(), store=store)
    app = build_workbench_app(graph)
    alice, bob = str(uuid4()), str(uuid4())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (
            (await client.get(f"/api/users/{alice}/templates"))
            .raise_for_status()
            .json()
        ) == {"templates": []}

        created = (
            await client.put(
                f"/api/users/{alice}/templates/kras-g12c",
                json={
                    "thresholds": {
                        "max_mw": 620,
                        "max_logp": 5.5,
                        "max_hbd": 5,
                        "max_hba": 10,
                        "max_violations": 1,
                    },
                    "search_terms": ["KRAS G12C", "NSCLC"],
                },
            )
        ).raise_for_status()
        record = created.json()
        assert record["target"] == "KRAS G12C"
        assert record["thresholds"]["max_mw"] == 620.0
        assert record["search_terms"] == ["KRAS G12C", "NSCLC"]
        assert record["updated_at"]

        listed = (
            (await client.get(f"/api/users/{alice}/templates"))
            .raise_for_status()
            .json()
        )
        assert [item["target"] for item in listed["templates"]] == ["KRAS G12C"]
        assert (
            (await client.get(f"/api/users/{bob}/templates")).raise_for_status().json()
        ) == {"templates": []}

        assert (
            await client.put(
                f"/api/users/{alice}/templates/---",
                json={"thresholds": LipinskiThresholds().model_dump()},
            )
        ).status_code == 422
        assert (await client.get("/api/users/bad.user/templates")).status_code == 422
        assert (await client.get("/api/users/langgraph/templates")).status_code == 422

        deleted = await client.delete(f"/api/users/{alice}/templates/KRAS%20G12C")
        assert deleted.status_code == 204
        assert (
            await client.delete(f"/api/users/{alice}/templates/KRAS%20G12C")
        ).status_code == 404


async def test_thread_directory_tracks_lifecycle_rename_and_delete(
    fake_chat_model, tmp_path, monkeypatch, png_bytes
):
    monkeypatch.setattr(artifacts, "ARTIFACTS_DIR", tmp_path / "artifacts")
    store = InMemoryStore()
    model = fake_chat_model(
        responses=[AIMessage(content="第一轮回答"), AIMessage(content="第二轮回答")]
    )
    graph = build_graph(model, [], InMemorySaver(), store=store)
    app = build_workbench_app(graph)
    alice, bob = str(uuid4()), str(uuid4())

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        created = (
            await client.post("/api/threads", json={"user_id": alice})
        ).raise_for_status()
        thread_id = created.json()["thread_id"]
        initial = (
            (await client.get("/api/threads", params={"user_id": alice}))
            .raise_for_status()
            .json()
        )
        assert [item["thread_id"] for item in initial["threads"]] == [thread_id]
        assert initial["threads"][0]["title"] == "新会话"
        assert initial["threads"][0]["status"] == "idle"

        first = sse_events(
            await client.post(
                f"/api/threads/{thread_id}/runs",
                json={
                    "user_id": alice,
                    "message": "分析 sotorasib 与 adagrasib 的不良事件对比",
                    "dataset_id": "candidates",
                },
            )
        )
        assert first[-1][0] == "done"

        after_first = (
            (await client.get("/api/threads", params={"user_id": alice}))
            .raise_for_status()
            .json()["threads"][0]
        )
        assert after_first["title"] == "分析 sotorasib 与 adagrasib 的不良事件对比"
        assert after_first["status"] == "idle"
        assert after_first["dataset_id"] == "candidates"

        renamed = (
            (
                await client.patch(
                    f"/api/threads/{thread_id}",
                    json={"user_id": alice, "title": "KRAS 临床核查"},
                )
            )
            .raise_for_status()
            .json()
        )
        assert renamed["title"] == "KRAS 临床核查"
        assert renamed["custom_title"] is True

        sse_events(
            await client.post(
                f"/api/threads/{thread_id}/runs",
                json={"user_id": alice, "message": "继续追问"},
            )
        )
        after_second = (
            (await client.get("/api/threads", params={"user_id": alice}))
            .raise_for_status()
            .json()["threads"][0]
        )
        assert after_second["title"] == "KRAS 临床核查"

        # Seed a sandbox artifact directory to verify deletion cleans it up too.
        artifacts.publish_artifacts(
            UUID(thread_id),
            "msg-1",
            "call-1",
            {"plot.png": png_bytes},
        )
        assert (artifacts.ARTIFACTS_DIR / thread_id).is_dir()

        assert (
            await client.patch(
                f"/api/threads/{thread_id}",
                json={"user_id": bob, "title": "越权改名"},
            )
        ).status_code == 404
        assert (
            await client.delete(f"/api/threads/{thread_id}", params={"user_id": bob})
        ).status_code == 404

        assert (
            await client.delete(f"/api/threads/{thread_id}", params={"user_id": alice})
        ).status_code == 204
        assert (
            (await client.get("/api/threads", params={"user_id": alice}))
            .raise_for_status()
            .json()
        ) == {"threads": []}
        assert (
            await client.get(f"/api/threads/{thread_id}")
        ).raise_for_status().json()["exists"] is False
        assert not (artifacts.ARTIFACTS_DIR / thread_id).exists()


async def test_multi_sse_emits_plan_and_critic_events_and_exposes_ae_comparison(
    task8_model, plan_reply, ae_tools, annotated_pubmed_record, extraction_reply
):
    expected_record, raw = annotated_pubmed_record("36764316")
    store = InMemoryStore()
    user_id = str(uuid4())
    recalled_template = ScreeningTemplate(
        target="KRAS G12C",
        thresholds=LipinskiThresholds(max_mw=610),
        search_terms=["CodeBreaK 200"],
    )
    await store.aput(
        (user_id, "templates"),
        recalled_template.target,
        recalled_template.model_dump(mode="json"),
    )

    model = task8_model(
        replies={
            "Planner": [
                plan_reply(
                    task("lit", "search_evidence", "get_trial_adverse_events"),
                    ae_query=SOTORASIB_QUERY,
                )
            ],
            "LitResearcher": [
                tool_request(
                    (
                        "search_evidence",
                        "paper-1",
                        {"request": {"query": "36764316"}},
                    )
                ),
                AIMessage(content="见 PMID:36764316。"),
            ],
            "AEExtractor": [extraction_reply(raw)],
            "Reporter": [AIMessage(content="sotorasib ≥3 级 TRAE 为 56/169。")],
        }
    )
    graph = build_graph(
        model,
        ae_tools,
        InMemorySaver(),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
        store=store,
    )
    app = build_workbench_app(graph)
    thread_id = uuid4()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        trace = sse_events(
            await client.post(
                f"/api/threads/{thread_id}/runs",
                json={
                    "user_id": user_id,
                    "message": "核查 KRAS G12C 药物 sotorasib 在三期试验中的 ≥3 级 TRAE。",
                },
            )
        )
        plan_events = [data for kind, data in trace if kind == "plan"]
        assert len(plan_events) == 1
        assert [item["id"] for item in plan_events[0]["tasks"]] == ["lit"]
        assert plan_events[0]["ae_query"]["drugs"] == ["sotorasib"]
        assert plan_events[0]["recalled_template"]["target"] == "KRAS G12C"

        critic_events = [data for kind, data in trace if kind == "critic"]
        assert len(critic_events) == 1
        assert critic_events[0]["node"] == "ReviewAEEvidence"
        assert critic_events[0]["passed"] is True
        assert critic_events[0]["will_retry"] is False
        assert critic_events[0]["ae_comparison"] is not None
        (ae_item,) = critic_events[0]["ae_comparison"]["records"]
        assert ae_item["source_id"] == "PMID:36764316"
        assert ae_item["quote"] == expected_record.quote
        assert ae_item["interval_95"] is not None
        assert (
            0.25
            < ae_item["interval_95"][0]
            < ae_item["rate"]
            < ae_item["interval_95"][1]
            < 0.45
        )

        state = (
            (await client.get(f"/api/threads/{thread_id}")).raise_for_status().json()
        )
        assert state["plan"]["recalled_template"]["thresholds"]["max_mw"] == 610.0
        assert len(state["ae_comparison"]["records"]) == 1
        assert state["ae_comparison"]["records"][0]["quote"] == expected_record.quote
        assert "issues" not in state


async def test_hitl_approval_updates_thread_status_and_exposes_analog_comparisons(
    task8_model, analog_replies, analog_tools
):
    tools, _ = analog_tools
    store = InMemoryStore()
    model = task8_model(replies=analog_replies())
    graph = build_graph(
        model,
        tools,
        InMemorySaver(),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
        store=store,
    )
    app = build_workbench_app(graph)
    user_id = str(uuid4())
    thread_id = uuid4()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        paused = sse_events(
            await client.post(
                f"/api/threads/{thread_id}/runs",
                json={
                    "user_id": user_id,
                    "message": "为母核降低 LogP 并审批。",
                    "max_steps": 2,
                },
            )
        )
        assert paused[-1][0] == "interrupt"
        listing_paused = (
            (await client.get("/api/threads", params={"user_id": user_id}))
            .raise_for_status()
            .json()["threads"]
        )
        assert len(listing_paused) == 1
        assert listing_paused[0]["status"] == "awaiting_approval"

        resumed = sse_events(
            await client.post(
                f"/api/threads/{thread_id}/resume",
                json={
                    "user_id": user_id,
                    "decision": {"approved_smiles": ["CCO"]},
                },
            )
        )
        assert resumed[-1][0] == "done"

        listing_done = (
            (await client.get("/api/threads", params={"user_id": user_id}))
            .raise_for_status()
            .json()["threads"]
        )
        assert listing_done[0]["status"] == "idle"

        state = (
            (await client.get(f"/api/threads/{thread_id}")).raise_for_status().json()
        )
        assert len(state["analog_comparisons"]) == 1
        assert state["analog_comparisons"][0]["parent"]["smiles"] == "Cc1ccccc1"
        assert state["analog_comparisons"][0]["approved"][0]["smiles"] == "CCO"
        assert state["analog_comparisons"][0]["approved"][0]["edited"] is True


async def test_multi_sse_emits_critic_retry_event_when_citation_is_unverified(
    task8_model, plan_reply, mcp_tool
):
    @mcp_tool("lit")
    def search_trials():
        """Return one trial ID."""
        return "见 NCT04303780。"

    model = task8_model(
        replies={
            "Planner": [plan_reply(task("lit", "search_trials"))],
            "LitResearcher": [
                tool_request(("search_trials", "c1", {})),
                AIMessage(content="编造引用 PMID:99999999。"),
                AIMessage(content="核实后引用 NCT04303780。"),
            ],
            "Reporter": [AIMessage(content="核实结果：NCT04303780。")],
        }
    )
    graph = build_graph(
        model,
        [search_trials],
        InMemorySaver(),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
        store=InMemoryStore(),
    )
    app = build_workbench_app(graph)
    thread_id = uuid4()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        trace = sse_events(
            await client.post(
                f"/api/threads/{thread_id}/runs",
                json={"message": "核对试验编号"},
            )
        )
        critic_events = [data for kind, data in trace if kind == "critic"]
        assert len(critic_events) == 2
        assert critic_events[0]["node"] == "Critic"
        assert critic_events[0]["passed"] is False
        assert critic_events[0]["will_retry"] is True
        assert critic_events[0]["issues"][0]["kind"] == "unverified_ids"
        assert critic_events[0]["issues"][0]["ids"] == ["PMID:99999999"]
        assert "PMID:99999999" in critic_events[0]["issues"][0]["detail"]
        assert critic_events[1]["passed"] is True
        assert critic_events[1]["will_retry"] is False
        assert critic_events[1]["issues"] == []
        assert trace[-1][0] == "done"


async def test_thread_preserves_previous_ae_comparison_after_followup_turn(
    task8_model, plan_reply, ae_tools, annotated_pubmed_record, extraction_reply
):
    expected_record, raw = annotated_pubmed_record("36764316")
    store = InMemoryStore()
    model = task8_model(
        replies={
            "Planner": [
                plan_reply(
                    task("lit", "search_evidence"),
                    ae_query=SOTORASIB_QUERY,
                ),
                plan_reply(),
            ],
            "LitResearcher": [
                tool_request(
                    (
                        "search_evidence",
                        "paper-1",
                        {"request": {"query": "36764316"}},
                    )
                ),
                AIMessage(content="见 PMID:36764316。"),
            ],
            "AEExtractor": [extraction_reply(raw)],
            "Reporter": [
                AIMessage(content="sotorasib ≥3 级 TRAE 为 56/169。"),
                AIMessage(content="上述差异主要来自归因与分级口径不同。"),
            ],
        }
    )
    graph = build_graph(
        model,
        ae_tools,
        InMemorySaver(),
        settings=GraphSettings(mode="multi"),
        extraction_model=model,
        store=store,
    )
    app = build_workbench_app(graph)
    thread_id = uuid4()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = sse_events(
            await client.post(
                f"/api/threads/{thread_id}/runs",
                json={"message": "核查 sotorasib 三期 ≥3 级 TRAE"},
            )
        )
        assert first[-1][0] == "done"
        followup = sse_events(
            await client.post(
                f"/api/threads/{thread_id}/runs",
                json={"message": "能再解释一下为什么口径不同吗？"},
            )
        )
        assert followup[-1][0] == "done"
        state = (
            (await client.get(f"/api/threads/{thread_id}")).raise_for_status().json()
        )
        assert state["ae_comparison"] is not None
        assert len(state["ae_comparison"]["records"]) == 1
        assert state["ae_comparison"]["records"][0]["quote"] == expected_record.quote
