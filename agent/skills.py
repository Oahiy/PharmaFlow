"""Discover Agent Skills and expose text from a node's assigned skills."""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Annotated, Literal, NamedTuple

import yaml
from langchain_core.messages import ToolMessage
from langchain_core.tools import BaseTool, InjectedToolCallId, tool
from pydantic import BaseModel, ConfigDict, Field

from .config import PROJECT_ROOT, SkillsMode

SKILLS_DIR = PROJECT_ROOT / "skills"
LOAD_SKILL = "load_skill"
READ_SKILL_FILE = "read_skill_file"
SKILL_TOOL_NAMES = frozenset({LOAD_SKILL, READ_SKILL_FILE})


class SkillMetadata(BaseModel):
    """The discovery fields at the top of SKILL.md."""

    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)

    name: str = Field(
        min_length=1, max_length=64, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
    )
    description: str = Field(min_length=1, max_length=1024, pattern=r"\S")


@dataclass(frozen=True)
class Skill:
    metadata: SkillMetadata
    body: str
    root: Path


type SkillRegistry = dict[str, Skill]


class _FrontmatterLoader(yaml.SafeLoader):
    def construct_mapping(self, node: yaml.MappingNode, deep: bool = False) -> dict:
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise ValueError("YAML frontmatter 含有重复键。")
        return mapping


def _contained_path(root: Path, path: str) -> Path:
    if not path or "\x00" in path:
        raise ValueError(f"技能文件路径不能为空或包含空字节：{path!r}")
    # Windows path syntax also recognizes POSIX slashes.
    windows_path = PureWindowsPath(path)
    if windows_path.anchor or ".." in windows_path.parts:
        raise ValueError(f"技能文件须使用目录内的相对路径：{path!r}")
    try:
        resolved = (root / path).resolve()
    except RuntimeError as exc:
        raise ValueError(f"无法解析技能文件路径 {path!r}：{exc}") from exc
    if resolved == root or not resolved.is_relative_to(root):
        raise ValueError(f"技能文件路径超出目录范围或指向技能目录本身：{path!r}")
    return resolved


def _read_utf8(path: Path) -> str:
    if not path.is_file():
        raise ValueError(f"技能文件不存在或不是普通文件：{path}")
    content = path.read_text(encoding="utf-8")
    if "\x00" in content:
        raise ValueError(f"技能文件包含空字节，须为 UTF-8 文本：{path}")
    return content


def _parse_skill(root: Path, directory_name: str) -> Skill:
    text = _read_utf8(_contained_path(root, "SKILL.md"))
    start, _, rest = text.partition("\n")
    if start.rstrip() != "---":
        raise ValueError("SKILL.md 顶部缺少 YAML frontmatter 起始分隔线 ---。")
    lines = rest.splitlines(keepends=True)
    for index, line in enumerate(lines):
        if line.rstrip() == "---":
            break
    else:
        raise ValueError("SKILL.md 缺少 YAML frontmatter 结束分隔线 ---。")

    metadata = SkillMetadata.model_validate(
        yaml.load("".join(lines[:index]), Loader=_FrontmatterLoader)
    )
    if metadata.name != directory_name:
        raise ValueError(
            f"name {metadata.name!r} 必须与目录名 {directory_name!r} 一致。"
        )
    body = "".join(lines[index + 1 :]).strip("\n")
    if not body.strip():
        raise ValueError("SKILL.md 的 Markdown 正文不能为空。")
    return Skill(metadata=metadata, body=body, root=root)


def load_skills(skills_dir: Path = SKILLS_DIR) -> SkillRegistry:
    """Validate visible skill directories and load their metadata and instructions."""
    if not skills_dir.is_dir():
        raise ValueError(f"技能目录不存在或不是目录：{skills_dir}")
    root = skills_dir.resolve()
    entries = sorted(path for path in root.iterdir() if not path.name.startswith("."))
    if not entries:
        raise ValueError(f"技能目录没有可用技能：{root}")

    skills: SkillRegistry = {}
    for entry in entries:
        if not entry.is_dir():
            raise ValueError(f"技能目录下的可见项必须是目录：{entry}")
        try:
            skill = _parse_skill(_contained_path(root, entry.name), entry.name)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            raise ValueError(f"无法加载 {entry / 'SKILL.md'}：{exc}") from exc
        skills[skill.metadata.name] = skill
    return skills


def skill_references(skill: Skill) -> Iterator[tuple[str, str]]:
    """Read the files under references/ with paths relative to the skill root."""
    directory = _contained_path(skill.root, "references")
    if not directory.exists():
        return
    if not directory.is_dir():
        raise ValueError(f"技能参考资料须放在 references/ 目录中：{directory}")
    for entry in sorted(directory.rglob("*")):
        path = (Path("references") / entry.relative_to(directory)).as_posix()
        resolved = _contained_path(skill.root, path)
        if not resolved.is_dir():
            yield path, _read_utf8(resolved)


class LoadSkillInput(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    name: str = Field(description="Name of an available Agent Skill.")
    tool_call_id: Annotated[str, InjectedToolCallId]


class ReadSkillFileInput(LoadSkillInput):
    path: str = Field(
        description=(
            "Exact relative file path explicitly linked in the loaded SKILL.md body "
            "(e.g. references/ctcae-and-ctgov.md). Never guess unlisted file names."
        )
    )


class LoadedSkill(BaseModel):
    status: Literal["success"] = "success"
    name: str
    content: str


class SkillFile(LoadedSkill):
    path: str


class SkillError(BaseModel):
    status: Literal["error"] = "error"
    name: str
    error: str
    available_skills: list[str]


def _tool_message(
    tool_name: str, call_id: str, output: LoadedSkill | SkillError
) -> ToolMessage:
    return ToolMessage(
        name=tool_name,
        tool_call_id=call_id,
        status=output.status,
        content=output.model_dump_json(),
        artifact={"structured_content": output.model_dump(mode="json")},
    )


def create_skill_tools(skills: SkillRegistry) -> tuple[BaseTool, BaseTool]:
    """Create local tools limited to the supplied node's skill registry."""

    def unknown_skill(name: str) -> SkillError:
        return SkillError(
            name=name, error=f"未知技能 {name!r}。", available_skills=list(skills)
        )

    @tool(LOAD_SKILL, args_schema=LoadSkillInput)
    def load_skill(
        name: str, tool_call_id: Annotated[str, InjectedToolCallId]
    ) -> ToolMessage:
        """Load a skill's operating instructions.

        Args:
            name: An available skill name.
            tool_call_id: ID injected by the tool runtime.

        Returns:
            Skill name and Markdown body, or an error with available skill names.
        """
        skill = skills.get(name)
        output = (
            unknown_skill(name)
            if skill is None
            else LoadedSkill(name=name, content=skill.body)
        )
        return _tool_message(LOAD_SKILL, tool_call_id, output)

    @tool(READ_SKILL_FILE, args_schema=ReadSkillFileInput)
    def read_skill_file(
        name: str, path: str, tool_call_id: Annotated[str, InjectedToolCallId]
    ) -> ToolMessage:
        """Read a UTF-8 reference file explicitly linked by an available skill.

        Args:
            name: An available skill name.
            path: Exact relative path explicitly linked in the skill's SKILL.md body.
                Skill directories never store drug labels or trial data; never guess paths.
            tool_call_id: ID injected by the tool runtime.

        Returns:
            Skill name, path, and file text, or an error describing the failed read.
        """
        skill = skills.get(name)
        if skill is None:
            return _tool_message(READ_SKILL_FILE, tool_call_id, unknown_skill(name))
        try:
            content = _read_utf8(_contained_path(skill.root, path))
        except (OSError, ValueError) as exc:
            output = SkillError(
                name=name,
                error=f"无法读取技能文件 {path!r}：{exc}",
                available_skills=list(skills),
            )
            return _tool_message(READ_SKILL_FILE, tool_call_id, output)
        return _tool_message(
            READ_SKILL_FILE,
            tool_call_id,
            SkillFile(name=name, path=path, content=content),
        )

    return load_skill, read_skill_file


class SkillScope(NamedTuple):
    instructions: str | None
    tools: tuple[BaseTool, ...]


def skill_scope(
    skills: SkillRegistry | None, names: tuple[str, ...], mode: SkillsMode
) -> SkillScope:
    """Build the resident instructions and tools for one ReAct node."""
    if skills is None:
        return SkillScope(None, ())
    scoped = {name: skills[name] for name in names}
    if mode == "inline":
        sections = []
        for name, skill in scoped.items():
            sections.append(f"## 技能 {name}\n\n{skill.body}")
            sections.extend(
                f"### {name}/{path}\n\n{text}" for path, text in skill_references(skill)
            )
        return SkillScope("\n\n".join(sections), ())

    lines = [
        "可用技能",
        *(f"- {name} — {skill.metadata.description}" for name, skill in scoped.items()),
        (
            "本节点配有领域技能。凡执行临床安全性/不良事件核查（含单试验登记表、说明书不良反应表或论文核查）、"
            "候选分子类药性筛选、类似物枚举或沙盒数据分析/脚本修正任务（含修正前序报错脚本）时，"
            "务必在首个工具调用轮次调用 load_skill(name) 加载操作说明（可与首个业务工具同轮并行调用）。"
            "仅当已加载的正文明确列出参考文件相对路径链接时，才调用 read_skill_file(name, path)；"
            "技能目录不含药品说明书或试验结果，禁止猜测未列出的文件路径。"
            "这两个工具成功返回的 content 提供领域操作说明和参考资料。"
        ),
    ]
    return SkillScope("\n".join(lines), create_skill_tools(scoped))
