BEGIN;

SELECT pg_advisory_xact_lock(hashtext('pharmaflow.eval.schema'));

ALTER TABLE eval.cases DROP CONSTRAINT cases_category;
UPDATE eval.cases SET category = 'self_healing' WHERE category = 'exception';
ALTER TABLE eval.cases ADD CONSTRAINT cases_category CHECK (category IN (
    'single_tool', 'multi_hop', 'self_healing', 'conflict_check', 'hitl'
));

ALTER TABLE eval.results
    ADD COLUMN IF NOT EXISTS skill_selected boolean,
    DROP CONSTRAINT results_failure_type;
ALTER TABLE eval.results ADD CONSTRAINT results_failure_type CHECK (failure_type IN (
    'replay_miss', 'invalid_args', 'agent_error', 'step_limit', 'repair_budget_exceeded',
    'tool_error', 'wrong_tool', 'missing_recall', 'extraction_error', 'rule_failed', 'judge_call_error',
    'judge_parse_error', 'judge_below_threshold'
));

CREATE TABLE IF NOT EXISTS eval.human_reviews (
    run_id uuid NOT NULL,
    case_id text NOT NULL,
    human_coverage boolean NOT NULL,
    human_grounded boolean NOT NULL,
    human_correct_scope boolean NOT NULL,
    human_passed boolean NOT NULL,
    notes text,
    reviewed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (run_id, case_id),
    FOREIGN KEY (run_id, case_id) REFERENCES eval.results (run_id, case_id)
);

COMMIT;
