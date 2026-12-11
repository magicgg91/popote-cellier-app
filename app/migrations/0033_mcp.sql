-- Accès des assistants IA (porte MCP, OAuth 2.1).
-- Applications déclarées (inscription dynamique) ou décrites par un document (CIMD).
CREATE TABLE mcp_clients (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    name_source   TEXT NOT NULL CHECK (name_source IN ('declared', 'document')),
    redirect_uris TEXT NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Demandes d'autorisation en attente de la personne (quelques minutes).
CREATE TABLE mcp_requests (
    id             TEXT PRIMARY KEY,
    client_id      TEXT NOT NULL REFERENCES mcp_clients (id) ON DELETE CASCADE,
    redirect_uri   TEXT NOT NULL,
    state          TEXT NOT NULL DEFAULT '',
    code_challenge TEXT NOT NULL,
    expires_at     TEXT NOT NULL
);

-- Une connexion par autorisation donnée : accès, modules choisis, époque du compte.
CREATE TABLE mcp_connections (
    id            INTEGER PRIMARY KEY,
    user_id       INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    client_id     TEXT NOT NULL,
    client_name   TEXT NOT NULL,
    name_source   TEXT NOT NULL CHECK (name_source IN ('declared', 'document')),
    redirect_host TEXT NOT NULL,
    access        TEXT NOT NULL CHECK (access IN ('read', 'write')),
    modules       TEXT NOT NULL,
    auth_epoch    INTEGER NOT NULL,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    last_used_at  TEXT
);
CREATE INDEX mcp_connections_user ON mcp_connections (user_id);

-- Jetons (code, accès, renouvellement) : seule leur empreinte SHA-256 est gardée.
CREATE TABLE mcp_tokens (
    hash           TEXT PRIMARY KEY,
    connection_id  INTEGER NOT NULL REFERENCES mcp_connections (id) ON DELETE CASCADE,
    kind           TEXT NOT NULL CHECK (kind IN ('code', 'access', 'refresh')),
    expires_at     TEXT NOT NULL,
    redirect_uri   TEXT,
    code_challenge TEXT
);
CREATE INDEX mcp_tokens_connection ON mcp_tokens (connection_id);

-- Journal de chaque connexion (30 jours) : écritures en détail, lectures résumées par jour.
CREATE TABLE mcp_log (
    id            INTEGER PRIMARY KEY,
    connection_id INTEGER NOT NULL REFERENCES mcp_connections (id) ON DELETE CASCADE,
    at            TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    kind          TEXT NOT NULL CHECK (kind IN ('write', 'read')),
    tool          TEXT NOT NULL,
    summary       TEXT NOT NULL DEFAULT '',
    target_type   TEXT,
    target_id     INTEGER,
    count         INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX mcp_log_connection ON mcp_log (connection_id, at);
