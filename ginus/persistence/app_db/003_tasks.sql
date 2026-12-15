CREATE TABLE tasks (
    task_id           TEXT PRIMARY KEY NOT NULL,
    name              TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 160),
    prompt            TEXT NOT NULL CHECK (length(trim(prompt)) BETWEEN 1 AND 100000),
    provider_id       TEXT NOT NULL REFERENCES providers(provider_id),
    model             TEXT NOT NULL CHECK (length(trim(model)) BETWEEN 1 AND 200),
    agent_type        TEXT NOT NULL CHECK (agent_type IN ('agent', 'ask', 'plan')),
    frequency         TEXT NOT NULL CHECK (frequency IN ('daily', 'weekdays', 'weekly')),
    weekday           INTEGER,
    local_time        TEXT NOT NULL CHECK (
        local_time GLOB '[01][0-9]:[0-5][0-9]' OR
        local_time GLOB '2[0-3]:[0-5][0-9]'
    ),
    timezone          TEXT NOT NULL CHECK (length(trim(timezone)) > 0),
    enabled           INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0, 1)),
    next_run_at       TEXT,
    last_launch_error TEXT,
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    CHECK (
        (frequency = 'weekly' AND typeof(weekday) = 'integer' AND weekday BETWEEN 1 AND 7)
        OR (frequency <> 'weekly' AND weekday IS NULL)
    ),
    CHECK (
        (enabled = 1 AND next_run_at IS NOT NULL)
        OR (enabled = 0 AND next_run_at IS NULL)
    )
);

CREATE INDEX tasks_due ON tasks(next_run_at, task_id) WHERE enabled = 1;

ALTER TABLE sessions ADD COLUMN task_id TEXT
    REFERENCES tasks(task_id) ON DELETE SET NULL;

CREATE INDEX sessions_by_task
    ON sessions(task_id, created_at DESC, session_id DESC)
    WHERE task_id IS NOT NULL;
