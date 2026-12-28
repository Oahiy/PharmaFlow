"""Exercise the six-service Compose stack with its configured live model."""

import json
import subprocess
from pathlib import Path
from time import monotonic, sleep
from uuid import uuid4

import httpx
import pytest
from httpx_sse import connect_sse

pytestmark = pytest.mark.e2e

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def api():
    with httpx.Client(base_url="http://127.0.0.1:8000", timeout=5) as client:
        assert client.get("/health").raise_for_status().json() == {"status": "ok"}
        yield client


def _create_thread(api):
    thread = api.post("/api/threads").raise_for_status().json()["thread_id"]
    return f"/api/threads/{thread}"


def _run(api, thread, action, body):
    with connect_sse(
        api,
        "POST",
        f"{thread}/{action}",
        json=body,
        timeout=httpx.Timeout(180, connect=5),
    ) as stream:
        if not stream.response.is_success:
            stream.response.read()
            stream.response.raise_for_status()
        events = [(event.event, event.json()) for event in stream.iter_sse()]
    assert events, "API returned an empty SSE stream"
    assert not [event for name, event in events if name == "error"]
    return events


def _successful_tools(events):
    return {
        data["tool_name"]: data
        for name, data in events
        if name == "tool_result" and data["status"] == "success"
    }


def _wait_for_api(api):
    deadline = monotonic() + 90
    while True:
        try:
            response = api.get("/health")
        except httpx.TransportError as exc:
            last_status = str(exc)
        else:
            if response.status_code == 200:
                assert response.json() == {"status": "ok"}
                return
            last_status = f"{response.status_code} {response.text}"
        if monotonic() >= deadline:
            pytest.fail(f"API did not become healthy after restart: {last_status}")
        sleep(1)


def test_clinical_safety_cross_source_report(api):
    thread = _create_thread(api)
    events = _run(
        api,
        thread,
        "runs",
        {
            "user_id": str(uuid4()),
            "message": (
                "核查 sotorasib 和 adagrasib 在 NSCLC 三期试验中 ≥3 级治疗相关不良事件的汇总。"
                "用 search_evidence 查 CodeBreaK 200（英文题名 Sotorasib versus docetaxel "
                "for previously treated non-small-cell lung cancer）和 adagrasib 的 KRYSTAL-12 三期论文。"
                "用 get_trial_adverse_events 查 KRYSTAL-12 登记表 NCT04685135 的严重事件汇总"
                "（category serious，term 留空），区分登记表口径与论文口径。"
                "按试验列出两药的分子、分母、比例和出处，并说明跨试验比较的局限。"
            ),
        },
    )
    terminal, done = events[-1]
    assert terminal == "done", events[-1]
    assert {"search_evidence", "get_trial_adverse_events"} <= _successful_tools(
        events
    ).keys()
    reply = done["final_response"]
    assert "不良事件对比表" in reply
    assert "跨试验比较只作参考" in reply
    rows = [line for line in reply.splitlines() if line.startswith("|")]
    assert any(
        all(value in row for value in ("sotorasib", "36764316", "56/169"))
        for row in rows
    )
    assert any(
        all(value in row for value in ("adagrasib", "40783289", "140/298"))
        for row in rows
    )


def test_uploaded_candidates_screen_export_and_plot(api):
    thread = _create_thread(api)
    candidates = PROJECT_ROOT / "data/candidates.csv"
    uploaded = (
        api.post(
            "/api/datasets/upload",
            files={"file": (candidates.name, candidates.read_bytes(), "text/csv")},
        )
        .raise_for_status()
        .json()
    )
    events = _run(
        api,
        thread,
        "runs",
        {
            "user_id": str(uuid4()),
            "dataset_id": uploaded["dataset_id"],
            "message": (
                "用 filter_druglike 按默认 Lipinski 和 PAINS 规则筛选本轮上传的数据集并报告通过数。"
                "然后用 export_properties 将同一上传数据集的 RDKit 性质导出。"
                "用 run_python 在一个脚本中把派生 CSV 按 qed 降序取前 10，画 mw 对 logp 的散点图。"
                "将派生 ID 传给 dataset_ids，从 /work/input/<派生ID>.csv 读数据，"
                "把图保存为 /work/output/mw-logp.png。"
            ),
        },
    )
    assert events[-1][0] == "done", events[-1]
    succeeded = _successful_tools(events)
    assert {"filter_druglike", "export_properties", "run_python"} <= succeeded.keys()
    (block,) = json.loads(succeeded["export_properties"]["output"])
    exported = json.loads(block["text"])
    assert exported["dataset_id"].startswith("upload_derived_")
    assert {"qed", "mw", "logp"} <= set(exported["columns"])
    plot = succeeded["run_python"]
    call = next(
        data
        for name, data in events
        if name == "tool_call" and data["tool_call_id"] == plot["tool_call_id"]
    )
    assert exported["dataset_id"] in call["args"]["request"]["dataset_ids"]
    artifact = next(file for file in plot["files"] if file["filename"] == "mw-logp.png")
    image = api.get(f"{thread}/artifacts/{artifact['artifact_id']}").raise_for_status()
    assert image.headers["content-type"] == "image/png"
    assert image.content.startswith(PNG_SIGNATURE)


def test_approval_resumes_with_an_edited_molecule_after_api_restart(api):
    thread = _create_thread(api)
    user_id = str(uuid4())
    events = _run(
        api,
        thread,
        "runs",
        {
            "user_id": user_id,
            "message": (
                "为 KRAS G12C 的示例高 LogP 母核 CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1 "
                "用 enumerate_analogs 枚举最多 5 个 LogP 更低的类似物并排序。"
                "请等待人工审批。我会编辑最终 SMILES，审批后请按提交的结构重算性质和类药性，"
                "给出前后对比。"
            ),
        },
    )
    terminal, pending = events[-1]
    assert terminal == "interrupt", events[-1]
    assert pending["proposal"]["parent"]["logp"] > 5

    subprocess.run(
        ["docker", "compose", "restart", "api"],
        cwd=PROJECT_ROOT,
        check=True,
        timeout=60,
    )
    _wait_for_api(api)
    restored = api.get(thread).raise_for_status().json()["pending_approval"]
    assert restored["interrupt_id"] == pending["interrupt_id"]
    assert restored["proposal"] == pending["proposal"]

    edited = "COc1ccc(-c2ccc(O)cc2)cc1"
    assert edited not in {row["smiles"] for row in restored["proposal"]["analogs"]}
    events = _run(
        api,
        thread,
        "resume",
        {
            "user_id": user_id,
            "decision": {
                "approved_smiles": [edited],
                "save_template": True,
                "template": {
                    "target": "KRAS G12C",
                    "thresholds": {"max_mw": 620},
                    "search_terms": ["KRAS G12C inhibitor"],
                },
            },
        },
    )
    terminal, done = events[-1]
    assert terminal == "done", events[-1]
    reply = done["final_response"]
    assert "人工审批后的性质对比" in reply
    assert "MW ≤ 620 Da" in reply
    assert f"| 母核 | `{restored['proposal']['parent']['smiles']}` |" in reply
    assert f"| 人工编辑后批准 | `{edited}` |" in reply


def test_web_workbench_serves_spa_and_proxies_api():
    with httpx.Client(base_url="http://127.0.0.1:8080", timeout=10) as web:
        assert web.get("/_web/health").raise_for_status().text.strip() == "ok"
        index = web.get("/").raise_for_status()
        assert "text/html" in index.headers["content-type"]
        assert "PharmaFlow Workbench" in index.text
        assert web.get("/health").raise_for_status().json() == {"status": "ok"}
        preview = (
            web.post(
                "/api/molecules/preview",
                json={"smiles": "Cc1ccccn1", "reference_smiles": "Cc1ccccc1"},
            )
            .raise_for_status()
            .json()
        )
        assert preview["valid"] is True
        assert "<svg" in preview["svg"]
        assert len(preview["highlighted_atoms"]) == 1
