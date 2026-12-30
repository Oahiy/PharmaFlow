"""Plan independent work, run checkpointed ReAct branches, and report their results."""

from collections.abc import Iterator
from typing import Literal

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langchain_core.utils.function_calling import convert_to_openai_tool
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode
from langgraph.store.base import BaseStore
from langgraph.types import Overwrite, Send, interrupt
from pydantic import JsonValue, ValidationError

from sandbox.models import RUN_PYTHON

from .approvals import AnalogComparison, ApprovalDecision
from .config import GraphSettings
from .context import (
    DATA_INSTRUCTIONS,
    data_block,
    message_data,
    model_config,
    prepare_input,
    render_prompt,
    retained_messages,
    without_skill_calls,
)
from .evidence.comparability import assess
from .evidence.extraction import (
    discover_trials,
    enrich_records,
    extract_batch,
    extract_pubmed_documents,
    merge_pubmed_chunks,
    pubmed_chunks,
)
from .evidence.models import EvidenceBatch, unique_evidence
from .evidence.registry import trials_for
from .evidence.report import comparison_data, render_ae_report
from .evidence.supplement import supplementary_requests
from .graph import (
    MAX_CRITIC_RETURNS,
    MULTI_GRAPH_NAME,
    execute_tools,
    react_recursion_limit,
    react_reply,
    requests_tools,
)
from .mcp_client import MCP_LIT_MODE, MCP_SERVER
from .molecules import compare_approved, prepare_approval, render_analog_comparison
from .references import cited_ids, observed_ids
from .skills import SkillRegistry, skill_scope
from .state import (
    AE_SUPPLEMENT_ID,
    ChatMessage,
    CriticIssue,
    DialogueHistory,
    HistorySummary,
    MultiState,
    Plan,
    Subtask,
    TaskKind,
    WorkerInput,
    WorkerResult,
    WorkerState,
    ordered_results,
    results_by_task,
)
from .templates import TEMPLATE_GUIDANCE, recall_template, template_user_id

PLANNER = "Planner"
REPORTER = "Reporter"
LIT_RESEARCHER = "LitResearcher"
MOL_ANALYST = "MolAnalyst"
CRITIC = "Critic"
REVIEW_AE = "ReviewAEEvidence"
WORKER_NODES = {"lit": LIT_RESEARCHER, "mol": MOL_ANALYST}
WORKER_SKILLS = {"lit": ("ae-comparability",), "mol": ("druglike-screening",)}
AE_SUPPLEMENT_GOAL = "补充检索可比性核查指出的证据缺口与冲突来源。"
AE_REPLAY_GUIDANCE = (
    "lit-mcp 当前使用录制回放。AE 核查和补检分配本地 search_evidence 定位论文。"
    "需要登记结果时分配 get_trial_adverse_events，由已知试验登记表提供 NCT。"
    "只有用户要求原样提交完整外部检索式时，AE 子任务才分配或调用 search_pubmed 或 search_trials。"
)
AE_LIVE_GUIDANCE = (
    "lit-mcp 当前处于 live 在线模式。本地证据库（search_evidence）仅包含本地已建索引语料"
    "（默认内置 KRAS G12C 语料）。核查本地未收录的药物、靶点或搜索无命中时，"
    "直接分配并调用在线工具：用 search_pubmed 检索论文摘要，"
    "known_trials 为空且查询限定了分期或适应证时，即使已知 NCT 号也应调用 search_trials 或 search_pubmed "
    "核实试验名称、分期和适应证；再调用 get_trial_adverse_events 核查登记表、调用 get_label_section 核查说明书。"
    "控制调用次数、避免重复请求，并预留最后一步输出完整结论正文。"
)

PLANNER_PROMPT = (
    "你是 PharmaFlow Planner，负责安排临床安全性证据核查和候选分子的类药性筛选。"
    "按本轮请求规划子任务，给出唯一 ID、类型、目标和必要的可用工具。"
    "所有子任务会在同一超步同时并行启动，彼此看不到对方的工具结果。"
    "因此，凡后一步需要前一步的工具结果（例如先 search_trials 取前几项 NCT 号再查登记表、"
    "先用 get_trial_adverse_events 查试验治疗组取得主试验药通用名再调 get_label_section 查说明书），"
    "或用户要求“先……读完后再……/按检索顺序/按试验顺序依次查”的多步调用链，"
    "严禁拆成多个子任务，必须合并为单个子任务并在 tools 中分配全部所需工具，在 goal 中写明严格串行顺序。"
    "同一临床安全性/不良事件核查问题涉及多个 lit 工具时，优先合并为单个 lit 子任务（分配所需的全部 lit 工具）；"
    "仅当任务分属不同领域（如 lit 与 mol）或参数完全独立且无先后顺序要求时才并行，整个计划最多有一个 mol 子任务。\n"
    "按请求选择专用工具，只分配完成目标所需的工具。\n"
    "- PubMed 检索用 search_pubmed。按条件发现试验用 search_trials，"
    "已知试验号查不良事件用 get_trial_adverse_events。查 openFDA 说明书章节用 get_label_section。"
    "跨来源检索证据片段或明确要求该工具时才分配 search_evidence。\n"
    "- 逐条计算分子性质（包括报告非法 SMILES 行）用 compute_properties。"
    "类药性筛选用 filter_druglike。自定义排序、统计或画图才用 run_python，"
    "如果脚本需要新的分子性质数据，同时分配 export_properties。\n"
    "- 用户要求改造单个母核以降低 LogP 时，给 mol 子任务分配 enumerate_analogs。"
    "分子候选来自枚举工具，模型负责排序与解释，人工审批后由程序重算性质。\n"
    "将用户指定的查询参数和输出要求交给 worker。"
    "worker 会读取原始用户消息和对话历史，由它们取得原样参数。无需工具时返回空列表。\n"
    "ae_query 决定是否启用系统的不良事件结构化抽取与可比性核查管线（自动从 PubMed 论文、"
    "ClinicalTrials.gov 登记表和说明书 adverse_reactions_table 抽取记录并生成对比表与冲突判定）。"
    "满足以下任一条件时，无论用户是否已指定具体工具名，都必须填写 ae_query（不得省略）：\n"
    "1. 用户点名具体药物（如 sotorasib、adagrasib），要求跨来源或跨试验核查、比较不良事件发生率、口径可比性或冲突"
    "（例如论文 vs 登记表、说明书分级表 vs 论文/登记表、两药三期试验 TRAE 汇总核查）；\n"
    "2. 用户点名具体药物，要求通过 get_trial_adverse_events、get_label_section(adverse_reactions_table) 或 PubMed 论文"
    "核查并计算该药某项具体或汇总不良事件的发生率（例如某试验原始给药组的严重全因 Pneumonitis 发生率）。\n"
    "以下情况必须将 ae_query 留为 null：\n"
    "1. 仅用 search_evidence 检索说明书警告/正文叙事段落（如 warnings_and_cautions 中按既往免疫治疗时间分组的肝毒性描述），"
    "因为结构化抽取管线不解析警告正文段落；\n"
    "2. 未点名药物（需先从工具结果发现药名），或以 search_trials/search_pubmed 发现未知试验、"
    "仅逐组抄报受影响人数/风险人数或说明书示例条目而不作发生率计算与可比性核查；\n"
    "3. 仅做分子/化学类任务或与不良事件无关的检索。\n"
    "填写 ae_query 时：drugs 填用户点名的药物英文通用名；terms 只填用户明确询问的单个或少数英文不良事件术语"
    '（如 ["diarrhea"]、["pneumonia"]、["pneumonitis"]），禁止发散添加同义词列表，询问汇总事件时必须填 []；'
    "indication、phase、severity、attribution 只填所有待核查来源共同满足的条件，"
    "若并列核对不同分期（如 I/II 期 vs III 期）、不同严重度（如 grade_3_or_higher vs serious 或 grade_3_to_4）"
    "或不同归因（treatment_related vs all_cause）的两个来源，将两者不同的维度填为 null。"
    "填写 ae_query 后至少安排一个 lit 子任务。涉及论文时分配 search_evidence 检索本地证据库。"
    "核对不良事件登记结果时分配 get_trial_adverse_events，原样保留用户已给出的 NCT 号。"
    "核对说明书不良反应分级表时分配 get_label_section。"
    + TEMPLATE_GUIDANCE
    + DATA_INSTRUCTIONS
)
MOL_ANALOG_GUIDANCE = (
    "改造单个母核以降低 LogP 时使用 enumerate_analogs，列出工具实际返回的候选 SMILES、"
    "变换规则与计算描述符（MW、LogP、ΔLogP、TPSA、HBD、HBA、QED、PAINS 警示），排序并说明计算性质取舍。"
    "推荐项按优先顺序用反引号标注工具返回的原样 SMILES。禁止手写或编造未枚举出的 SMILES 与数值。"
    "不将计算描述符外推为水溶性、渗透性、代谢稳定性、生物活性、疗效或安全性。"
    "只给出改造理由和候选排序，程序负责人工审批和重算性质。"
)
WORKER_PROMPTS = {
    "lit": (
        "你是 PharmaFlow LitResearcher。完成文献、试验或药品说明书子任务，用工具核实证据。"
        "按子任务使用指定来源的专用工具。跨来源检索证据片段时才用 search_evidence，"
        "将问题改写为英文检索词并引用 citation_id。"
        "下一个请求的参数依赖前一步时，等工具结果返回后取所需字段，再发起下一次调用。"
        "工具成功返回零条时，报告本次检索没有匹配结果，同一个请求只执行一次。"
        "保留用户指定的原样检索式、检索限制和数据口径。引用查到的 PMID、NCT 号和说明书 set_id。"
    ),
    "mol": (
        "你是 PharmaFlow MolAnalyst。完成候选分子类药性子任务。"
        "从用户的原始消息读取 SMILES 或数据集 ID，内置候选集 ID 为 candidates。"
        "性质计算、Lipinski 和 PAINS 筛选使用 chem-mcp。自定义排序、统计或画图才使用 run_python。"
        "逐条计算按输入顺序呈现。用户要求每条输入只列一行时，"
        "每行只写该输入的原标识和结果或解析错误，答复在最后一个结果行结束。"
        "用默认条件筛选时省略 thresholds，同一份数据和条件只调用一次 filter_druglike。"
        "按结果中 passes_filter 为 true 的项计数。"
        "需要新的分子性质数据时，先用 export_properties，再把派生数据集 ID 传给 run_python。"
        "历史回答给出本次所需的派生数据集 ID 时可直接复用。"
        "导出性质时报告被排除的非法 SMILES 行。派生数据集 ID 为空时结束该项分析。"
        "脚本读取 /work/input 下的数据，禁止手写 SMILES。图表保存为 /work/output 下的 PNG。"
        "每条回复最多调用一次 run_python。遇到代码错误根据 traceback 修正，超时或内存超限时缩小规模。"
        + MOL_ANALOG_GUIDANCE
        + TEMPLATE_GUIDANCE
    ),
}
WORKER_CORE_PROMPTS = {
    "lit": (
        "你是 PharmaFlow LitResearcher。用本轮分配的业务工具完成文献、试验或说明书子任务。"
        "用 search_evidence 时，首次英文 query 就必须同时包含请求或模板中提到的试验名（如 CodeBreaK 200、KRYSTAL-12）、"
        "药物通用名和英文题名关键词；只要返回结果已命中目标论文或目标说明书片段，立即停止继续调用 search_evidence，"
        "不得对同一论文或同一问题发起第二次检索，也不用 search_evidence 代替登记表或说明书专用工具。"
        "下一步参数依赖上一步工具结果，或用户要求“先……读完后再……/按检索顺序/按试验顺序/依次”查询多个试验或多个药物说明书时，"
        "严禁在同一条回复中并行发起多个 get_trial_adverse_events 或多个 get_label_section 调用；"
        "必须严格串行，每条回复只调用当前一步的 1 个业务工具，等结果返回后再调用下一步。"
        "工具返回 truncated 为 true 时说明摘录已截断，不推断截断处之后或未查章节的内容。"
        "保留用户指定的检索式、检索限制和数据口径。引用实际查到的出处。"
    ),
    "mol": (
        "你是 PharmaFlow MolAnalyst。用本轮分配的业务工具完成候选分子类药性子任务。"
        "从用户原始请求取得 SMILES 或数据集 ID。禁止手写 SMILES。"
        "报告 filter_druglike 总数与通过数时，直接使用工具返回的 total_count 和 passed_count。"
        "逐条结果按输入顺序呈现，保留每个输入的原标识和计算结果或解析错误。"
        + MOL_ANALOG_GUIDANCE
        + TEMPLATE_GUIDANCE
    ),
}
AE_LIT_PROMPT = (
    "ClinicalTrials.gov 的严重和其他事件是全因数据，未按 CTCAE 分级。"
    "把用户给出的或 known_trials 中与本任务药物和人群匹配的 NCT 号原样传给 get_trial_adverse_events。"
    "核查具体不良事件时，按每个查询术语传入 term，再检查 matched_count 与 returned_count。"
    "分级的治疗相关数据优先用 search_evidence 查本地 PubMed 摘要。"
    "逐药构造英文题名式检索词定位摘要，使用药物通用名、对照药、疾病全称、试验分期和已知试验名。"
    "先定位试验论文，再用同一篇的 METHODS 和结果段核对分母、分期和事件。"
    "只有结果片段时，用已知 NCT 或论文题名继续查同一篇的方法段。"
    "若已查到对应论文但未报告指定指标，说明缺口并结束该项检索。"
    "要查分级表时用 get_label_section 获取 adverse_reactions_table，并按表题确认试验。"
    "search_evidence 只从 PubMed 块抽取结构化记录，试验和说明书数据需调用各自专用工具。"
    "程序负责抽取发生率，结论中说明已查的来源、各来源的口径和仍需补充的证据。"
)
WORKER_COMMON = (
    "严格只执行当前 subtask 数据块确定的工作范围和已分配工具，不代做或报告其他并行子任务负责的来源缺失。"
    "按用户的原始请求确定本子任务的精确参数和展示要求。"
    "工具调用结束后直接给出结论正文，保留 Reporter 需要的数字、截断状态、错误和引用。"
    "对已经确定的事实使用明确的引用格式，例如 PMID 123、NCT 编号、citation_id 或说明书 set_id。"
    + DATA_INSTRUCTIONS
)
REPORTER_PROMPT = (
    "你是 PharmaFlow Reporter。合并所有 worker_results 的已核实结论回答用户问题。"
    "遵守用户指定的语言、顺序、字段、数量和格式，保留结论里的数值和实际出处。"
    "只用已核实的出处支持结论；若某项结果已由其中一个子任务取得，直接采用该结果，不重复另一子任务因工具分工产生的未取得提示。"
    "章节摘录标记 truncated 为 true 时如实说明已截断，禁止断言截断处之后或未查询章节的内容。"
    "缺结果时说明缺什么，工具出错时说明原始问题。"
    "可根据格式直接判断输入无效时，明确指出错误和要求的格式。NCT 号由 NCT 加 8 位数字组成。"
    "用户指定条目数时，只列请求的条目。总命中数和实际返回数各写一行，例如“本次返回 N 条”。"
    "用户要求每条输入只列一行时，把标识和结果或解析错误写在同一行。"
    "输入标识在整份答复中只出现一次，包括无效输入。逐行结果写完即结束。"
    "禁止在答复中提及 react_summary、history_summary、worker_results、ae_comparison 或“本子任务”等内部字段与分工术语。"
)
AE_REPORTER_PROMPT = (
    "程序会附上不良事件对比表和核查结果。"
    "ae_comparison.records 是程序从原始工具结果核实后的权威记录："
    "所有发生率、分子/分母及来源有无数据均以 ae_comparison.records 为准；"
    "若 worker_results 文字与 ae_comparison.records 冲突（例如 worker 漏报某来源事件，但 ae_comparison.records 中已存在该来源记录），"
    "必须采信 ae_comparison.records，严禁宣称该来源未报告或无匹配。"
    "禁止根据百分比与样本量自行反推或估算原文未给出的分子人数。"
    "正文说明哪些数据可以比较、哪些差异来自口径、还缺什么证据，以及冲突可能的原因。"
    "仅对 gaps 中的项目报告同口径证据缺口。incomplete_trial_tables 表示登记表截断，覆盖仍待核实。"
    "正文用简短段落聚焦本轮查询指标。所有表格和逐行数据由程序附加。"
    "发生率以核查记录为准，每个数字都附上出处。按事件术语分开说明，各行患者可能重叠。"
    "跨试验并列说明各自结果和口径，不推断药物间的相对风险。"
    "仅当严重程度、归因和分母定义确实相同时才称“口径一致”；"
    "若定义不同（如登记表“非严重”与说明书“任意级别”）但数值接近，应表述为“数值接近但归类口径不同”。"
)


def _lit_replays(tools: dict[str, BaseTool]) -> bool:
    return any(
        tool.metadata is not None and tool.metadata.get(MCP_LIT_MODE) == "replay"
        for tool in tools.values()
    )


def worker_system_prompt(
    kind: TaskKind,
    tools: dict[str, BaseTool],
    *,
    adverse_events: bool = False,
    skill_instructions: str | None = None,
) -> str:
    prompt = (
        WORKER_PROMPTS[kind]
        if skill_instructions is None
        else WORKER_CORE_PROMPTS[kind]
    )
    if kind == "lit" and adverse_events:
        if skill_instructions is None:
            prompt += AE_LIT_PROMPT
        prompt += AE_REPLAY_GUIDANCE if _lit_replays(tools) else AE_LIVE_GUIDANCE
    prompt += WORKER_COMMON
    if skill_instructions is not None:
        prompt += f"\n\n{skill_instructions}"
    return prompt


def reporter_system_prompt(*, adverse_events: bool = False) -> str:
    return (
        REPORTER_PROMPT
        + (AE_REPORTER_PROMPT if adverse_events else "")
        + DATA_INSTRUCTIONS
    )


type ToolCatalog = dict[TaskKind, dict[str, BaseTool]]


def tool_catalog(tools: list[BaseTool]) -> ToolCatalog:
    catalog: ToolCatalog = {"lit": {}, "mol": {}}
    for tool in tools:
        if tool.name == RUN_PYTHON:
            catalog["mol"][tool.name] = tool
            continue
        server = None if tool.metadata is None else tool.metadata.get(MCP_SERVER)
        if server == "lit":
            catalog["lit"][tool.name] = tool
        elif server == "chem":
            catalog["mol"][tool.name] = tool
        else:
            raise ValueError(f"工具 {tool.name!r} 缺少 lit-mcp 或 chem-mcp 来源。")
    return catalog


def planner_system_prompt(catalog: ToolCatalog) -> str:
    guidance = AE_REPLAY_GUIDANCE if _lit_replays(catalog["lit"]) else AE_LIVE_GUIDANCE
    prompt = f"{PLANNER_PROMPT}\n\n{guidance}"
    return f"{prompt}\n\n" + data_block(
        "available_tools",
        {kind: list(available) for kind, available in catalog.items()},
    )


def _current_turn(
    messages: list[ChatMessage],
) -> tuple[list[ChatMessage], HumanMessage, list[ChatMessage]]:
    for index in range(len(messages) - 1, -1, -1):
        message = messages[index]
        if isinstance(message, HumanMessage):
            return messages[:index], message, messages[index + 1 :]
    raise ValueError("多智能体当前轮次缺少用户消息。")


def _history_for_workers(
    history: list[ChatMessage], summary: HistorySummary | None
) -> DialogueHistory:
    return {"summary": summary, "messages": retained_messages(history, summary)}


def _feedback_message(feedback: list[CriticIssue]) -> HumanMessage | None:
    if not feedback:
        return None
    parts = ["根据 Critic 的反馈修订本轮子任务结论，继续遵守本轮原始请求。"]
    if any(issue.kind == "missing_result" for issue in feedback):
        parts.append(
            "补充缺失的结论；若已有足够工具结果，直接输出完整结论正文，不再重复调用工具。"
        )
    if any(issue.kind == "unverified_ids" for issue in feedback):
        parts.append("核实或删除下列未在工具结果中出现的 ID。")
    entries: list[JsonValue] = []
    ae_feedback = False
    for issue in feedback:
        entry: dict[str, JsonValue] = {"subtask_id": issue.subtask_id, "ids": issue.ids}
        if issue.request is not None:
            entry.update(kind=issue.kind, request=issue.request.model_dump(mode="json"))
            ae_feedback = True
        entries.append(entry)
    if ae_feedback:
        parts.append("按下列缺口补充检索，报告找到或仍缺失的来源。")
    if any(issue.kind == "trial_table_truncated" for issue in feedback):
        parts.append(
            "对每条 trial_table_truncated 调用 get_trial_adverse_events，"
            "使用 request 中给出的 nct_id、term 和 category。"
        )
    parts.append(data_block("critic_feedback", entries))
    return HumanMessage(content="\n\n".join(parts))


def _build_worker(
    kind: TaskKind,
    model: BaseChatModel,
    available: dict[str, BaseTool],
    settings: GraphSettings,
    summary_model: BaseChatModel | None,
    extraction_model: BaseChatModel,
    skills: SkillRegistry | None,
) -> CompiledStateGraph:
    scoped = skill_scope(skills, WORKER_SKILLS[kind], settings.skills_mode)

    def task_tools(task: Subtask) -> list[BaseTool]:
        return [*(available[name] for name in task.tools), *scoped.tools]

    async def react(state: WorkerState, config: RunnableConfig) -> dict:
        task = state["subtask"]
        tools = task_tools(task)
        model_with_tools = model.bind_tools(tools) if tools else model
        query = state.get("ae_query")
        system = "\n\n".join(
            (
                worker_system_prompt(
                    kind,
                    available,
                    adverse_events=query is not None,
                    skill_instructions=scoped.instructions,
                ),
                data_block("subtask", task.model_dump(mode="json")),
            )
        )
        if kind == "lit" and query is not None:
            system += "\n\n" + data_block("ae_query", query.model_dump(mode="json"))
            system += "\n\n" + data_block(
                "known_trials",
                [
                    {
                        "drug": trial.drug,
                        "trial_name": trial.name,
                        "trial_id": trial.nct_id,
                    }
                    for trial in trials_for(query.drugs, query)
                ],
            )
        recalled = state.get("recalled_template")
        if recalled is not None:
            if kind == "lit":
                system += "\n\n" + TEMPLATE_GUIDANCE
            system += "\n\n" + data_block(
                "recalled_template", recalled.model_dump(mode="json")
            )
        feedback = _feedback_message(state["feedback"])

        def render(
            recent: list[ChatMessage], summary: HistorySummary | None
        ) -> list[BaseMessage]:
            question = recent[0]
            assert isinstance(question, HumanMessage)
            messages = render_prompt(
                system,
                state["history"],
                question,
                recent[1:],
                trim=settings.trim_tool_fields,
                branch_summary=summary,
            )
            if feedback is not None:
                messages.append(feedback)
            return messages

        prepared = await prepare_input(
            state["worker_messages"],
            state["worker_summary"],
            render,
            config=config,
            role="worker",
            tool_schemas=[convert_to_openai_tool(tool) for tool in tools],
            summary_model=summary_model,
            trim=settings.trim_tool_fields,
        )
        reply = await model_with_tools.ainvoke(prepared.messages, prepared.config)
        steps = state["worker_steps"] + 1
        updates = {
            "worker_messages": react_reply(reply, steps, state["worker_max_steps"]),
            "worker_steps": steps,
            "worker_summary": prepared.summary,
        }
        if kind == "mol" and (
            steps >= state["worker_max_steps"] or not requests_tools(reply)
        ):
            updates["approval_proposal"] = prepare_approval(
                state["worker_messages"], reply.text, recalled
            )
        return updates

    async def tools(state: WorkerState, config: RunnableConfig) -> dict:
        node = ToolNode(task_tools(state["subtask"]))
        updates = await execute_tools(
            node, {"messages": state["worker_messages"]}, config
        )
        assert isinstance(updates, dict)
        return {"worker_messages": updates["messages"]}

    def route(
        state: WorkerState,
    ) -> Literal["tools", "extract", "approve_analogs", "finalize"]:
        if state["worker_steps"] < state["worker_max_steps"] and requests_tools(
            state["worker_messages"][-1]
        ):
            return "tools"
        if kind == "lit" and state.get("ae_query") is not None:
            return "extract"
        if kind == "mol" and state["approval_proposal"] is not None:
            return "approve_analogs"
        return "finalize"

    async def extract(
        state: WorkerState, config: RunnableConfig
    ) -> dict[str, EvidenceBatch]:
        query = state["ae_query"]
        assert query is not None
        batch = await extract_batch(
            state["worker_messages"],
            state["extraction"],
            query,
            extraction_model,
            config,
        )
        return {"extraction": batch}

    def approve_analogs(state: WorkerState) -> dict[str, ApprovalDecision]:
        proposal = state["approval_proposal"]
        assert proposal is not None
        # Consume each invalid reply at its own interrupt index so a later reply can resume.
        while True:
            raw = interrupt(proposal.model_dump(mode="json"))
            try:
                return {"approval_decision": ApprovalDecision.model_validate(raw)}
            except ValidationError as exc:
                proposal = proposal.model_copy(update={"validation_error": str(exc)})

    async def recompute_approved(
        state: WorkerState, config: RunnableConfig
    ) -> dict[str, AnalogComparison]:
        proposal = state["approval_proposal"]
        assert proposal is not None
        return {
            "analog_comparison": await compare_approved(
                proposal,
                state["approval_decision"],
                state.get("recalled_template"),
                available,
                config,
            )
        }

    def finalize(state: WorkerState) -> dict[str, WorkerResult]:
        messages = state["worker_messages"]
        last = messages[-1]
        conclusion = (
            last.text if isinstance(last, AIMessage) and last.text.strip() else None
        )
        comparison = state.get("analog_comparison")
        template = None
        if comparison is not None:
            note = "已按人工确认的 SMILES 重算分子性质并完成类药性筛选。"
            conclusion = note if conclusion is None else f"{conclusion}\n\n{note}"
            template = state["approval_decision"].template
        return {
            "result": WorkerResult(
                subtask_id=state["subtask"].id,
                conclusion=conclusion,
                cited_ids=[] if conclusion is None else sorted(cited_ids(conclusion)),
                observed_ids=sorted(observed_ids(messages)),
                messages=messages,
                summary=state["worker_summary"],
                extraction=state["extraction"]
                if kind == "lit" and state.get("ae_query") is not None
                else None,
                analog_comparison=comparison,
                confirmed_template=template,
            )
        }

    graph = StateGraph(WorkerState, input_schema=WorkerInput)
    graph.add_node("react", react)
    graph.add_node("tools", tools)
    graph.add_node("finalize", finalize)
    graph.add_edge(START, "react")
    routes = ["tools", "finalize"]
    if kind == "lit":
        graph.add_node("extract", extract)
        graph.add_edge("extract", "finalize")
        routes.append("extract")
    else:
        graph.add_node("approve_analogs", approve_analogs)
        graph.add_node("recompute_approved", recompute_approved)
        graph.add_edge("approve_analogs", "recompute_approved")
        graph.add_edge("recompute_approved", "finalize")
        routes.append("approve_analogs")
    graph.add_conditional_edges("react", route, routes)
    graph.add_edge("tools", "react")
    graph.add_edge("finalize", END)
    return graph.compile(name=f"{WORKER_NODES[kind]}ReAct")


def _check_results(state: MultiState) -> list[CriticIssue]:
    results = results_by_task(state)
    verified = {
        identifier for result in results.values() for identifier in result.observed_ids
    }
    issues = []
    for task in state["tasks"]:
        result = results.get(task.id)
        if result is None or result.conclusion is None:
            issues.append(
                CriticIssue(
                    subtask_id=task.id, kind="missing_result", ids=[], request=None
                )
            )
        else:
            invalid = sorted(set(result.cited_ids) - verified)
            if invalid:
                issues.append(
                    CriticIssue(
                        subtask_id=task.id,
                        kind="unverified_ids",
                        ids=invalid,
                        request=None,
                    )
                )
    return issues


def _evidence_batches(state: MultiState) -> Iterator[EvidenceBatch]:
    for result in state["evidence_results"]:
        batch = result.extraction
        assert batch is not None
        yield batch
    joined = state.get("ae_joined_extraction")
    if joined is not None:
        yield joined


def _dispatch(state: MultiState, selected: list[Subtask]) -> list[Send]:
    earlier, question, seeded = _current_turn(state["messages"])
    history = _history_for_workers(earlier, state["summary"])
    prior_results = results_by_task(state)
    branches = []
    for task in selected:
        prior = prior_results.get(task.id)
        messages = [question, *seeded] if task.kind == "mol" else [question]
        payload: WorkerInput = {
            "subtask": task,
            "history": history,
            "feedback": [
                issue for issue in state["issues"] if issue.subtask_id == task.id
            ],
            "attempt": state["critique_passes"],
            "worker_messages": messages if prior is None else prior.messages,
            "worker_summary": None if prior is None else prior.summary,
            "worker_steps": 0,
            "worker_max_steps": state["max_steps"],
            "ae_query": state.get("ae_query"),
            "extraction": None if prior is None else prior.extraction,
            "recalled_template": state.get("recalled_template"),
        }
        branches.append(Send(WORKER_NODES[task.kind], payload))
    return branches


def _after_plan(state: MultiState) -> list[Send] | Literal["Reporter"]:
    return _dispatch(state, state["tasks"]) if state["tasks"] else REPORTER


def _after_worker(state: MultiState) -> Literal["Critic", "ReviewAEEvidence"]:
    return CRITIC if state.get("ae_query") is None else REVIEW_AE


def _after_critic(state: MultiState) -> list[Send] | Literal["Reporter"]:
    if not state["issues"] or state["critique_passes"] > MAX_CRITIC_RETURNS:
        return REPORTER
    retry = {issue.subtask_id for issue in state["issues"]}
    return _dispatch(state, [task for task in state["tasks"] if task.id in retry])


def issue_details(issues: list[CriticIssue]) -> list[str]:
    details = []
    for issue in issues:
        match issue.kind:
            case "missing_result":
                details.append(f"{issue.subtask_id} 缺少结论")
            case "unverified_ids":
                details.append(
                    f"{issue.subtask_id} 的引用未出现在工具结果中（{'、'.join(issue.ids)}）"
                )
            case "trial_table_truncated":
                assert issue.request is not None
                details.append(
                    f"{issue.request.nct_id} 的 {issue.request.term} 登记表覆盖待核实"
                )
            case "missing_evidence" | "unexplained_conflict":
                assert issue.request is not None
                term = "汇总" if issue.request.term is None else issue.request.term
                reason = (
                    "证据缺失"
                    if issue.kind == "missing_evidence"
                    else "来源间区间冲突待核查"
                )
                details.append(f"{issue.request.drug} {term} {reason}")
    return details


def _worker_recursion_limit(state: WorkerInput) -> int:
    limit = react_recursion_limit(state["worker_max_steps"])
    if state["subtask"].kind == "mol":
        return limit + 2
    if state.get("ae_query") is not None:
        return limit + 1
    return limit


def build_multi_graph(
    model: BaseChatModel,
    tools: list[BaseTool],
    checkpointer: BaseCheckpointSaver,
    settings: GraphSettings,
    summary_model: BaseChatModel | None,
    extraction_model: BaseChatModel | None,
    *,
    skills: SkillRegistry | None = None,
    store: BaseStore | None = None,
) -> CompiledStateGraph:
    assert extraction_model is not None
    catalog = tool_catalog(tools)
    tool_names = {kind: set(available) for kind, available in catalog.items()}
    lit_replays = _lit_replays(catalog["lit"])
    supplement_tools = [
        name
        for name in catalog["lit"]
        if not lit_replays or name not in {"search_pubmed", "search_trials"}
    ]
    schema = convert_to_openai_tool(Plan)
    structured = model.with_structured_output(
        schema, method="function_calling", include_raw=True
    )
    plan_system = planner_system_prompt(catalog)

    async def planner(state: MultiState, config: RunnableConfig) -> dict:
        earlier, question, seeded = _current_turn(state["messages"])
        assert question.id is not None
        user_id = template_user_id(config)
        recalled = await recall_template(store, user_id, state["messages"])
        system = plan_system
        if recalled is not None:
            system += "\n\n" + data_block(
                "recalled_template", recalled.model_dump(mode="json")
            )
        if seeded:
            system += (
                "\n\n以下分子工具调用已在本轮执行。安排 mol 子任务沿用已取得的结果，"
                "根据工具错误修正脚本，请勿重新执行已完成的准备步骤。\n"
                + data_block(
                    "seeded_tool_messages",
                    [
                        message_data(message, trim=settings.trim_tool_fields)
                        for message in seeded
                    ],
                )
            )

        def render(
            history: list[ChatMessage], summary: HistorySummary | None
        ) -> list[BaseMessage]:
            return render_prompt(
                system,
                {"summary": summary, "messages": history},
                question,
                trim=settings.trim_tool_fields,
            )

        prepared = await prepare_input(
            earlier,
            state.get("summary"),
            render,
            config=config,
            role="planner",
            tool_schemas=[schema],
            summary_model=summary_model,
            trim=settings.trim_tool_fields,
        )
        output = await structured.ainvoke(prepared.messages, prepared.config)
        if output["parsing_error"] is not None:
            raise ValueError(
                f"Planner 输出无效：{output['raw']!r}；{output['parsing_error']}"
            ) from output["parsing_error"]
        try:
            plan = Plan.model_validate(
                output["parsed"], context={"tool_names": tool_names}
            )
        except ValidationError as exc:
            raise ValueError(f"Planner 输出无效：{output['raw']!r}；{exc}") from exc
        return {
            "tasks": plan.tasks,
            "step_count": Overwrite(0),
            "evidence_results": Overwrite([]),
            "molecule_results": Overwrite([]),
            "turn_id": question.id,
            "summary": prepared.summary,
            "issues": [],
            "critique_passes": 0,
            "reporter_unverified_ids": [],
            "ae_query": plan.ae_query,
            "ae_comparison": None,
            "ae_requested": [],
            "ae_joined_extraction": None,
            "recalled_template": recalled,
            "template_user_id": user_id,
        }

    def worker_node(kind: TaskKind, result_field: str):
        subgraph = _build_worker(
            kind,
            model,
            catalog[kind],
            settings,
            summary_model,
            extraction_model,
            skills,
        )

        async def run_worker(state: WorkerInput, config: RunnableConfig) -> dict:
            output = await subgraph.ainvoke(
                state,
                {
                    **config,
                    "recursion_limit": _worker_recursion_limit(state),
                    "metadata": {
                        **config.get("metadata", {}),
                        "subtask_id": state["subtask"].id,
                        "subtask_attempt": state["attempt"],
                    },
                },
            )
            return {
                result_field: [output["result"]],
                "step_count": output["worker_steps"],
            }

        return run_worker

    def critic(state: MultiState) -> dict:
        issues = _check_results(state)
        passes = state["critique_passes"] + 1
        updates = {"issues": issues, "critique_passes": passes}
        query = state.get("ae_query")
        if query is None:
            return updates

        batches = list(_evidence_batches(state))
        comparison = assess(
            query,
            (record for batch in batches for record in batch.records),
            trial_table_coverage=(
                table for batch in batches for table in batch.trial_table_coverage
            ),
        )
        updates["ae_comparison"] = comparison
        if passes > MAX_CRITIC_RETURNS:
            return updates

        requested = state["ae_requested"]
        pending = list(supplementary_requests(comparison, set(requested)))
        if not pending:
            return updates
        issues.extend(
            CriticIssue(
                subtask_id=AE_SUPPLEMENT_ID,
                kind=kind,
                ids=[] if kind == "trial_table_truncated" else request.evidence_ids,
                request=request,
            )
            for kind, request in pending
        )
        updates["ae_requested"] = [*requested, *(request.key for _, request in pending)]
        if not any(task.id == AE_SUPPLEMENT_ID for task in state["tasks"]):
            updates["tasks"] = [
                *state["tasks"],
                Subtask(
                    id=AE_SUPPLEMENT_ID,
                    kind="lit",
                    goal=AE_SUPPLEMENT_GOAL,
                    tools=supplement_tools,
                ),
            ]
        return updates

    async def review_ae(state: MultiState, config: RunnableConfig) -> dict:
        query = state["ae_query"]
        assert query is not None
        results = state["evidence_results"]
        if len(results) < 2:
            return critic(state)

        all_messages = [message for result in results for message in result.messages]
        dynamic_trials = discover_trials(all_messages, query)
        documents = merge_pubmed_chunks(
            chunk for result in results for chunk in pubmed_chunks(result.messages)
        )
        seen = {
            digest for batch in _evidence_batches(state) for digest in batch.documents
        }
        added = await extract_pubmed_documents(
            documents,
            query,
            extraction_model,
            config,
            seen=seen,
            dynamic_trials=dynamic_trials,
        )
        existing = unique_evidence(
            record for batch in _evidence_batches(state) for record in batch.records
        )
        enriched = enrich_records(existing, dynamic_trials)
        if len(added.documents) == len(seen) and not enriched:
            return critic(state)

        previous = state.get("ae_joined_extraction")
        records = [*added.records, *enriched]
        discarded = list(added.discarded)
        if previous is not None:
            records = [*previous.records, *records]
            discarded = [*previous.discarded, *discarded]
        joined = EvidenceBatch(
            records=unique_evidence(records),
            discarded=discarded,
            documents=added.documents,
        )
        return {
            "ae_joined_extraction": joined,
            **critic({**state, "ae_joined_extraction": joined}),
        }

    async def reporter(state: MultiState, config: RunnableConfig) -> dict:
        results = ordered_results(state)
        comparisons = [
            result.analog_comparison
            for result in results
            if result.analog_comparison is not None
        ]
        reports = []
        for result in results:
            report = result.model_dump(
                mode="json",
                include={"subtask_id", "conclusion", "cited_ids", "observed_ids"},
            )
            if not settings.structured_worker_results:
                report["messages"] = [
                    message_data(message, trim=settings.trim_tool_fields)
                    for message in without_skill_calls(result.messages)
                ]
            reports.append(report)
        adverse_events = state.get("ae_query") is not None
        prompt = [
            reporter_system_prompt(adverse_events=adverse_events),
            data_block("worker_results", reports),
            data_block(
                "critic_issues",
                [issue.model_dump(mode="json") for issue in state["issues"]],
            ),
        ]
        comparison = None
        if adverse_events:
            comparison = state["ae_comparison"]
            assert comparison is not None
            prompt.append(data_block("ae_comparison", comparison_data(comparison)))
        if comparisons:
            prompt.append(
                "仅依据 worker_results 中实际枚举的候选及 analog_comparisons 中人工批准后重算的描述符、"
                "筛选阈值和 Lipinski/PAINS 结果说明性质变化与取舍；edited 为 true 时明确说明为人工编辑后批准。"
                "禁止编造未枚举出的结构或数值，禁止将计算描述符外推为水溶性、渗透性、代谢稳定性、靶点活性、疗效或安全性。"
                "程序会在末尾附上精确的分子性质对比表。"
            )
            prompt.append(
                data_block(
                    "analog_comparisons",
                    [item.model_dump(mode="json") for item in comparisons],
                )
            )
        earlier, question, _ = _current_turn(state["messages"])
        inputs = render_prompt(
            "\n\n".join(prompt),
            _history_for_workers(earlier, state["summary"]),
            question,
            trim=settings.trim_tool_fields,
        )
        reply = await model.ainvoke(inputs, model_config(config, inputs, "reporter"))
        verified = {
            identifier for result in results for identifier in result.observed_ids
        }
        if comparison is not None:
            verified.update(
                record.trial_id
                for record in comparison.records
                if record.trial_id is not None
            )
        for message in state["messages"]:
            if isinstance(message, HumanMessage):
                verified.update(cited_ids(message.text))
        unverified = sorted(cited_ids(reply.text) - verified)
        sections = [reply.text]
        sections.extend(render_analog_comparison(item) for item in comparisons)
        if comparison is not None:
            discarded = (
                item for batch in _evidence_batches(state) for item in batch.discarded
            )
            sections.extend(render_ae_report(comparison, discarded))
        if state["issues"]:
            sections.append(
                "仍未通过核查的子任务："
                + "；".join(issue_details(state["issues"]))
                + "。"
            )
        if unverified:
            sections.append("以下引用未核验：" + "、".join(unverified) + "。")
        answer = reply.model_copy(update={"content": "\n\n".join(sections)})
        user_id = state.get("template_user_id")
        if store is not None and user_id is not None:
            for result in results:
                template = result.confirmed_template
                if template is not None:
                    await store.aput(
                        (user_id, "templates"),
                        template.target,
                        template.model_dump(mode="json"),
                    )
        return {"messages": [answer], "reporter_unverified_ids": unverified}

    graph = StateGraph(MultiState)
    graph.add_node(PLANNER, planner)
    graph.add_node(
        LIT_RESEARCHER, worker_node("lit", "evidence_results"), input_schema=WorkerInput
    )
    graph.add_node(
        MOL_ANALYST, worker_node("mol", "molecule_results"), input_schema=WorkerInput
    )
    graph.add_node(CRITIC, critic)
    graph.add_node(REVIEW_AE, review_ae)
    graph.add_node(REPORTER, reporter)
    graph.add_edge(START, PLANNER)
    graph.add_conditional_edges(
        PLANNER, _after_plan, [LIT_RESEARCHER, MOL_ANALYST, REPORTER]
    )
    graph.add_conditional_edges(LIT_RESEARCHER, _after_worker, [CRITIC, REVIEW_AE])
    graph.add_conditional_edges(MOL_ANALYST, _after_worker, [CRITIC, REVIEW_AE])
    graph.add_conditional_edges(
        CRITIC, _after_critic, [LIT_RESEARCHER, MOL_ANALYST, REPORTER]
    )
    graph.add_conditional_edges(
        REVIEW_AE, _after_critic, [LIT_RESEARCHER, MOL_ANALYST, REPORTER]
    )
    graph.add_edge(REPORTER, END)
    return graph.compile(checkpointer=checkpointer, store=store, name=MULTI_GRAPH_NAME)
