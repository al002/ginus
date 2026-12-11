PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;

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
    model TEXT NOT NULL CHECK (length(trim(model)) > 0),
    title TEXT NOT NULL,
    extra_roots TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(extra_roots) AND json_type(extra_roots) = 'array'),
    deletion_state TEXT NOT NULL DEFAULT 'active'
        CHECK (deletion_state IN ('active', 'deleting')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
