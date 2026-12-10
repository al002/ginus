PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;
PRAGMA synchronous = FULL;

CREATE TABLE schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE providers (
    provider_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    adapter TEXT NOT NULL,
    base_url TEXT NOT NULL,
    model TEXT NOT NULL,
    credential_ref TEXT,
    credential_version TEXT,
    credential_state TEXT NOT NULL DEFAULT 'missing'
        CHECK (credential_state IN ('missing', 'configured', 'deleting', 'error')),
    config_version INTEGER NOT NULL DEFAULT 1 CHECK (config_version > 0),
    enabled INTEGER NOT NULL DEFAULT 0 CHECK (enabled IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    CHECK ((credential_ref IS NULL AND credential_version IS NULL)
        OR (credential_ref IS NOT NULL AND credential_version IS NOT NULL)),
    CHECK (credential_state <> 'configured' OR credential_ref IS NOT NULL),
    CHECK (enabled = 0 OR credential_state = 'configured')
);

CREATE TABLE agent_profiles (
    profile_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    provider_id TEXT NOT NULL REFERENCES providers(provider_id),
    config_version INTEGER NOT NULL DEFAULT 1 CHECK (config_version > 0),
    config_json TEXT NOT NULL,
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
    profile_id TEXT NOT NULL REFERENCES agent_profiles(profile_id),
    title TEXT NOT NULL,
    messages_relpath TEXT NOT NULL UNIQUE,
    extra_roots TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(extra_roots) AND json_type(extra_roots) = 'array'),
    deletion_state TEXT NOT NULL DEFAULT 'active'
        CHECK (deletion_state IN ('active', 'deleting')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
