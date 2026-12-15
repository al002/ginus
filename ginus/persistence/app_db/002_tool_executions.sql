CREATE TABLE tool_executions (
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    execution_scope TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    arguments_digest TEXT NOT NULL,
    approval_digest TEXT,
    result TEXT CHECK (result IS NULL OR json_valid(result)),
    PRIMARY KEY (run_id, tool_call_id, execution_scope)
);
