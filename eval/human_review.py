"""Export six blinded cases and import their human evaluations."""

import argparse
import asyncio
from pathlib import Path
from random import Random
from typing import TYPE_CHECKING, Self
from uuid import UUID

import yaml
from psycopg import AsyncConnection
from psycopg.rows import DictRow
from pydantic import Field, JsonValue, StrictBool, model_validator

from agent.config import DatabaseSettings, load_environment
from mcp_servers.lit.models import NonBlank

from .cases import CaseModel, JudgeRubric, Name

if TYPE_CHECKING:
    from langgraph.checkpoint.base import BaseCheckpointSaver

SAMPLE_SIZE = 6
RANDOM_SEED = 12


class BlindReview(CaseModel):
    case_id: Name
    question: NonBlank
    answer: str
    rubric: JudgeRubric | None
    threshold: int | None = Field(ge=0, le=3)
    tool_evidence: dict[str, JsonValue]
    human_coverage: StrictBool | None = None
    human_grounded: StrictBool | None = None
    human_correct_scope: StrictBool | None = None
    human_passed: StrictBool | None = None
    notes: str | None = None


class CompletedReview(BlindReview):
    human_coverage: StrictBool
    human_grounded: StrictBool
    human_correct_scope: StrictBool
    human_passed: StrictBool


class ReviewSheet[ReviewT: BlindReview](CaseModel):
    run_id: UUID
    samples: list[ReviewT] = Field(min_length=SAMPLE_SIZE, max_length=SAMPLE_SIZE)

    @model_validator(mode="after")
    def check_ids(self) -> Self:
        if len({sample.case_id for sample in self.samples}) != len(self.samples):
            raise ValueError("人工复核表不能包含重复用例。")
        return self


async def _rated_cases(conn: AsyncConnection[DictRow], run_id: UUID) -> list[DictRow]:
    cursor = await conn.execute(
        """
        SELECT result.case_id, result.thread_id,
            run.config->'judge'->'rubrics'->result.case_id AS rubric,
            (run.config->'judge'->'thresholds'->>result.case_id)::int AS threshold
        FROM eval.results AS result JOIN eval.runs AS run USING (run_id)
        WHERE result.run_id = %s AND result.judge_score IS NOT NULL
        ORDER BY result.case_id
        """,
        (run_id,),
    )
    return await cursor.fetchall()


async def sample_reviews(
    rated: list[DictRow], checkpointer: "BaseCheckpointSaver", run_id: UUID
) -> ReviewSheet[BlindReview]:
    from langchain_core.messages import AIMessage, HumanMessage
    from langgraph.graph import END, START, StateGraph

    from agent.graph import requests_tools
    from agent.skills import SKILL_TOOL_NAMES
    from agent.state import MultiState, ordered_results

    from .scoring import multi_score_messages, observed_calls

    if len(rated) < SAMPLE_SIZE:
        raise ValueError(
            f"运行 {run_id} 只有 {len(rated)} 条已评分用例，人工复核需要 {SAMPLE_SIZE} 条。"
        )

    # Compile the state schema to register the same message and channel types
    # for strict checkpoint deserialization without initializing any models.
    reader = (
        StateGraph(MultiState).add_edge(START, END).compile(checkpointer=checkpointer)
    )
    samples: list[BlindReview] = []
    for row in Random(RANDOM_SEED).sample(rated, SAMPLE_SIZE):
        snapshot = await reader.aget_state(
            {"configurable": {"thread_id": str(row["thread_id"])}}
        )
        state = snapshot.values
        if "messages" not in state:
            raise ValueError(f"用例 {row['case_id']} 的检查点缺少消息。")
        messages = state["messages"]
        answer = messages[-1]
        if not isinstance(answer, AIMessage) or requests_tools(answer):
            raise ValueError(f"用例 {row['case_id']} 的检查点缺少最终回答。")
        question = next(
            message
            for message in reversed(messages)
            if isinstance(message, HumanMessage)
        )
        timeline = (
            multi_score_messages(state)
            if "turn_id" in state
            else messages[messages.index(question) + 1 :]
        )
        evidence: dict[str, JsonValue] = {
            "calls": [
                {"tool": call.name, "result": call.evidence}
                for call in observed_calls(timeline)
                if call.name not in SKILL_TOOL_NAMES
                and call.result is not None
                and call.result.status == "success"
            ]
        }
        if "turn_id" in state:
            comparison = state["ae_comparison"]
            if comparison is not None:
                evidence["ae_comparison"] = comparison.model_dump(mode="json")
            for result in ordered_results(state):
                if result.analog_comparison is not None:
                    evidence["analog_comparison"] = result.analog_comparison.model_dump(
                        mode="json"
                    )
        samples.append(
            BlindReview(
                case_id=row["case_id"],
                question=question.text,
                answer=answer.text,
                rubric=row["rubric"],
                threshold=row["threshold"],
                tool_evidence=evidence,
            )
        )
    return ReviewSheet[BlindReview](run_id=run_id, samples=samples)


def load_reviews(path: Path) -> ReviewSheet[CompletedReview]:
    return ReviewSheet[CompletedReview].model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )


async def save_reviews(
    conn: AsyncConnection[DictRow], reviews: ReviewSheet[CompletedReview]
) -> None:
    async with conn.transaction(), conn.cursor() as cursor:
        rated = {row["case_id"] for row in await _rated_cases(conn, reviews.run_id)}
        missing = sorted({sample.case_id for sample in reviews.samples} - rated)
        if missing:
            raise ValueError(
                f"运行 {reviews.run_id} 的用例缺少 Judge 评分：{', '.join(missing)}。"
            )
        await cursor.executemany(
            """
            INSERT INTO eval.human_reviews AS review (
                run_id, case_id, human_coverage, human_grounded, human_correct_scope, human_passed, notes
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (run_id, case_id) DO UPDATE SET
                human_coverage = EXCLUDED.human_coverage,
                human_grounded = EXCLUDED.human_grounded,
                human_correct_scope = EXCLUDED.human_correct_scope,
                human_passed = EXCLUDED.human_passed,
                notes = EXCLUDED.notes,
                reviewed_at = clock_timestamp()
            WHERE (review.human_coverage, review.human_grounded,
                   review.human_correct_scope, review.human_passed, review.notes)
                IS DISTINCT FROM
                  (EXCLUDED.human_coverage, EXCLUDED.human_grounded,
                   EXCLUDED.human_correct_scope, EXCLUDED.human_passed, EXCLUDED.notes)
            """,
            [
                (
                    reviews.run_id,
                    sample.case_id,
                    sample.human_coverage,
                    sample.human_grounded,
                    sample.human_correct_scope,
                    sample.human_passed,
                    sample.notes,
                )
                for sample in sorted(reviews.samples, key=lambda row: row.case_id)
            ],
        )


async def export_reviews(run_id: UUID, output: Path) -> None:
    from agent.persistence import open_connection_pool, setup_checkpointer

    settings = DatabaseSettings.from_env()
    async with open_connection_pool(settings.database_url.get_secret_value()) as pool:
        checkpointer = await setup_checkpointer(pool)
        async with pool.connection() as conn:
            rated = await _rated_cases(conn, run_id)
        sheet = await sample_reviews(rated, checkpointer, run_id)
    output.write_text(
        yaml.safe_dump(
            sheet.model_dump(mode="json"), allow_unicode=True, sort_keys=False
        ),
        encoding="utf-8",
    )
    print(f"已导出 {SAMPLE_SIZE} 条盲评样本至 {output}")


async def import_reviews(path: Path) -> None:
    from agent.persistence import open_connection_pool

    reviews = load_reviews(path)
    settings = DatabaseSettings.from_env()
    async with (
        open_connection_pool(settings.database_url.get_secret_value()) as pool,
        pool.connection() as conn,
    ):
        await save_reviews(conn, reviews)
    print(f"已导入运行 {reviews.run_id} 的 {SAMPLE_SIZE} 条人工复核结果")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export")
    export.add_argument("--run-id", type=UUID, required=True)
    export.add_argument("--output", type=Path, required=True)
    import_command = commands.add_parser("import")
    import_command.add_argument("--input", type=Path, required=True)
    options = parser.parse_args()
    load_environment()
    try:
        if options.command == "export":
            asyncio.run(export_reviews(options.run_id, options.output))
        else:
            asyncio.run(import_reviews(options.input))
    except (ValueError, yaml.YAMLError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
