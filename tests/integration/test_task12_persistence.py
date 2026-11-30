import asyncio
from shutil import copyfile
from uuid import uuid4, uuid5

import yaml
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph import END, START, StateGraph

from agent.config import AgentSettings, LLMSettings
from agent.persistence import open_connection_pool, setup_checkpointer, setup_store
from agent.state import TurnInput
from agent.templates import DEFAULT_TARGET
from eval.cases import CASE_DIRECTORY, load_cases
from eval.human_review import export_reviews
from eval.judge import JudgeVerdict
from eval.presets import PRESETS
from eval.results import CaseResult
from eval.runner import run_suite
from eval.storage import finish_run, save_result, setup_schema, start_run
from mcp_servers.chem.models import EnumerateAnalogsInput, LipinskiThresholds
from mcp_servers.chem.tools import enumerate_analogs


async def test_suite_isolates_seeded_templates_and_saves_approved_template_in_postgres(
    database_url, tmp_path, task8_model, plan_reply, analog_replies
):
    for case_id in ("A03", "S08"):
        copyfile(CASE_DIRECTORY / f"{case_id}.yaml", tmp_path / f"{case_id}.yaml")
    approval, screening = load_cases(tmp_path).cases
    analogs = approval.accepted_paths[0][0]
    step = screening.accepted_paths[0][0]
    proposal = enumerate_analogs(EnumerateAnalogsInput.model_validate(analogs.request))
    replies = analog_replies(
        parent=proposal.parent.smiles,
        rationale=f"首选 `{proposal.analogs[0].smiles}`。",
    )
    replies["MolAnalyst"][0].tool_calls[0]["args"]["request"] = analogs.request
    replies["Planner"].append(
        plan_reply(
            {
                "id": "screen",
                "kind": "mol",
                "goal": "使用模板筛选",
                "tools": [step.tool],
            }
        )
    )
    replies["MolAnalyst"].extend(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": step.tool,
                        "id": "screen",
                        "args": {"request": step.request},
                    }
                ],
            ),
            AIMessage(content="模板 MW 620 Da、LogP 4.5，50 个中 35 个通过。"),
        ]
    )
    replies["Reporter"].append(
        AIMessage(content="MW 620 Da、LogP 4.5，50 个中 35 个通过。")
    )
    model = task8_model(replies=replies)

    async def judge(case, answer, evidence):
        if case.id == "A03":
            assert (
                evidence["analog_comparison"]["approved"][0]["smiles"]
                == proposal.analogs[0].smiles
            )
        return JudgeVerdict(
            coverage=True, grounded=True, correct_scope=True, reason="通过"
        )

    settings = AgentSettings(
        database_url=database_url,
        llm=LLMSettings(
            base_url="https://example.invalid", api_key="unused", model="fake"
        ),
        cheap_model="fake-cheap",
        graph=PRESETS["multi-no-compression"],
    )
    run_id, summary = await run_suite(
        settings,
        tag="task12-test",
        model=model,
        extraction_model=model,
        judge=judge,
        callback_factory=lambda _: BaseCallbackHandler(),
        case_directory=tmp_path,
    )
    assert summary[0]["success_rate"] == 1
    s08_planner, _ = model.received["Planner"][1]
    assert '"max_mw":620.0' in s08_planner[0].text
    async with open_connection_pool(database_url) as pool:
        store = await setup_store(pool)
        async with pool.connection() as conn:
            cursor = await conn.execute(
                "SELECT user_id, config->>'config_name' AS name FROM eval.runs WHERE run_id = %s",
                (run_id,),
            )
            run = await cursor.fetchone()
        assert run is not None and run["name"] == "multi-no-compression"
        run_user_id = run["user_id"]
        approved_id, seeded_id = (
            str(uuid5(run_user_id, case.id)) for case in (approval, screening)
        )
        approved_template = await store.aget((approved_id, "templates"), DEFAULT_TARGET)
        seeded_template = await store.aget((seeded_id, "templates"), DEFAULT_TARGET)
        assert approved_template is not None and seeded_template is not None
        assert approved_template.value["thresholds"] == LipinskiThresholds().model_dump(
            mode="json"
        )
        assert seeded_template.value == screening.seed_templates[0].model_dump(
            mode="json"
        )
        assert await store.aget((str(run_user_id), "templates"), DEFAULT_TARGET) is None


async def test_blind_export_reads_results_and_checkpoints_through_one_connection_pool(
    database_url, monkeypatch, tmp_path
):
    monkeypatch.setenv("DATABASE_URL", database_url)
    run_id, user_id = uuid4(), uuid4()
    cases = [
        {"case_id": f"review-{run_id.hex}-{index}", "category": "single_tool"}
        for index in range(6)
    ]
    async with open_connection_pool(database_url) as pool:
        checkpointer = await setup_checkpointer(pool)
        graph = (
            StateGraph(TurnInput)
            .add_edge(START, END)
            .compile(checkpointer=checkpointer)
        )
        async with pool.connection() as conn:
            await setup_schema(conn)
            await start_run(
                conn,
                run_id=run_id,
                user_id=user_id,
                tag="review-test",
                git_commit="test",
                config={},
                cases=cases,
            )
        for index, case in enumerate(cases):
            thread_id = uuid4()
            await graph.ainvoke(
                {
                    "messages": [
                        HumanMessage(f"问题 {index}"),
                        AIMessage(f"答复 {index}"),
                    ],
                    "step_count": 0,
                    "max_steps": 1,
                },
                {
                    "configurable": {
                        "thread_id": str(thread_id),
                        "user_id": str(user_id),
                    }
                },
            )
            async with pool.connection() as conn:
                await save_result(
                    conn,
                    run_id,
                    CaseResult(
                        case_id=case["case_id"],
                        thread_id=thread_id,
                        trace_id=uuid4().hex,
                        tools_correct=True,
                        params_valid=True,
                        input_tokens=10,
                        elapsed_ms=1,
                        judge_score=3,
                    ),
                )
        async with pool.connection() as conn:
            await finish_run(conn, run_id)

    output = tmp_path / "blind.yaml"
    async with asyncio.timeout(10):
        await export_reviews(run_id, output)
    sheet = yaml.safe_load(output.read_text(encoding="utf-8"))
    assert sheet["run_id"] == str(run_id)
    assert {sample["answer"] for sample in sheet["samples"]} == {
        f"答复 {index}" for index in range(6)
    }
    assert all("judge_score" not in sample for sample in sheet["samples"])
