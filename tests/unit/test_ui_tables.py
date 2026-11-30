import json
from functools import partial
from pathlib import Path
from uuid import uuid4

import httpx
import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from agent.approvals import ApprovalInterrupt, ProposedAnalog
from agent.templates import ScreeningTemplate
from api.schemas import Done, Token, ToolResult
from mcp_servers.chem.models import (
    DruglikeInput,
    EnumerateAnalogsInput,
    LipinskiThresholds,
    MoleculeInput,
)
from mcp_servers.chem.tools import (
    compute_properties,
    enumerate_analogs,
    filter_druglike,
)
from ui.tables import chemistry_table, markdown_parts

APP = Path(__file__).resolve().parents[2] / "ui/app.py"
REPORT = (
    "### 不良事件对比表\n\n"
    "| 药物 | 出处 | 发生率 |\n"
    "| --- | --- | ---: |\n"
    "| sotorasib | PMID:36764316 | 56/169 |\n\n"
    "### 人工审批后的性质对比\n\n"
    "| 分子 | SMILES | LogP |\n"
    "| --- | --- | ---: |\n"
    "| 已批准 | `CCO` | -0.001 |\n\n"
    "跨试验比较只作参考。"
)


def test_markdown_parts_follow_gfm_table_rules_and_preserve_fenced_code():
    code = (
        "```python\n| Fake | Table |\n| --- | --- |\n```\n\n"
        "~~~~markdown\n| Also | Ignored |\n| --- | --- |\n~~~~\n\n"
    )
    prose, frame, end = markdown_parts(
        code
        + "来源 | 来源 | 来源 (2)\n"
        + ":--- | :---: | ---:\n"
        + r"`A\|B` | **核查** | [PMID](https://example.org/123)"
        + "\n下一行\n\n正文"
    )
    assert prose == code
    assert list(frame.columns) == ["来源", "来源 (3)", "来源 (2)"]
    assert frame.values.tolist() == [
        ["A|B", "核查", "PMID (https://example.org/123)"],
        ["下一行", "", ""],
    ]
    assert end == "\n正文"


@pytest.mark.parametrize(
    "text", ["普通正文\n\n含 A | B 的段落", "````\n| A | B |\n| - | - |\n```\n````", ""]
)
def test_markdown_parts_keep_the_whole_text_if_there_is_no_table(text):
    assert list(markdown_parts(text)) == [text]


def _app(monkeypatch, thread_id, api):
    monkeypatch.setattr(
        httpx, "Client", partial(httpx.Client, transport=httpx.MockTransport(api))
    )
    page = AppTest.from_file(str(APP))
    page.query_params["thread_id"] = str(thread_id)
    return page.run()


def _sse(*events):
    return httpx.Response(
        200,
        text="".join(event.encode() for event in events),
        headers={"content-type": "text/event-stream"},
    )


@pytest.mark.parametrize("reply", [REPORT, "普通回复\n\n第二段没有表格。"])
def test_app_renders_streamed_and_restored_assistant_replies(monkeypatch, reply):
    thread_id = uuid4()
    url = f"/api/threads/{thread_id}"
    history = []

    def api(request):
        if request.url.path == url:
            return httpx.Response(200, json={"messages": history, "next_nodes": []})
        assert request.url.path == f"{url}/runs"
        history.extend(
            (
                {"role": "human", "content": "运行分析"},
                {
                    "role": "ai",
                    "content": [{"type": "text", "text": reply}],
                    "tool_calls": [],
                    "invalid_tool_calls": [],
                },
            )
        )
        return _sse(
            Token(content="逐字回复"), Done(thread_id=thread_id, final_response=reply)
        )

    page = _app(monkeypatch, thread_id, api)
    page.chat_input[0].set_value("运行分析").run()
    for refresh in (False, True):
        if refresh:
            page.run()
        assert not page.exception
        assistant = page.chat_message[1]
        shown = [item.value for item in assistant.markdown]
        if reply == REPORT:
            assert shown == [
                "### 不良事件对比表",
                "### 人工审批后的性质对比",
                "跨试验比较只作参考。",
            ]
            evidence, analogs = assistant.dataframe
            assert evidence.value.values.tolist() == [
                ["sotorasib", "PMID:36764316", "56/169"]
            ]
            assert analogs.value.values.tolist() == [["已批准", "CCO", "-0.001"]]
        else:
            assert shown == [reply]
            assert not assistant.dataframe


def test_app_displays_approval_table_before_the_edit_form(monkeypatch):
    thread_id = uuid4()
    variants = enumerate_analogs(
        EnumerateAnalogsInput(smiles="Cc1ccccc1", max_analogs=2)
    )
    proposal = ApprovalInterrupt(
        parent=variants.parent,
        analogs=[
            ProposedAnalog(**row.model_dump(), recommended=index == 0)
            for index, row in enumerate(variants.analogs)
        ],
        rationale="按 ΔLogP 排序。",
        suggested_template=ScreeningTemplate(
            target="KRAS G12C", thresholds=LipinskiThresholds()
        ),
    )

    def api(request):
        assert request.url.path == f"/api/threads/{thread_id}"
        return httpx.Response(
            200,
            json={
                "messages": [],
                "next_nodes": ["MolAnalyst"],
                "pending_approval": {
                    "interrupt_id": "approval",
                    "proposal": proposal.model_dump(mode="json"),
                },
            },
        )

    page = _app(monkeypatch, thread_id, api)
    assert not page.exception
    (table,) = page.dataframe
    assert list(table.value.columns) == [
        "改造规则",
        "SMILES",
        "MW (Da)",
        "LogP",
        "ΔLogP",
        "TPSA (Å²)",
        "HBD",
        "HBA",
        "QED",
        "PAINS",
        "推荐",
    ]
    assert table.value["SMILES"].tolist() == [
        variants.parent.smiles,
        *(row.smiles for row in variants.analogs),
    ]
    assert table.value.iloc[0]["改造规则"] == "母核"
    assert pd.isna(table.value.iloc[0]["PAINS"])
    assert table.value["推荐"].iloc[1:].tolist() == [True, False]
    assert [widget.label for widget in page.checkbox] == [
        "推荐 1",
        "候选 2",
        "保存为筛选模板",
    ]
    assert [widget.label for widget in page.text_input] == [
        "SMILES 1",
        "SMILES 2",
        "靶点",
    ]


def test_app_displays_chemistry_tools_in_stream_and_history(monkeypatch):
    thread_id = uuid4()
    url = f"/api/threads/{thread_id}"
    history = []
    events = []
    batch = ["not-a-smiles", "CCO"]
    outputs = {
        "compute_properties": compute_properties(MoleculeInput(smiles=batch)),
        "filter_druglike": filter_druglike(DruglikeInput(smiles=batch)),
        "enumerate_analogs": enumerate_analogs(
            EnumerateAnalogsInput(smiles="Cc1ccccc1", max_analogs=1)
        ),
    }
    messages = []
    for name, result in outputs.items():
        blocks = [{"type": "text", "text": result.model_dump_json()}]
        events.append(
            ToolResult(
                tool_name=name,
                status="success",
                tool_call_id=name,
                output=json.dumps(blocks),
            )
        )
        messages.append(
            {
                "role": "tool",
                "name": name,
                "status": "success",
                "tool_call_id": name,
                "content": blocks,
            }
        )
    answer = "已完成计算。"

    def api(request):
        if request.url.path == url:
            return httpx.Response(200, json={"messages": history, "next_nodes": []})
        assert request.url.path == f"{url}/runs"
        history.extend(messages)
        history.append(
            {
                "role": "ai",
                "content": answer,
                "tool_calls": [],
                "invalid_tool_calls": [],
            }
        )
        return _sse(*events, Done(thread_id=thread_id, final_response=answer))

    page = _app(monkeypatch, thread_id, api)
    page.chat_input[0].set_value("计算分子性质").run()
    for refresh in (False, True):
        if refresh:
            page.run()
            assert [item.label for item in page.expander] == [
                f"{name} · 工具结果" for name in outputs
            ]
        assert not page.exception
        descriptors, screening, analogs = (element.value for element in page.dataframe)
        assert descriptors["SMILES"].tolist() == ["CCO"]
        assert descriptors["MW (Da)"].tolist() == pytest.approx([46.069])
        assert screening["SMILES"].tolist() == ["CCO"]
        assert screening["通过筛选"].tolist() == [True]
        assert analogs["SMILES"].tolist() == [
            "Cc1ccccc1",
            outputs["enumerate_analogs"].analogs[0].smiles,
        ]


def test_chemistry_table_accepts_plain_json_tool_output():
    result = compute_properties(MoleculeInput(smiles=["CCO"]))
    table = chemistry_table("compute_properties", result.model_dump_json())
    assert table is not None
    assert table["SMILES"].tolist() == ["CCO"]
