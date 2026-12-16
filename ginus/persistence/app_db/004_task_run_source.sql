ALTER TABLE sessions ADD COLUMN task_run_source TEXT
    CHECK (task_run_source IS NULL OR task_run_source IN ('manual', 'schedule'));
