CREATE TABLE IF NOT EXISTS vixana_users (
    id UUID PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    password_salt TEXT NOT NULL,
    container_id TEXT,
    container_status TEXT NOT NULL DEFAULT 'pending',
    workspace_dir TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
