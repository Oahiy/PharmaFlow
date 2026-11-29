import json
from hashlib import sha256
from pathlib import Path
from shutil import copytree

import pytest
from langchain_core.messages import AIMessage
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import ValidationError
from test_ae_graph import SOTORASIB_QUERY, paper
from test_multi_eval import settings_for
from test_multi_graph import config_for, request, task, turn

from agent.config import GraphSettings
from agent.context import estimate_tokens
from agent.graph import build_graph
from agent.multi import AE_LIT_PROMPT
from agent.references import history_ids, observed_ids
from agent.skills import (
    LOAD_SKILL,
    READ_SKILL_FILE,
    SKILLS_DIR,
    create_skill_tools,
    load_skills,
    skill_references,
)
from eval.cases import load_cases
from eval.provenance import graph_config, tool_schema_digest
from eval.scoring import assess_path, multi_score_messages, observed_calls, score_case
from mcp_servers.chem.models import DruglikeInput
from mcp_servers.chem.tools import filter_druglike as screen_molecules

AE = "ae-comparability"
DRUGLIKE = "druglike-screening"
REFERENCE = "references/ctcae-and-ctgov.md"


@pytest.fixture
def skills():
    return load_skills()


@pytest.fixture
def skill_directory(tmp_path):
    directory = tmp_path / "example"
    directory.mkdir()
    return directory


@pytest.fixture
def screening(mcp_tool):
    @mcp_tool("chem", response_format="content_and_artifact")
    def filter_druglike(request: DruglikeInput):
        """Screen local molecules using RDKit Lipinski and PAINS filters."""
        result = screen_molecules(request)
        return result.model_dump_json(), {
            "structured_content": result.model_dump(mode="json")
        }

    return filter_druglike


@pytest.fixture
def screening_case():
    return next(case for case in load_cases().cases if case.id == "S02")


def invoke(tool, **args):
    return tool.invoke(request((tool.name, "skill-call", args)).tool_calls[0])


def load_call(name):
    return request((LOAD_SKILL, f"load-{name}", {"name": name}))


def test_load_repository_skills(skills):
    assert set(skills) == {AE, DRUGLIKE}
    for name, skill in skills.items():
        assert skill.metadata.name == skill.root.name == name
        assert skill.metadata.description
        assert skill.body.startswith("# ")
    assert REFERENCE in skills[AE].body


@pytest.mark.parametrize(
    ("manifest", "reason"),
    [
        ("description: 用途", "name"),
        ("name: example", "description"),
        ("name: example\ndescription: 用途\nversion: 1", "extra_forbidden"),
        ("name: Example_Name\ndescription: 用途", "string_pattern_mismatch"),
        ("name: a--b\ndescription: 用途", "string_pattern_mismatch"),
        (f"name: {'a' * 65}\ndescription: 用途", "string_too_long"),
        (f"name: example\ndescription: {'用' * 1025}", "string_too_long"),
        ("name: example\ndescription: 123", "string_type"),
        ("name: example\nname: example\ndescription: 用途", "重复键"),
        ("name: example\ndescription: ' '", "string_pattern_mismatch"),
        ("name: another\ndescription: 用途", "必须与目录名"),
        ("name: example\ndescription: [", "YAML|expected the node content"),
    ],
)
def test_reject_invalid_metadata(skill_directory, manifest, reason):
    (skill_directory / "SKILL.md").write_text(
        f"---\n{manifest}\n---\n\n正文。\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match=reason):
        load_skills(skill_directory.parent)


@pytest.mark.parametrize(
    ("document", "reason"),
    [
        ("name: example\ndescription: 用途\n---\n正文", "起始分隔线"),
        ("---\nname: example\ndescription: 用途\n正文", "结束分隔线"),
        ("---\nname: example\ndescription: 用途\n---\n \n", "正文不能为空"),
    ],
)
def test_reject_invalid_skill_document(skill_directory, document, reason):
    (skill_directory / "SKILL.md").write_text(document, encoding="utf-8")
    with pytest.raises(ValueError, match=reason):
        load_skills(skill_directory.parent)


def test_reject_missing_skill_directory_and_unexpected_entries(tmp_path):
    with pytest.raises(ValueError, match="目录不存在"):
        load_skills(tmp_path / "missing")
    (tmp_path / ".ignored").touch()
    with pytest.raises(ValueError, match="没有可用技能"):
        load_skills(tmp_path)
    unexpected = tmp_path / "visible.txt"
    unexpected.touch()
    with pytest.raises(ValueError, match="可见项必须是目录"):
        load_skills(tmp_path)


def test_reject_missing_skill_md(skill_directory):
    with pytest.raises(ValueError, match=r"SKILL\.md.*不存在"):
        load_skills(skill_directory.parent)


def test_hidden_entries_are_ignored(skill_directory):
    (skill_directory.parent / ".ignored").mkdir()
    (skill_directory / "SKILL.md").write_text(
        "---\nname: example\ndescription: 用途\n---\n\n正文。\n", encoding="utf-8"
    )
    assert list(load_skills(skill_directory.parent)) == ["example"]


def test_load_skill_returns_body_without_frontmatter(skills):
    load, _ = create_skill_tools(skills)
    result = invoke(load, name=AE)
    assert result.name == LOAD_SKILL and result.tool_call_id == "skill-call"
    assert result.status == "success"
    assert (
        json.loads(result.text)
        == result.artifact["structured_content"]
        == {
            "status": "success",
            "name": AE,
            "content": skills[AE].body,
        }
    )
    assert "description:" not in result.text


@pytest.mark.parametrize("unknown", [DRUGLIKE, "missing"])
def test_skill_tools_report_only_available_names(skills, unknown):
    load, read = create_skill_tools({AE: skills[AE]})
    for result in (
        invoke(load, name=unknown),
        invoke(read, name=unknown, path=REFERENCE),
    ):
        assert result.status == "error"
        payload = result.artifact["structured_content"]
        assert payload["status"] == "error"
        assert unknown in payload["error"]
        assert payload["available_skills"] == [AE]


def test_read_skill_file_returns_reference(skills):
    _, read = create_skill_tools(skills)
    result = invoke(read, name=AE, path=REFERENCE)
    assert result.status == "success"
    assert result.artifact["structured_content"] == {
        "status": "success",
        "name": AE,
        "path": REFERENCE,
        "content": (skills[AE].root / REFERENCE).read_text(encoding="utf-8"),
    }


@pytest.mark.parametrize(
    "path",
    [
        "",
        "../SKILL.md",
        "references/../SKILL.md",
        "/tmp/SKILL.md",
        r"C:\SKILL.md",
        ".",
        "references",
        "missing.md",
        "a\x00b",
    ],
)
def test_read_skill_file_rejects_invalid_paths(skills, path):
    _, read = create_skill_tools(skills)
    result = invoke(read, name=AE, path=path)
    assert result.status == "error"
    assert "无法读取技能文件" in result.artifact["structured_content"]["error"]


def test_read_skill_file_rejects_escaping_links_and_binary_files(tmp_path):
    root = tmp_path / "skills"
    copytree(SKILLS_DIR, root)
    skills = load_skills(root)
    _, read = create_skill_tools(skills)
    reference_dir = skills[AE].root / "references"
    (reference_dir / "escape.md").symlink_to(skills[DRUGLIKE].root / "SKILL.md")
    (reference_dir / "escape-dir").symlink_to(
        skills[DRUGLIKE].root, target_is_directory=True
    )
    (reference_dir / "invalid-utf8").write_bytes(b"\xff")
    (reference_dir / "null-byte").write_bytes(b"a\x00b")
    for path, detail in (
        ("escape.md", "超出目录范围"),
        ("escape-dir/SKILL.md", "超出目录范围"),
        ("invalid-utf8", "invalid start byte"),
        ("null-byte", "包含空字节"),
    ):
        result = invoke(read, name=AE, path=f"references/{path}")
        assert result.status == "error"
        assert detail in result.artifact["structured_content"]["error"]


def test_graph_settings_read_and_validate_skills_mode(monkeypatch):
    monkeypatch.delenv("AGENT_SKILLS_MODE", raising=False)
    assert GraphSettings.from_env().skills_mode == "on_demand"
    monkeypatch.setenv("AGENT_SKILLS_MODE", "inline")
    assert GraphSettings.from_env().skills_mode == "inline"
    monkeypatch.setenv("AGENT_SKILLS_MODE", "other")
    with pytest.raises(ValidationError, match="skills_mode"):
        GraphSettings.from_env()


def test_citation_ids_ignore_skill_arguments_and_results(tmp_path):
    copytree(SKILLS_DIR, tmp_path / "skills")
    skills = load_skills(tmp_path / "skills")
    path = "references/NCT99999999.md"
    (skills[AE].root / path).write_text(
        "PMID:99999999 upload_example", encoding="utf-8"
    )
    _, read = create_skill_tools(skills)
    call = request((READ_SKILL_FILE, "read", {"name": AE, "path": path}))
    result = read.invoke(call.tool_calls[0])
    assert result.status == "success"
    assert observed_ids([call, result]) == set()
    assert history_ids([call, result, AIMessage(content="PMID:123")]) == {"PMID:123"}


def test_failed_skill_call_is_a_tool_error(skills):
    load, _ = create_skill_tools(skills)
    call = load_call("missing")
    result = load.invoke(call.tool_calls[0])
    assessment = assess_path([], observed_calls([call, result]), "已答复。")
    assert assessment.tools_correct
    assert assessment.failures == {"tool_error"}
    assert "未知技能" in assessment.detail["calls"][0]["tool_message"]


def assert_skill_prompt(prompt, skills, active, mode):
    for name, skill in skills.items():
        if name not in active:
            assert name not in prompt
            assert skill.metadata.description not in prompt
        elif mode == "on_demand":
            assert name in prompt
            assert skill.metadata.description in prompt
            assert skill.body not in prompt
        else:
            assert skill.body in prompt
        for _, text in skill_references(skill):
            assert (text.strip() in prompt) == (name in active and mode == "inline")


async def test_single_agent_modes_preserve_screening_score(
    skills, task8_model, screening, screening_case
):
    step = screening_case.accepted_paths[0][0]
    screening_call = request((step.tool, step.id, {"request": step.request}))
    estimates = {}
    for mode in ("on_demand", "inline"):
        on_demand = mode == "on_demand"
        settings = settings_for("single", trim_tool_fields=True)
        settings = settings.model_copy(
            update={
                "graph": GraphSettings(trim_tool_fields=True, skills_mode=mode),
            }
        )
        model = task8_model(
            replies={
                "single": [
                    *([load_call(DRUGLIKE)] if on_demand else []),
                    screening_call,
                    AIMessage(content="总数 50。通过 16。"),
                ]
            }
        )
        graph = build_graph(
            model, [screening], InMemorySaver(), settings=settings.graph, skills=skills
        )
        state = await graph.ainvoke(turn(screening_case.question), config_for(graph))
        assessment = score_case(screening_case, state["messages"])
        assert assessment.failure_type is None
        messages, bound_names = model.received["single"][0]
        actual_tools = [screening, *(create_skill_tools(skills) if on_demand else ())]
        assert bound_names == tuple(tool.name for tool in actual_tools)
        assert_skill_prompt(messages[0].text, skills, {AE, DRUGLIKE}, mode)
        estimates[mode] = estimate_tokens(
            [messages[0]], [convert_to_openai_tool(tool) for tool in actual_tools]
        )
        if on_demand:
            loaded = model.received["single"][1][0][-1]
            assert json.loads(loaded.text)["content"] == skills[DRUGLIKE].body

        config = graph_config(settings, [screening], skills=skills)
        digest = sha256(messages[0].text.encode("utf-8")).hexdigest()
        assert (
            config["system_prompt_sha256"]
            == config["node_system_prompt_sha256"]["agent"]
            == digest
        )
        assert config["tool_schema_sha256"] == tool_schema_digest(actual_tools)
        assert config["skills"]["mode"] == mode
        assert {entry["name"] for entry in config["skills"]["items"]} == {AE, DRUGLIKE}

    assert estimates["on_demand"] < estimates["inline"] * 0.75


async def test_worker_modes_scope_skills_and_finish_ae_and_screening(
    skills,
    task8_model,
    plan_reply,
    ae_tools,
    screening,
    screening_case,
    annotated_pubmed_record,
    extraction_reply,
):
    _, raw = annotated_pubmed_record("36764316")
    step = screening_case.accepted_paths[0][0]
    read = request((READ_SKILL_FILE, "read-ae", {"name": AE, "path": REFERENCE}))
    estimates = {}
    business_tools = [ae_tools[0], screening]
    for mode in ("on_demand", "inline"):
        on_demand = mode == "on_demand"
        settings = settings_for("multi").model_copy(
            update={
                "graph": GraphSettings(
                    mode="multi", structured_worker_results=False, skills_mode=mode
                ),
            }
        )
        model = task8_model(
            replies={
                "Planner": [
                    plan_reply(
                        task("lit", "search_evidence"),
                        task("mol", step.tool),
                        ae_query=SOTORASIB_QUERY,
                    )
                ],
                "LitResearcher": [
                    *([load_call(AE), read] if on_demand else []),
                    request(paper("36764316")),
                    AIMessage(content="参见 PMID:36764316。"),
                ],
                "MolAnalyst": [
                    *([load_call(DRUGLIKE)] if on_demand else []),
                    request((step.tool, step.id, {"request": step.request})),
                    AIMessage(content="总数 50。通过 16。"),
                ],
                "AEExtractor": [extraction_reply(raw)],
                "Reporter": [
                    AIMessage(content="总数 50。通过 16。参见 PMID:36764316。")
                ],
            }
        )
        graph = build_graph(
            model,
            business_tools,
            InMemorySaver(),
            settings=settings.graph,
            extraction_model=model,
            skills=skills,
        )
        state = await graph.ainvoke(turn("查不良事件并筛选候选集"), config_for(graph))
        assert state["issues"] == state["reporter_unverified_ids"] == []
        (lit_result,) = state["evidence_results"]
        assert "PMID:36764316" in lit_result.observed_ids
        assert lit_result.extraction.records
        (mol_result,) = state["molecule_results"]
        assert score_case(screening_case, mol_result.messages).failure_type is None
        calls = observed_calls(multi_score_messages(state))
        assert [call.name for call in calls] == (
            [LOAD_SKILL, READ_SKILL_FILE, "search_evidence", LOAD_SKILL, step.tool]
            if on_demand
            else ["search_evidence", step.tool]
        )
        if on_demand:
            assert all(call.result.status == "success" for call in calls)
            reference = model.received["LitResearcher"][2][0][-1]
            assert json.loads(reference.text)["path"] == REFERENCE

        config = graph_config(settings, business_tools, skills=skills)
        for role, name, tool in (
            ("LitResearcher", AE, ae_tools[0]),
            ("MolAnalyst", DRUGLIKE, screening),
        ):
            messages, bound_names = model.received[role][0]
            actual_tools = [
                tool,
                *(create_skill_tools({name: skills[name]}) if on_demand else ()),
            ]
            assert bound_names == tuple(tool.name for tool in actual_tools)
            assert_skill_prompt(messages[0].text, skills, {name}, mode)
            assert AE_LIT_PROMPT not in messages[0].text
            estimates[role, mode] = estimate_tokens(
                [messages[0]], [convert_to_openai_tool(tool) for tool in actual_tools]
            )
            prompt = messages[0].text.split('\n\n<data kind="subtask">', 1)[0]
            prompts = config[
                "ae_node_system_prompt_sha256"
                if role == "LitResearcher"
                else "node_system_prompt_sha256"
            ]
            assert prompts[role] == sha256(prompt.encode("utf-8")).hexdigest()
            assert config["worker_tool_schema_sha256"][role] == tool_schema_digest(
                actual_tools
            )

        for role, expected in (
            ("Planner", ("Plan",)),
            ("Reporter", ()),
            ("AEExtractor", ("AEExtraction",)),
        ):
            messages, names = model.received[role][0]
            assert names == expected
            assert all(
                name not in messages[0].text
                for name in (AE, DRUGLIKE, LOAD_SKILL, READ_SKILL_FILE)
            )

    for role in ("LitResearcher", "MolAnalyst"):
        assert estimates[role, "on_demand"] < estimates[role, "inline"] * 0.75


def test_skill_digest_tracks_reference_changes(tmp_path):
    directory = tmp_path / "skills"
    copytree(SKILLS_DIR, directory)
    settings = settings_for("single")
    first = graph_config(settings, [], skills=load_skills(directory))
    reference = directory / AE / Path(REFERENCE)
    with reference.open("a", encoding="utf-8") as file:
        file.write("\n更新参考说明。\n")
    changed = graph_config(settings, [], skills=load_skills(directory))
    assert first["system_prompt_sha256"] == changed["system_prompt_sha256"]
    before, after = [
        {item["name"]: item["sha256"] for item in cfg["skills"]["items"]}
        for cfg in (first, changed)
    ]
    assert before[AE] != after[AE]
    assert before[DRUGLIKE] == after[DRUGLIKE]
