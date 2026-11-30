WITH chosen_runs AS (
    SELECT run_id, tag, started_at, config,
        ROW_NUMBER() OVER (
            PARTITION BY config->>'config_name' ORDER BY started_at DESC, run_id DESC
        ) AS run_rank
    FROM eval.runs
    WHERE finished_at IS NOT NULL
      AND config->>'config_name' IS NOT NULL
      AND CASE WHEN %(run_ids)s::uuid[] IS NULL
          THEN config->>'cases_sha256' = %(cases_sha256)s
          ELSE run_id = ANY(%(run_ids)s::uuid[])
      END
), case_results AS (
    SELECT run.config->>'config_name' AS config_name, planned.category, result.*
    FROM chosen_runs AS run
    CROSS JOIN LATERAL jsonb_to_recordset(run.config->'cases')
        AS planned(case_id text, category text)
    JOIN eval.results AS result
        ON result.run_id = run.run_id AND result.case_id = planned.case_id
), metrics AS (
    SELECT
        config_name, run_id, category,
        COUNT(DISTINCT run_id) AS run_count,
        COUNT(*) FILTER (WHERE failure_type IS DISTINCT FROM 'replay_miss') AS scorable_count,
        AVG(tools_correct::int) AS tool_accuracy,
        AVG(params_valid::int) AS parameter_accuracy,
        AVG(skill_selected::int) AS skill_accuracy,
        AVG((success AND repair_attempts BETWEEN 1 AND 3)::int) FILTER (
            WHERE repair_attempts IS NOT NULL AND failure_type IS DISTINCT FROM 'replay_miss'
        ) AS repair_rate,
        AVG(success::int) FILTER (WHERE failure_type IS DISTINCT FROM 'replay_miss') AS success_rate,
        AVG(judge_score) AS average_judge_score,
        AVG(input_tokens) AS average_input_tokens,
        AVG(elapsed_ms) AS average_elapsed_ms
    FROM case_results
    GROUP BY config_name, run_id, ROLLUP (category)
), latest_metrics AS (
    SELECT metrics.*
    FROM metrics
    JOIN chosen_runs AS run USING (run_id)
    WHERE run.run_rank = 1
), failure_counts AS (
    SELECT result.config_name, run.tag, result.failure_type, COUNT(*) AS case_count
    FROM case_results AS result
    JOIN chosen_runs AS run USING (run_id)
    WHERE run.run_rank = 1 AND result.failure_type IS NOT NULL
    GROUP BY result.config_name, run.tag, result.failure_type
), changes AS (
    SELECT
        metrics.config_name,
        run.started_at,
        run.run_id,
        run.tag,
        LAG(run.run_id) OVER adjacent AS previous_run_id,
        LAG(run.tag) OVER adjacent AS previous_tag,
        scorable_count - LAG(scorable_count) OVER adjacent AS scorable_delta,
        tool_accuracy - LAG(tool_accuracy) OVER adjacent AS tool_delta,
        parameter_accuracy - LAG(parameter_accuracy) OVER adjacent AS parameter_delta,
        skill_accuracy - LAG(skill_accuracy) OVER adjacent AS skill_delta,
        repair_rate - LAG(repair_rate) OVER adjacent AS repair_delta,
        success_rate - LAG(success_rate) OVER adjacent AS success_delta,
        average_judge_score - LAG(average_judge_score) OVER adjacent AS judge_delta,
        average_input_tokens - LAG(average_input_tokens) OVER adjacent AS input_tokens_delta,
        average_elapsed_ms - LAG(average_elapsed_ms) OVER adjacent AS elapsed_ms_delta
    FROM chosen_runs AS run
    JOIN metrics USING (run_id)
    WHERE metrics.category IS NULL
    WINDOW adjacent AS (PARTITION BY run.config->>'config_name' ORDER BY run.started_at, run.run_id)
), regressions AS (
    SELECT
        changes.config_name, changes.started_at, changes.previous_run_id, changes.run_id,
        current.case_id, current.failure_type, previous.trace_id AS previous_trace_id,
        current.trace_id
    FROM changes
    JOIN case_results AS previous ON previous.run_id = changes.previous_run_id
    JOIN case_results AS current ON current.run_id = changes.run_id
        AND current.case_id = previous.case_id
    WHERE previous.success AND NOT current.success AND current.failure_type <> 'replay_miss'
), compared_reviews AS (
    SELECT
        result.config_name, result.run_id, result.case_id, result.trace_id,
        result.judge_score, result.success AS judge_passed, review.human_passed,
        review.human_coverage, review.human_grounded, review.human_correct_scope, review.notes
    FROM case_results AS result
    JOIN eval.human_reviews AS review USING (run_id, case_id)
    WHERE result.judge_score IS NOT NULL
), human_agreement AS (
    SELECT
        config_name,
        COUNT(*) AS reviewed_count,
        COUNT(*) FILTER (WHERE judge_passed = human_passed) AS agreed_count,
        AVG((judge_passed = human_passed)::int) AS agreement_rate
    FROM compared_reviews
    GROUP BY GROUPING SETS ((), (config_name))
)
SELECT
    ARRAY(SELECT run_id FROM chosen_runs ORDER BY started_at, run_id) AS run_ids,
    ARRAY(
        SELECT jsonb_build_object(
            'run_id', run_id, 'tag', tag, 'started_at', started_at,
            'config_name', config->>'config_name', 'cases_sha256', config->>'cases_sha256'
        )
        FROM chosen_runs
        ORDER BY started_at, run_id
    ) AS runs,
    ARRAY(
        SELECT to_jsonb(latest_metrics) FROM latest_metrics
        WHERE category IS NULL ORDER BY config_name
    ) AS configurations,
    ARRAY(
        SELECT to_jsonb(latest_metrics) FROM latest_metrics WHERE category IS NOT NULL
        ORDER BY config_name, array_position(
            ARRAY['single_tool', 'multi_hop', 'self_healing', 'conflict_check', 'hitl'],
            category
        ), category
    ) AS categories,
    ARRAY(SELECT to_jsonb(failure_counts) FROM failure_counts ORDER BY config_name, failure_type)
        AS failures,
    ARRAY(
        SELECT to_jsonb(changes) FROM changes WHERE previous_run_id IS NOT NULL
        ORDER BY config_name, started_at, run_id
    ) AS changes,
    ARRAY(
        SELECT to_jsonb(regressions) FROM regressions ORDER BY config_name, started_at, run_id, case_id
    ) AS regressions,
    ARRAY(SELECT to_jsonb(human_agreement) FROM human_agreement ORDER BY config_name NULLS FIRST)
        AS human_agreement,
    ARRAY(
        SELECT to_jsonb(compared_reviews) || jsonb_build_object(
            'judgment_error', CASE WHEN judge_passed THEN 'false_positive' ELSE 'false_negative' END
        )
        FROM compared_reviews WHERE judge_passed <> human_passed ORDER BY config_name, run_id, case_id
    ) AS human_disagreements,
    (
        SELECT run_id FROM eval.retrieval_runs
        WHERE finished_at IS NOT NULL
          AND (%(retrieval_run_id)s::uuid IS NULL OR run_id = %(retrieval_run_id)s::uuid)
        ORDER BY started_at DESC, run_id DESC
        LIMIT 1
    ) AS retrieval_run_id;
