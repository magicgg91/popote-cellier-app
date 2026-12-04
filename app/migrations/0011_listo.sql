-- Liaison avec Listo, par compte : adresse du serveur Listo choisie par la personne,
-- connexion OAuth (jetons chiffrés par la clé maîtresse, jamais envoyés au navigateur)
-- et adresses lues à la découverte, pour ne jamais envoyer un jeton ailleurs.
CREATE TABLE listo_connections (
    user_id             INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    base_url            TEXT NOT NULL CHECK (length(base_url) BETWEEN 9 AND 300),
    -- none : adresse seule ; connected : jetons valables ; lost : connexion coupée par Listo.
    status              TEXT NOT NULL DEFAULT 'none' CHECK (status IN ('none', 'connected', 'lost')),
    client_id           TEXT,
    token_endpoint      TEXT,
    revocation_endpoint TEXT,
    mcp_url             TEXT,
    access_token        TEXT,
    access_expires_at   TEXT,
    refresh_token       TEXT,
    scope               TEXT,
    connected_at        TEXT,
    -- Dernier appel réussi à /mcp : Listo coupe une connexion inutilisée 30 jours.
    used_at             TEXT
);

-- Demande « Connecter Listo » en cours : liée au compte et à sa session, 10 minutes, une fois.
CREATE TABLE listo_requests (
    state_hash     TEXT PRIMARY KEY,
    user_id        INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    base_url       TEXT NOT NULL,
    client_id      TEXT NOT NULL,
    code_verifier  TEXT NOT NULL,
    issuer         TEXT NOT NULL,
    token_endpoint TEXT NOT NULL,
    revocation_endpoint TEXT,
    mcp_url        TEXT NOT NULL,
    redirect_uri   TEXT NOT NULL,
    expires_at     TEXT NOT NULL
);

-- Dernière liste Listo choisie pour un produit (nom plié), par compte.
CREATE TABLE listo_last_lists (
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    item_key   TEXT NOT NULL CHECK (length(item_key) BETWEEN 1 AND 120),
    list_id    TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, item_key)
);
