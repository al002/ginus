CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE providers (
    provider_id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    base_url TEXT NOT NULL,
    models TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(models) AND json_type(models) = 'array'),
    enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE workspaces (
    workspace_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    root_path TEXT NOT NULL UNIQUE,
    root_identity TEXT NOT NULL UNIQUE,
    state TEXT NOT NULL DEFAULT 'available'
        CHECK (state IN ('available', 'unavailable', 'archived')),
    created_at TEXT NOT NULL
);

CREATE TABLE sessions (
    session_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id),
    provider_id TEXT NOT NULL REFERENCES providers(provider_id),
    agent_type TEXT NOT NULL CHECK (agent_type IN ('agent', 'ask', 'plan')),
    model TEXT NOT NULL CHECK (length(trim(model)) > 0),
    title TEXT NOT NULL,
    extra_roots TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(extra_roots) AND json_type(extra_roots) = 'array'),
    deletion_state TEXT NOT NULL DEFAULT 'active'
        CHECK (deletion_state IN ('active', 'deleting')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE runs (
    run_id     TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
    user_message_id TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running','completed','failed','cancelled','interrupted')),
    error_code TEXT,
    model      TEXT NOT NULL,
    agent_type TEXT NOT NULL CHECK (agent_type IN ('agent','ask','plan')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (session_id, user_message_id)
);

CREATE INDEX runs_status ON runs(status);
CREATE INDEX runs_session ON runs(session_id, created_at);
