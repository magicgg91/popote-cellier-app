-- Jetons de renouvellement MCP déjà tournés, gardés jusqu'à leur expiration : présenté de
-- nouveau, l'un d'eux trahit une copie, et la connexion entière est retirée.
CREATE TABLE mcp_used_refresh (
    hash          TEXT PRIMARY KEY,
    connection_id INTEGER NOT NULL REFERENCES mcp_connections (id) ON DELETE CASCADE,
    expires_at    TEXT NOT NULL
);
