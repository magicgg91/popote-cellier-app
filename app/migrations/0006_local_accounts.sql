-- popote: foreign_keys=off
-- Comptes locaux (identifiant et mot de passe), OIDC facultatif, double authentification.
-- La table users est reconstruite (le champ « subject » obligatoire disparaît) :
-- migration jouée sans contrôle des clés étrangères, vérifiées à la fin.

CREATE TABLE users_new (
    id                   INTEGER PRIMARY KEY,
    -- Identifiant de connexion : 2 à 50 caractères, lettres sans accent, chiffres, . _ -
    username             TEXT NOT NULL UNIQUE COLLATE NOCASE
                         CHECK (length(username) BETWEEN 2 AND 50 AND username NOT GLOB '*[^A-Za-z0-9._-]*'),
    display_name         TEXT NOT NULL,
    email                TEXT NOT NULL DEFAULT '',
    is_admin             INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1)),
    active               INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    -- Empreinte scrypt ; NULL : pas de mot de passe (compte relié au fournisseur OIDC).
    password_hash        TEXT,
    must_change_password INTEGER NOT NULL DEFAULT 0 CHECK (must_change_password IN (0, 1)),
    -- Compte chez le fournisseur OIDC (« sub »), retenu à la première connexion.
    oidc_sub             TEXT UNIQUE,
    -- 1 : connexion par le fournisseur seulement, jamais par mot de passe.
    oidc_only            INTEGER NOT NULL DEFAULT 0 CHECK (oidc_only IN (0, 1)),
    -- Double authentification : secret chiffré (en attente tant que totp_enabled = 0).
    totp_secret          TEXT,
    totp_enabled         INTEGER NOT NULL DEFAULT 0 CHECK (totp_enabled IN (0, 1)),
    totp_last_step       INTEGER,
    -- Augmenté à chaque changement sensible : les sessions plus anciennes sont fermées.
    auth_epoch           INTEGER NOT NULL DEFAULT 0,
    created_at           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    last_login_at        TEXT
);

-- Comptes existants (créés par OIDC ou en développement) : identifiant repris s'il
-- convient et n'est pas en double, sinon « compte-<id> ». Les comptes OIDC gardent
-- leur « sub » et restent « fournisseur seulement » (ils n'ont pas de mot de passe).
INSERT INTO users_new (id, username, display_name, email, is_admin, oidc_sub, oidc_only, created_at, last_login_at)
SELECT
    u.id,
    CASE
        WHEN length(u.username) BETWEEN 2 AND 50
         AND u.username NOT GLOB '*[^A-Za-z0-9._-]*'
         AND (SELECT COUNT(*) FROM users o WHERE lower(o.username) = lower(u.username)) = 1
        THEN lower(u.username)
        ELSE 'compte-' || u.id
    END,
    u.display_name,
    u.email,
    u.is_admin,
    CASE WHEN u.subject LIKE 'dev:%' THEN NULL ELSE u.subject END,
    CASE WHEN u.subject LIKE 'dev:%' THEN 0 ELSE 1 END,
    u.created_at,
    u.last_login_at
FROM users u;

DROP TABLE users;
ALTER TABLE users_new RENAME TO users;

-- Codes de secours de la double authentification : seulement leur empreinte.
CREATE TABLE recovery_codes (
    id        INTEGER PRIMARY KEY,
    user_id   INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    code_hash TEXT NOT NULL,
    used_at   TEXT
);
CREATE INDEX recovery_codes_user ON recovery_codes (user_id);

-- Personnes venues par le fournisseur OIDC sans compte correspondant : l'admin accepte ou refuse.
CREATE TABLE account_requests (
    id           INTEGER PRIMARY KEY,
    oidc_sub     TEXT NOT NULL UNIQUE,
    username     TEXT NOT NULL DEFAULT '',
    display_name TEXT NOT NULL DEFAULT '',
    status       TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'refused')),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    refused_at   TEXT
);
