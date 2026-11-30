from datetime import UTC, datetime
from uuid import uuid4

import pytest

from agent.persistence import open_connection_pool
from eval.human_review import CompletedReview, ReviewSheet, save_reviews
from eval.presets import PRESETS
from eval.report import TraceSettings, read_report, render_report
from eval.results import CaseResult
from eval.retrieval import storage as retrieval
from eval.retrieval.evaluation import RankingScore
from eval.storage import finish_run, save_result, setup_schema, start_run


async def test_report_aggregates_changes_regressions_retrieval_and_blinded_reviews(
    database_url,
):
    cases_sha = uuid4().hex
    first, second = sorted((uuid4(), uuid4()))
    single, uncompressed, inline, other_suite, unfinished = (uuid4() for _ in range(5))
    retrieval_id, unfinished_retrieval = uuid4(), uuid4()
    category = {
        "single": "single_tool",
        "edge": "self_healing",
        "repair": "self_healing",
        "hops": "multi_hop",
        "conflict": "conflict_check",
        "approval": "hitl",
        "text": "multi_hop",
        "unrecorded": "single_tool",
    }
    case_ids = {name: f"{name}_{cases_sha}" for name in category}
    plan = [
        {"case_id": case_ids[name], "category": group}
        for name, group in category.items()
    ]
    trace_ids = {}
    failures = {
        "conflict": "judge_below_threshold",
        "repair": "repair_budget_exceeded",
        "unrecorded": "replay_miss",
    }
    null_metrics = {
        "scorable_delta": -1,
        "tool_delta": -1 / 8,
        "parameter_delta": -1 / 7,
    }

    async with open_connection_pool(database_url) as pool, pool.connection() as conn:
        await setup_schema(conn)
        async with conn.transaction(force_rollback=True):
            for run_id, name in (
                (first, "multi-default"),
                (second, "multi-default"),
                (single, "single-baseline"),
                (uncompressed, "multi-no-compression"),
                (inline, "multi-skills-inline"),
                (other_suite, "multi-default"),
                (unfinished, "multi-default"),
            ):
                await start_run(
                    conn,
                    run_id=run_id,
                    user_id=uuid4(),
                    tag="round-2" if run_id == second else "round-1",
                    git_commit="abc",
                    cases=plan,
                    config={
                        "config_name": name,
                        "cases_sha256": uuid4().hex
                        if run_id == other_suite
                        else cases_sha,
                    },
                )
                await conn.execute(
                    "UPDATE eval.runs SET started_at = %s WHERE run_id = %s",
                    (datetime(2026, 1, 1, tzinfo=UTC), run_id),
                )
                if run_id == unfinished:
                    continue
                for key, case_id in case_ids.items():
                    round_two = run_id == second
                    trace_ids[run_id, key] = uuid4().hex
                    await save_result(
                        conn,
                        run_id,
                        CaseResult(
                            case_id=case_id,
                            thread_id=uuid4(),
                            trace_id=trace_ids[run_id, key],
                            tools_correct=not (round_two and key == "unrecorded"),
                            params_valid=None
                            if key == "edge"
                            else not (round_two and key == "unrecorded"),
                            skill_selected=(
                                not (round_two and key == "single")
                                if name != "multi-skills-inline"
                                and key in {"single", "approval"}
                                else None
                            ),
                            repair_attempts=(4 if round_two else 1)
                            if key == "repair"
                            else None,
                            judge_score=(
                                None
                                if key in {"repair", "unrecorded"}
                                else 2
                                if round_two and key == "conflict"
                                else 3
                            ),
                            input_tokens=None
                            if round_two and key == "text"
                            else 120
                            if round_two
                            else 100,
                            elapsed_ms=160 if round_two else 100,
                            failure_type=failures.get(key) if round_two else None,
                        ),
                    )
                await finish_run(conn, run_id)

            for run_id in (retrieval_id, unfinished_retrieval):
                await retrieval.start_run(conn, run_id, "abc", {})
            for method, ranks in (
                ("dense", (2, None)),
                ("hybrid", (1, None)),
                ("hybrid_rerank", (2, 1)),
            ):
                for index, rank in enumerate(ranks):
                    await retrieval.save_result(
                        conn,
                        retrieval_id,
                        f"Q{index}",
                        method,
                        RankingScore(
                            first_relevant_rank=rank,
                            hit_count=int(rank is not None),
                            relevant_count=2 if index == 0 else 1,
                            citation_ids=["pubmed:1:0", "pubmed:2:0"],
                        ),
                    )
            await retrieval.finish_run(conn, retrieval_id)

            reviews = ReviewSheet[CompletedReview](
                run_id=second,
                samples=[
                    CompletedReview(
                        case_id=case_ids[key],
                        question="问题",
                        answer="答复",
                        threshold=3,
                        rubric=None,
                        tool_evidence={},
                        human_coverage=True,
                        human_grounded=True,
                        human_correct_scope=key != "approval",
                        human_passed=key != "approval",
                        notes="缺少口径 | 复核记录" if key == "approval" else None,
                    )
                    for key in category
                    if key not in {"repair", "unrecorded"}
                ],
            )

            async def saved_reviews():
                cursor = await conn.execute(
                    "SELECT * FROM eval.human_reviews WHERE run_id = %s ORDER BY case_id",
                    (second,),
                )
                return await cursor.fetchall()

            await save_reviews(conn, reviews)
            first_import = await saved_reviews()
            await save_reviews(conn, reviews)
            assert await saved_reviews() == first_import
            assert len(first_import) == 6

            report = await read_report(conn, cases_sha256=cases_sha)
            assert set(report["run_ids"]) == {
                first,
                second,
                single,
                uncompressed,
                inline,
            }
            metrics = {row["config_name"]: row for row in report["configurations"]}
            assert set(metrics) == set(PRESETS)
            multi = metrics["multi-default"]
            assert multi["run_id"] == str(second)
            assert (multi["run_count"], multi["scorable_count"]) == (1, 7)
            assert multi["tool_accuracy"] == pytest.approx(7 / 8)
            assert multi["parameter_accuracy"] == pytest.approx(6 / 7)
            assert multi["skill_accuracy"] == 1 / 2
            assert multi["repair_rate"] == 0
            assert multi["success_rate"] == pytest.approx(5 / 7)
            assert multi["average_judge_score"] == pytest.approx(17 / 6)
            assert multi["average_input_tokens"] == 120
            assert multi["average_elapsed_ms"] == 160
            assert metrics["multi-skills-inline"]["skill_accuracy"] is None
            categories = {
                row["category"]: row
                for row in report["categories"]
                if row["config_name"] == "multi-default"
            }
            assert set(categories) == set(category.values())
            assert {row["run_id"] for row in categories.values()} == {str(second)}
            assert categories["self_healing"]["scorable_count"] == 2
            assert categories["self_healing"]["repair_rate"] == 0
            assert {
                row["failure_type"]: row["case_count"] for row in report["failures"]
            } == dict.fromkeys(failures.values(), 1)
            assert {row["tag"] for row in report["failures"]} == {"round-2"}

            (changes,) = report["changes"]
            assert (changes["previous_run_id"], changes["run_id"]) == (
                str(first),
                str(second),
            )
            expected_deltas = {
                **null_metrics,
                "skill_delta": -1 / 2,
                "repair_delta": -1,
                "success_delta": -2 / 7,
                "judge_delta": -1 / 6,
                "input_tokens_delta": 20,
                "elapsed_ms_delta": 60,
            }
            assert {key: changes[key] for key in expected_deltas} == pytest.approx(
                expected_deltas
            )
            assert [
                (row["case_id"], row["failure_type"]) for row in report["regressions"]
            ] == [
                (case_ids["conflict"], "judge_below_threshold"),
                (case_ids["repair"], "repair_budget_exceeded"),
            ]

            assert report["retrieval_run_id"] == retrieval_id
            assert {
                row["method"]: (float(row["recall_at_8"]), float(row["mrr"]))
                for row in report["retrieval"]
            } == {
                "dense": (0.25, 0.25),
                "hybrid": (0.25, 0.5),
                "hybrid_rerank": (0.75, 0.75),
            }
            overall, configured = report["human_agreement"]
            assert (
                overall["config_name"] is None
                and configured["config_name"] == "multi-default"
            )
            assert overall["reviewed_count"] == 6 and overall["agreed_count"] == 4
            assert configured["agreement_rate"] == pytest.approx(4 / 6)
            assert {
                row["case_id"]: row["judgment_error"]
                for row in report["human_disagreements"]
            } == {
                case_ids["approval"]: "false_positive",
                case_ids["conflict"]: "false_negative",
            }

            output = render_report(
                report,
                TraceSettings(project_url="https://cloud.langfuse.com/project/demo/"),
            )
            assert f"/project/demo/traces/{trace_ids[second, 'repair']}" in output
            assert r"缺少口径 \| 复核记录" in output
            assert "66.7%" in output
            assert (
                TraceSettings(base_url="https://example.invalid/")
                .link(trace_ids[second, "repair"])
                .endswith(
                    f"(https://example.invalid/trace/{trace_ids[second, 'repair']})"
                )
            )

            selected = await read_report(
                conn,
                cases_sha256="other",
                run_ids=[second, first],
                retrieval_run_id=retrieval_id,
            )
            assert selected["run_ids"] == [first, second]
            assert selected["configurations"] == [multi]
            assert selected["changes"] == report["changes"]
            assert selected["regressions"] == report["regressions"]
            with pytest.raises(ValueError, match="尚未完结"):
                await read_report(conn, cases_sha256=cases_sha, run_ids=[unfinished])
            with pytest.raises(ValueError, match="检索运行"):
                await read_report(
                    conn, cases_sha256=cases_sha, retrieval_run_id=unfinished_retrieval
                )

            await conn.execute(
                """
                UPDATE eval.results SET success = false, judge_score = NULL,
                    failure_type = 'missing_recall'
                WHERE run_id = %s AND case_id = %s
                """,
                (first, case_ids["text"]),
            )
            with_older_failure = await read_report(conn, cases_sha256=cases_sha)
            assert with_older_failure["configurations"] == report["configurations"]
            assert with_older_failure["categories"] == report["categories"]
            assert with_older_failure["failures"] == report["failures"]
            assert with_older_failure["changes"][0]["success_delta"] == pytest.approx(
                5 / 7 - 7 / 8
            )
