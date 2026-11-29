"""Run persistent PharmaFlow chat with `uv run python -m agent.cli`."""

import argparse
import asyncio
from uuid import uuid4

from .config import AgentSettings, load_environment

APPROVAL_PENDING = "会话正在等待分子改造审批。请在 Web 界面打开该会话并提交审批。"


async def chat(settings: AgentSettings, thread_id: str, max_steps: int) -> None:
    # LangGraph reads LANGGRAPH_STRICT_MSGPACK at import time.
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
    from langchain_core.runnables import RunnableConfig

    from sandbox.tool import create_run_python_tool

    from .graph import (
        STEP_LIMIT_MESSAGE,
        build_graph,
        resume_config,
        turn_recursion_limit,
    )
    from .llm import create_extraction_llm, create_llm, create_summary_llm
    from .mcp_client import lit_env_from_process, open_mcp_tools
    from .persistence import open_connection_pool, setup_checkpointer, setup_store
    from .skills import load_skills
    from .state import TurnInput

    def print_reply(state: TurnInput) -> bool:
        if "__interrupt__" in state:
            print(APPROVAL_PENDING)
            return False
        last_message = state["messages"][-1]
        if isinstance(last_message, ToolMessage):
            print(f"PharmaFlow> {STEP_LIMIT_MESSAGE}")
        else:
            assert isinstance(last_message, AIMessage)
            print(f"PharmaFlow> {last_message.text}")
        return True

    skills = load_skills()
    model = create_llm(settings.llm)
    thread_config: RunnableConfig = {
        "configurable": {"thread_id": thread_id, "user_id": "default"}
    }
    async with open_connection_pool(settings.database_url.get_secret_value()) as pool:
        checkpointer = await setup_checkpointer(pool)
        store = await setup_store(pool)
        async with open_mcp_tools(lit_env=lit_env_from_process()) as tools:
            graph = build_graph(
                model,
                [*tools, create_run_python_tool()],
                checkpointer,
                settings=settings.graph,
                summary_model=create_summary_llm(settings),
                extraction_model=create_extraction_llm(settings),
                skills=skills,
                store=store,
            )
            config: RunnableConfig = {
                **thread_config,
                "recursion_limit": turn_recursion_limit(graph, max_steps),
            }
            print(f"会话 ID：{thread_id}。下次可通过 --thread-id 续聊。")
            snapshot = await graph.aget_state(thread_config)
            if snapshot.interrupts:
                print(APPROVAL_PENDING)
                return
            if snapshot.next:
                print("正在从检查点恢复上一轮对话。")
                state = await graph.ainvoke(
                    None, await resume_config(graph, thread_config, snapshot)
                )
                if not print_reply(state):
                    return

            while True:
                try:
                    question = (await asyncio.to_thread(input, "你> ")).strip()
                except EOFError:
                    return
                if not question:
                    continue
                turn: TurnInput = {
                    "messages": [HumanMessage(content=question)],
                    "step_count": 0,
                    "max_steps": max_steps,
                }
                state = await graph.ainvoke(turn, config)
                if not print_reply(state):
                    return


def main() -> None:
    parser = argparse.ArgumentParser(description="PharmaFlow 交互式会话")
    parser.add_argument("--thread-id", help="要继续的会话 ID")
    parser.add_argument(
        "--max-steps",
        type=int,
        default=10,
        help="单 Agent 或每个 worker 的 ReAct 模型调用上限",
    )
    args = parser.parse_args()
    if args.max_steps < 1:
        parser.error("--max-steps 必须大于 0")

    load_environment()
    thread_id = args.thread_id if args.thread_id is not None else str(uuid4())
    asyncio.run(chat(AgentSettings.from_env(), thread_id, args.max_steps))


if __name__ == "__main__":
    main()
