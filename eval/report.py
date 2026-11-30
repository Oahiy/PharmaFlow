"""Render stored evaluation runs as a Markdown comparison report."""

import argparse
import asyncio
import os
from collections.abc import Iterable, Sequence
from pathlib import Path
from uuid import UUID

from psycopg import AsyncConnection
from psycopg.rows import DictRow
from pydantic import BaseModel, ConfigDict, HttpUrl

from agent.config import DatabaseSettings, load_environment


def markdown_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> str:
    def line(cells: Sequence[object]) -> str:
        return (
            "| "
            + " | ".join(
                "NULL"
                if value is None
                else str(value).replace("|", r"\|").replace("\n", "<br>")
                for value in cells
            )
            + " |"
        )

    return "\n".join(
        [line(headers), line(["---"] * len(headers)), *(line(row) for row in rows)]
    )


def print_table(headers: Sequence[str], rows: Iterable[Sequence[object]]) -> None:
    print(markdown_table(headers, rows))


def print_summary(rows: list[DictRow]) -> None:
    if not rows:
        raise ValueError("没有找到评测运行。")
    print(f"运行状态 {'完整' if rows[0]['complete'] else '未完成'}")
    print_table(
        (
            "类别",
            "计划",
            "已入库",
            "可评分",
            "回放未命中",
            "缺 token",
            "工具选择",
            "参数合法",
            "任务成功",
            "平均输入 token",
            "平均耗时 (ms)",
        ),
        (
            (
                row["category"] if row["category"] is not None else "全部",
                row["planned_count"],
                row["stored_count"],
                row["scorable_count"],
                row["replay_miss_count"],
                row["missing_tokens_count"],
                *(
                    f"{row[key]:.1%}" if row[key] is not None else None
                    for key in ("tool_accuracy", "parameter_accuracy", "success_rate")
                ),
                *(
                    f"{row[key]:.1f}" if row[key] is not None else None
                    for key in ("average_input_tokens", "average_elapsed_ms")
                ),
            )
            for row in rows
        ),
    )


class TraceSettings(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True, validate_default=True)

    base_url: HttpUrl = "https://cloud.langfuse.com"
    project_url: HttpUrl | None = None

    @classmethod
    def from_env(cls) -> "TraceSettings":
        return cls.model_validate(
            {
                "base_url": os.getenv(
                    "LANGFUSE_BASE_URL", "https://cloud.langfuse.com"
                ),
                "project_url": os.getenv("LANGFUSE_PROJECT_URL") or None,
            }
        )

    def link(self, trace_id: str) -> str:
        if self.project_url is not None:
            url = f"{str(self.project_url).rstrip('/')}/traces/{trace_id}"
        else:
            url = f"{str(self.base_url).rstrip('/')}/trace/{trace_id}"
        return f"[{trace_id}]({url})"


async def read_report(
    conn: AsyncConnection[DictRow],
    *,
    cases_sha256: str,
    run_ids: Sequence[UUID] | None = None,
    retrieval_run_id: UUID | None = None,
) -> DictRow:
    from .retrieval.storage import read_summary as read_retrieval_summary

    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    cursor = await conn.execute(
        sql,
        {
            "cases_sha256": cases_sha256,
            "run_ids": None if run_ids is None else list(run_ids),
            "retrieval_run_id": retrieval_run_id,
        },
    )
    report = await cursor.fetchone()
    assert report is not None
    if run_ids is not None:
        missing = set(run_ids) - set(report["run_ids"])
        if missing:
            ids = ", ".join(sorted(map(str, missing)))
            raise ValueError(f"评测运行不存在、尚未完结或缺少配置名称：{ids}。")
    if not report["run_ids"]:
        raise ValueError(f"用例摘要 {cases_sha256} 下没有已完结的评测运行。")

    selected_retrieval = report["retrieval_run_id"]
    if retrieval_run_id is not None and selected_retrieval is None:
        raise ValueError(f"检索运行 {retrieval_run_id} 不存在或尚未完结。")
    report["retrieval"] = (
        []
        if selected_retrieval is None
        else await read_retrieval_summary(conn, selected_retrieval)
    )
    return report


METRICS = {
    "scorable_count": ("可评分数", "d"),
    "tool_accuracy": ("工具选择准确率", ".1%"),
    "parameter_accuracy": ("参数合法率", ".1%"),
    "skill_accuracy": ("技能选择准确率", ".1%"),
    "repair_rate": ("3 轮内自愈恢复率", ".1%"),
    "success_rate": ("任务成功率", ".1%"),
    "average_judge_score": ("平均 Judge 分数", ".2f"),
    "average_input_tokens": ("平均输入 token", ".1f"),
    "average_elapsed_ms": ("平均耗时 (ms)", ".1f"),
}
DELTAS = {
    "scorable_delta": "可评分数",
    "tool_delta": "工具选择 (pp)",
    "parameter_delta": "参数合法 (pp)",
    "skill_delta": "技能选择 (pp)",
    "repair_delta": "自愈恢复 (pp)",
    "success_delta": "任务成功 (pp)",
    "judge_delta": "Judge",
    "input_tokens_delta": "输入 token",
    "elapsed_ms_delta": "耗时 (ms)",
}


def _metric_cells(row: DictRow) -> tuple[str | None, ...]:
    return tuple(
        None if row[key] is None else format(row[key], spec)
        for key, (_, spec) in METRICS.items()
    )


def _delta_cells(row: DictRow) -> tuple[str | None, ...]:
    cells = []
    for key, label in DELTAS.items():
        value = row[key]
        if value is None:
            cells.append(None)
        elif label.endswith("(pp)"):
            cells.append(f"{value * 100:+.1f}")
        else:
            cells.append(f"{value:+g}" if key == "scorable_delta" else f"{value:+.2f}")
    return tuple(cells)


def render_report(report: DictRow, traces: TraceSettings) -> str:
    headers = tuple(label for label, _ in METRICS.values())
    retrieval_id = report["retrieval_run_id"]
    return (
        "\n\n".join(
            (
                "# PharmaFlow 评测报告",
                "## 实验运行",
                markdown_table(
                    ("配置", "标签", "Run ID", "开始时间", "用例 SHA-256"),
                    (
                        (
                            r["config_name"],
                            r["tag"],
                            r["run_id"],
                            r["started_at"],
                            r["cases_sha256"],
                        )
                        for r in report["runs"]
                    ),
                ),
                "## 配置汇总",
                (
                    "配置汇总、类别和失败分布均采用所选运行中每个配置最新一轮。"
                    "任务成功率和自愈恢复率排除回放未命中，"
                    "自愈恢复率仅纳入执行了预置失败脚本的用例。参数、技能、Judge 和 token 的缺失值跳过。"
                ),
                markdown_table(
                    ("配置", "运行数", *headers),
                    (
                        (r["config_name"], r["run_count"], *_metric_cells(r))
                        for r in report["configurations"]
                    ),
                ),
                "## 按类别分布",
                markdown_table(
                    ("配置", "类别", *headers),
                    (
                        (r["config_name"], r["category"], *_metric_cells(r))
                        for r in report["categories"]
                    ),
                ),
                "## 失败类型分布",
                markdown_table(
                    ("配置", "运行标签", "失败类型", "用例数"),
                    (
                        (r["config_name"], r["tag"], r["failure_type"], r["case_count"])
                        for r in report["failures"]
                    ),
                ),
                "## 同一配置相邻运行差值",
                "差值按所选运行的同配置时间序列计算，取当前轮减上一轮，pp 表示百分点。",
                markdown_table(
                    ("配置", "上次 Run ID", "当前 Run ID", *DELTAS.values()),
                    (
                        (
                            r["config_name"],
                            r["previous_run_id"],
                            r["run_id"],
                            *_delta_cells(r),
                        )
                        for r in report["changes"]
                    ),
                ),
                "## 回归用例",
                markdown_table(
                    (
                        "配置",
                        "上次 Run ID",
                        "当前 Run ID",
                        "用例",
                        "失败类型",
                        "上次 trace",
                        "当前 trace",
                    ),
                    (
                        (
                            r["config_name"],
                            r["previous_run_id"],
                            r["run_id"],
                            r["case_id"],
                            r["failure_type"],
                            traces.link(r["previous_trace_id"]),
                            traces.link(r["trace_id"]),
                        )
                        for r in report["regressions"]
                    ),
                ),
                "## 检索评测",
                "暂无已完结的检索评测。"
                if retrieval_id is None
                else f"检索 Run ID 为 {retrieval_id}。",
                markdown_table(
                    ("方法", "查询数", "Recall@8", "MRR"),
                    (
                        (
                            r["method"],
                            r["query_count"],
                            f"{r['recall_at_8']:.4f}",
                            f"{r['mrr']:.4f}",
                        )
                        for r in report["retrieval"]
                    ),
                ),
                "## Judge 与人工复核",
                "一致率按 Judge 和人工的通过结论计算。",
                markdown_table(
                    ("配置", "复核数", "一致数", "一致率"),
                    (
                        (
                            "全部" if r["config_name"] is None else r["config_name"],
                            r["reviewed_count"],
                            r["agreed_count"],
                            f"{r['agreement_rate']:.1%}"
                            if r["agreement_rate"] is not None
                            else None,
                        )
                        for r in report["human_agreement"]
                    ),
                ),
                markdown_table(
                    (
                        "配置",
                        "Run ID",
                        "用例",
                        "误判",
                        "Judge 分数",
                        "人工覆盖",
                        "人工有据",
                        "人工口径",
                        "备注",
                        "trace",
                    ),
                    (
                        (
                            r["config_name"],
                            r["run_id"],
                            r["case_id"],
                            "误通过"
                            if r["judgment_error"] == "false_positive"
                            else "误拒绝",
                            r["judge_score"],
                            *(
                                "通过" if r[key] else "未通过"
                                for key in (
                                    "human_coverage",
                                    "human_grounded",
                                    "human_correct_scope",
                                )
                            ),
                            r["notes"],
                            traces.link(r["trace_id"]),
                        )
                        for r in report["human_disagreements"]
                    ),
                ),
            )
        )
        + "\n"
    )


async def write_report(
    output: Path, run_ids: Sequence[UUID] | None, retrieval_run_id: UUID | None
) -> None:
    from agent.persistence import open_connection_pool

    from .cases import load_cases

    settings = DatabaseSettings.from_env()
    traces = TraceSettings.from_env()
    async with (
        open_connection_pool(settings.database_url.get_secret_value()) as pool,
        pool.connection() as conn,
    ):
        report = await read_report(
            conn,
            cases_sha256=load_cases().sha256,
            run_ids=run_ids,
            retrieval_run_id=retrieval_run_id,
        )
    output.write_text(render_report(report, traces), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--run-ids", type=UUID, nargs="+")
    parser.add_argument("--retrieval-run-id", type=UUID)
    options = parser.parse_args()
    load_environment()
    try:
        asyncio.run(
            write_report(options.output, options.run_ids, options.retrieval_run_id)
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
