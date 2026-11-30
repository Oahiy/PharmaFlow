from uuid import uuid4

import pytest
import yaml
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError
from test_multi_graph import request, task, turn

from agent.config import GraphSettings
from agent.graph import build_graph
from eval.human_review import load_reviews, sample_reviews


@pytest.mark.parametrize("mode", ["single", "multi"])
async def test_blind_export_samples_six_checkpoint_answers_without_scores(
    fake_chat_model, task8_model, plan_reply, mcp_tool, mode
):
    @mcp_tool("lit", response_format="content_and_artifact")
    def search_pubmed():
        """Return a fixed local result for the review."""
        result = {"total_count": 1, "results": [{"pmid": "123"}]}
        return "找到一条记录。", {"structured_content": result}

    run_id = uuid4()
    checkpointer = InMemorySaver()
    scored = []
    for index in range(7):
        thread_id = uuid4()
        final = AIMessage(content=f"答复 {index}")
        if mode == "multi":
            model = task8_model(
                replies={
                    "Planner": [plan_reply(task("lit", "search_pubmed"))],
                    "LitResearcher": [
                        request(("search_pubmed", "paper", {})),
                        AIMessage(content="PMID:123"),
                    ],
                    "Reporter": [final],
                }
            )
        else:
            model = fake_chat_model(responses=[final])
        graph = build_graph(
            model,
            [search_pubmed],
            checkpointer,
            settings=GraphSettings(mode=mode),
            extraction_model=model,
        )
        await graph.ainvoke(
            turn(f"问题 {index}"), {"configurable": {"thread_id": str(thread_id)}}
        )
        scored.append(
            {
                "case_id": f"S{index:02}",
                "thread_id": thread_id,
                "judge_score": 2,
                "threshold": 3,
                "rubric": None,
            }
        )

    sheet = await sample_reviews(scored, checkpointer, run_id)
    assert sheet.run_id == run_id
    assert sheet == await sample_reviews(scored, checkpointer, run_id)
    assert len(sheet.samples) == 6
    assert len({sample.case_id for sample in sheet.samples}) == 6
    assert "judge_score" not in sheet.model_dump_json()
    assert all(sample.human_passed is None for sample in sheet.samples)
    for sample in sheet.samples:
        index = int(sample.case_id[1:])
        assert sample.question == f"问题 {index}"
        assert sample.answer == f"答复 {index}"
        if mode == "multi":
            (call,) = sample.tool_evidence["calls"]
            assert call["result"]["results"] == [{"pmid": "123"}]
    scored.pop()
    scored.pop()
    with pytest.raises(ValueError, match="只有 5 条已评分用例"):
        await sample_reviews(scored, checkpointer, run_id)


def test_review_import_checks_completion_types_and_unique_samples(tmp_path):
    path = tmp_path / "reviews.yaml"
    data = {
        "run_id": str(uuid4()),
        "samples": [
            {
                "case_id": f"S{index:02}",
                "question": "问题",
                "answer": "回答",
                "rubric": None,
                "threshold": 3,
                "tool_evidence": {"calls": []},
                "human_coverage": True,
                "human_grounded": True,
                "human_correct_scope": False,
                "human_passed": False,
                "notes": "发现口径差异。",
            }
            for index in range(6)
        ],
    }

    def load():
        path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
        return load_reviews(path)

    assert load().samples[0].human_passed is False
    first = data["samples"][0]
    first.pop("human_coverage")
    with pytest.raises(ValidationError, match="human_coverage"):
        load()
    first["human_coverage"] = "true"
    with pytest.raises(ValidationError, match="human_coverage"):
        load()
    first["human_coverage"] = True
    first["judge_score"] = 3
    with pytest.raises(ValidationError, match="judge_score"):
        load()
    first.pop("judge_score")
    first["case_id"] = data["samples"][1]["case_id"]
    with pytest.raises(ValidationError, match="重复用例"):
        load()
