from contextlib import AsyncExitStack
from uuid import uuid4

import httpx
from fastapi import FastAPI
from httpx_sse import EventSource
from langchain_core.messages import AIMessage
from pydantic import SecretStr

from agent.graph import build_graph
from agent.persistence import open_connection_pool, setup_checkpointer, setup_store
from api.main import router


async def test_workbench_threads_and_templates_persist_across_independent_postgres_pools(
    database_url, fake_chat_model
):
    user_id = str(uuid4())
    other_user_id = str(uuid4())

    async with AsyncExitStack() as stack:
        clients = []
        for responses in ([AIMessage(content="Postgres 持久化回复")], []):
            pool = await stack.enter_async_context(open_connection_pool(database_url))
            checkpointer = await setup_checkpointer(pool)
            store = await setup_store(pool)
            worker = FastAPI()
            worker.include_router(router)
            worker.state.database_url = SecretStr(database_url)
            worker.state.trace_for_thread = None
            worker.state.graph = build_graph(
                fake_chat_model(responses=responses),
                [],
                checkpointer,
                store=store,
            )
            clients.append(
                await stack.enter_async_context(
                    httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=worker),
                        base_url="http://test",
                    )
                )
            )

        instance_a, instance_b = clients

        created = (
            await instance_a.post("/api/threads", json={"user_id": user_id})
        ).raise_for_status()
        thread_id = created.json()["thread_id"]

        put_template = (
            await instance_a.put(
                f"/api/users/{user_id}/templates/kras-g12c",
                json={
                    "thresholds": {
                        "max_mw": 630,
                        "max_logp": 5.5,
                        "max_hbd": 5,
                        "max_hba": 10,
                        "max_violations": 1,
                    },
                    "search_terms": ["KRAS G12C", "CodeBreaK 200"],
                },
            )
        ).raise_for_status()
        assert put_template.json()["target"] == "KRAS G12C"

        run_response = (
            await instance_a.post(
                f"/api/threads/{thread_id}/runs",
                json={"user_id": user_id, "message": "跨实例持久化验证问题"},
            )
        ).raise_for_status()
        events = [
            (event.event, event.json())
            for event in EventSource(run_response).iter_sse()
        ]
        assert events[-1][0] == "done"

        (
            await instance_a.patch(
                f"/api/threads/{thread_id}",
                json={"user_id": user_id, "title": "跨实例会话"},
            )
        ).raise_for_status()

        # Verify another API instance with an independent pool sees identical state.
        threads_b = (
            (await instance_b.get("/api/threads", params={"user_id": user_id}))
            .raise_for_status()
            .json()["threads"]
        )
        assert len(threads_b) == 1
        assert threads_b[0]["thread_id"] == thread_id
        assert threads_b[0]["title"] == "跨实例会话"
        assert threads_b[0]["status"] == "idle"

        templates_b = (
            (await instance_b.get(f"/api/users/{user_id}/templates"))
            .raise_for_status()
            .json()["templates"]
        )
        assert [item["target"] for item in templates_b] == ["KRAS G12C"]
        assert templates_b[0]["thresholds"]["max_mw"] == 630.0
        assert (
            await instance_b.get(f"/api/users/{other_user_id}/templates")
        ).raise_for_status().json()["templates"] == []

        # Delete from instance B and confirm both checkpoint and template cleanup.
        assert (
            await instance_b.delete(
                f"/api/threads/{thread_id}", params={"user_id": user_id}
            )
        ).status_code == 204
        assert (
            await instance_a.get(f"/api/threads/{thread_id}")
        ).raise_for_status().json()["exists"] is False
        assert (
            await instance_a.get("/api/threads", params={"user_id": user_id})
        ).raise_for_status().json()["threads"] == []
        assert (
            await instance_b.delete(f"/api/users/{user_id}/templates/KRAS%20G12C")
        ).status_code == 204
        assert (
            await instance_a.get(f"/api/users/{user_id}/templates")
        ).raise_for_status().json()["templates"] == []
