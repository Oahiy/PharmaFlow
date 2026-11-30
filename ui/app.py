"""Streamlit client for the PharmaFlow HTTP API."""

import json
import os
import sys
from pathlib import Path
from typing import Literal
from uuid import UUID

import httpx
import streamlit as st
from httpx_sse import SSEError, connect_sse
from langchain_core.messages import AIMessage
from streamlit.delta_generator import DeltaGenerator

# The Streamlit console script adds ui/ to sys.path. The app also shares models
# from the project root when launched directly through that entry point.
project_root = str(Path(__file__).resolve().parents[1])
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from ui.tables import approval_table, chemistry_table, markdown_parts

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000")
RUN_PYTHON = "run_python"


def error_detail(exc: httpx.HTTPError) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        if exc.response.status_code == 409:
            return exc.response.json()["detail"]
        return f"{exc.response.status_code} · {exc.response.text}"
    return str(exc)


def upload_changed() -> None:
    st.session_state.dataset = None
    st.session_state.upload_error = None
    st.session_state.upload_pending = True


def sidebar(client: httpx.Client) -> None:
    with st.sidebar:
        if "user_id" not in st.query_params:
            st.query_params["user_id"] = "default"
        st.session_state.user_id = st.query_params["user_id"]
        thread = st.query_params.get("thread_id")
        if st.button("新建会话") or thread is None:
            response = client.post("/api/threads")
            response.raise_for_status()
            thread = response.json()["thread_id"]
            st.query_params["thread_id"] = thread
        try:
            thread = str(UUID(thread))
        except ValueError as exc:
            st.error(f"会话 ID 无效：{exc}")
            st.stop()
        if thread != st.session_state.get("thread_id"):
            st.session_state.thread_id = thread
            st.session_state.dataset = None
            st.session_state.upload_error = None
            st.session_state.upload_pending = False
        st.caption("当前会话")
        st.code(st.session_state.thread_id, language=None)
        st.caption("用户 ID")
        st.code(st.session_state.user_id, language=None)
        file = st.file_uploader(
            "上传候选分子 CSV",
            type="csv",
            help="表头须包含小写 smiles 列。",
            key=f"csv_{st.session_state.thread_id}",
            on_change=upload_changed,
        )
        if st.session_state.upload_pending:
            st.session_state.upload_pending = False
            if file is not None:
                try:
                    response = client.post(
                        "/api/datasets/upload",
                        files={"file": (file.name, file.getvalue(), "text/csv")},
                    )
                    response.raise_for_status()
                    st.session_state.dataset = response.json()
                except httpx.HTTPError as exc:
                    st.session_state.upload_error = error_detail(exc)
        if st.session_state.upload_error is not None:
            st.error(st.session_state.upload_error)
        dataset = st.session_state.dataset
        if dataset is not None:
            st.success(f"已上传 {dataset['row_count']} 行")
            st.code(dataset["dataset_id"], language=None)
            st.caption("列名：" + "、".join(dataset["columns"]))


def show_python_code(panel, args: dict) -> None:
    match args:
        case {"request": {"code": str(code), **inputs}}:
            if inputs:
                panel.json(inputs)
            panel.code(code, language="python")
        case _:
            panel.json(args)


def show_python_result(
    client: httpx.Client, details, charts, output: str, files: list[dict] | None
) -> None:
    if files is None:
        details.error(output)
        return
    result = json.loads(output)
    if result["error"] is not None:
        details.error(result["error"]["message"])
    for stream in ("stdout", "stderr"):
        if result[stream]:
            details.caption(stream)
            details.code(result[stream], language=None)
    with charts:
        for file in files:
            try:
                response = client.get(
                    f"/api/threads/{st.session_state.thread_id}/artifacts/{file['artifact_id']}"
                )
                response.raise_for_status()
            except httpx.HTTPError as exc:
                st.error(error_detail(exc))
                continue
            st.image(response.content, caption=file["filename"])


def show_reply(content: str | list[str | dict]) -> None:
    text = content if isinstance(content, str) else AIMessage(content=content).text
    for part in markdown_parts(text):
        if isinstance(part, str):
            st.markdown(part)
        else:
            st.dataframe(part, width="stretch", hide_index=True)


def show_run(
    client: httpx.Client,
    action: Literal["runs", "resume"],
    payload: dict,
    *,
    validation: DeltaGenerator | None = None,
) -> Literal["done", "interrupt"] | None:
    activity = st.container()
    answer = st.empty()
    charts = st.container()
    text = ""
    payload = {**payload, "user_id": st.session_state.user_id}
    with activity.status("正在执行...", expanded=True) as status:
        try:
            with connect_sse(
                client,
                "POST",
                f"/api/threads/{st.session_state.thread_id}/{action}",
                json=payload,
                timeout=httpx.Timeout(10, read=None),
            ) as source:
                if not source.response.is_success:
                    source.response.read()
                    source.response.raise_for_status()
                for event in source.iter_sse():
                    data = event.json()
                    subtask = f" · {data['subtask_id']}" if "subtask_id" in data else ""
                    match event.event:
                        case "node":
                            phase = (
                                "恢复上一轮" if data.get("recovering") else "正在执行"
                            )
                            status.update(label=f"{phase} · {data['node']}{subtask}")
                            status.write(f"{phase} · {data['node']}{subtask}")
                        case "tool_call":
                            status.write(f"调用工具 · {data['tool_name']}{subtask}")
                            if "raw_args" in data:
                                status.text(f"无法解析的原始参数：{data['raw_args']!r}")
                            elif data["tool_name"] == RUN_PYTHON:
                                show_python_code(status, data["args"])
                            else:
                                status.json(data["args"])
                        case "tool_result":
                            name = data["tool_name"]
                            output = data["output"]
                            status.write(f"{name} · {data['status']}{subtask}")
                            if name == RUN_PYTHON:
                                show_python_result(
                                    client, status, charts, output, data.get("files")
                                )
                            elif (
                                data["status"] == "success"
                                and (table := chemistry_table(name, output)) is not None
                            ):
                                status.dataframe(
                                    table, width="stretch", hide_index=True
                                )
                            else:
                                summary = (
                                    output[:300] + "…" if len(output) > 300 else output
                                )
                                status.code(summary, language=None)
                        case "token":
                            text += data["content"]
                            answer.markdown(text)
                        case "done":
                            with answer.container():
                                show_reply(data["final_response"])
                            status.update(
                                label="执行完成", state="complete", expanded=False
                            )
                            return "done"
                        case "interrupt":
                            status.update(label="等待分子改造审批", state="complete")
                            return "interrupt"
                        case "error":
                            status.error(data["detail"])
                            status.update(
                                label="执行失败", state="error", expanded=True
                            )
                            return None
                raise SSEError("连接在收到结束事件前已关闭")
        except httpx.HTTPError as exc:
            if (
                validation is not None
                and isinstance(exc, httpx.HTTPStatusError)
                and exc.response.status_code == 422
            ):
                for issue in exc.response.json()["detail"]:
                    field = ".".join(map(str, issue["loc"][1:]))
                    validation.error(f"{field} · {issue['msg']}")
                status.update(label="请修正审批表单", state="error", expanded=False)
            else:
                status.error(error_detail(exc))
                status.update(label="请求失败", state="error", expanded=True)
            return None


def show_approval(client: httpx.Client, pending: dict) -> None:
    proposal = pending["proposal"]
    key = f"approval_{st.session_state.thread_id}_{pending['interrupt_id']}"
    st.subheader("分子改造审批")
    st.dataframe(approval_table(proposal), width="stretch", hide_index=True)
    if proposal["rationale"] is not None:
        st.caption("模型排序说明")
        st.markdown(proposal["rationale"])

    suggested = proposal["suggested_template"]
    thresholds = suggested["thresholds"]
    approved_smiles = []
    with st.form(key):
        for index, row in enumerate(proposal["analogs"], 1):
            selection, molecule = st.columns([1, 5])
            label = "推荐" if row["recommended"] else "候选"
            approved = selection.checkbox(
                f"{label} {index}", key=f"{key}_select_{index}"
            )
            smiles = molecule.text_input(
                f"SMILES {index}", row["smiles"], key=f"{key}_smiles_{index}"
            )
            alerts = "、".join(row["pains_alerts"]) if row["pains_alerts"] else "无警示"
            molecule.caption(
                f"{row['rule_description']} · MW {row['mw']:.2f} Da · LogP {row['logp']:.3f} · "
                f"ΔLogP {row['delta_logp']:+.3f} · TPSA {row['tpsa']:.2f} Å² · HBD {row['hbd']} · "
                f"HBA {row['hba']} · QED {row['qed']:.3f} · PAINS {alerts}"
            )
            if approved:
                approved_smiles.append(smiles)

        save = st.checkbox("保存为筛选模板")
        with st.expander("筛选模板"):
            target = st.text_input("靶点", suggested["target"])
            mw, logp = st.columns(2)
            max_mw = mw.number_input("MW 上限 (Da)", value=float(thresholds["max_mw"]))
            max_logp = logp.number_input(
                "LogP 上限", value=float(thresholds["max_logp"])
            )
            hbd, hba, violations = st.columns(3)
            max_hbd = hbd.number_input(
                "HBD 上限", min_value=0, value=thresholds["max_hbd"]
            )
            max_hba = hba.number_input(
                "HBA 上限", min_value=0, value=thresholds["max_hba"]
            )
            max_violations = violations.number_input(
                "允许的 Lipinski 违规项数",
                min_value=0,
                max_value=4,
                value=thresholds["max_violations"],
            )
            search_terms = st.text_area(
                "检索词（每行一项）", "\n".join(suggested["search_terms"])
            )

        submitted = st.form_submit_button("提交审批")
        validation = st.container()
        if proposal["validation_error"] is not None:
            validation.error(proposal["validation_error"])

    if not submitted:
        return
    if not approved_smiles:
        validation.error("请至少选择一个候选分子。")
        return
    template = None
    if save:
        template = {
            "target": target,
            "thresholds": {
                "max_mw": max_mw,
                "max_logp": max_logp,
                "max_hbd": max_hbd,
                "max_hba": max_hba,
                "max_violations": max_violations,
            },
            "search_terms": [
                term.strip() for term in search_terms.splitlines() if term.strip()
            ],
        }
    decision = {
        "approved_smiles": approved_smiles,
        "save_template": save,
        "template": template,
    }
    if (
        show_run(client, "resume", {"decision": decision}, validation=validation)
        is not None
    ):
        st.rerun()


def render_history(client: httpx.Client, messages: list[dict], pending: bool) -> None:
    for index, message in enumerate(messages):
        role = message["role"]
        if role == "human":
            st.chat_message("user").write(message["content"])
        elif role == "ai":
            if not (message["tool_calls"] or message["invalid_tool_calls"]):
                with st.chat_message("assistant"):
                    show_reply(message["content"])
            for call in message["tool_calls"]:
                match call:
                    case {"name": "run_python", "args": args}:
                        with st.chat_message("assistant"):
                            show_python_code(st.expander("沙盒代码"), args)
        elif role == "tool":
            name = message.get("name")
            if name == RUN_PYTHON:
                with st.chat_message("assistant"):
                    failed = message["status"] == "error"
                    label = "沙盒执行失败" if failed else "沙盒执行完成"
                    show_python_result(
                        client,
                        st.expander(label, expanded=failed),
                        st.container(),
                        message["content"],
                        message.get("files"),
                    )
                continue
            if (
                name is not None
                and message["status"] == "success"
                and (table := chemistry_table(name, message["content"])) is not None
            ):
                with st.chat_message("assistant"):
                    st.expander(f"{name} · 工具结果").dataframe(
                        table, width="stretch", hide_index=True
                    )
                continue
            # A capped turn ends with the graph's explanatory ToolMessage.
            last_in_turn = (
                not pending
                if index + 1 == len(messages)
                else messages[index + 1]["role"] == "human"
            )
            if last_in_turn:
                st.chat_message("assistant").write(message["content"])


def main() -> None:
    st.set_page_config(page_title="PharmaFlow Agent")
    st.title("PharmaFlow Agent")
    with httpx.Client(base_url=API_BASE_URL) as client:
        try:
            sidebar(client)
            state = client.get(f"/api/threads/{st.session_state.thread_id}")
            state.raise_for_status()
            thread = state.json()
        except httpx.HTTPError as exc:
            st.sidebar.error(error_detail(exc))
            st.stop()
        pending = bool(thread["next_nodes"])
        incomplete = thread.get("incomplete_turn", False)
        render_history(client, thread["messages"], pending or incomplete)
        if approval := thread.get("pending_approval"):
            show_approval(client, approval)
            return
        if pending:
            st.info("上一轮尚未结束，待执行节点：" + "、".join(thread["next_nodes"]))
        elif incomplete:
            st.info("上一轮未生成答复。")
        if message := st.chat_input("输入问题"):
            st.chat_message("user").markdown(message)
            with st.chat_message("assistant"):
                dataset = st.session_state.dataset
                payload = {
                    "message": message,
                    "dataset_id": None if dataset is None else dataset["dataset_id"],
                }
                outcome = show_run(client, "runs", payload)
            if outcome == "interrupt" or (pending and outcome == "done"):
                st.rerun()  # Display the recovered reply in its original turn.


if __name__ == "__main__":
    main()
