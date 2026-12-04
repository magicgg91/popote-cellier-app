-- Comptes : un par identité OIDC (champ « sub »), créés à la première connexion.
CREATE TABLE users (
    id            INTEGER PRIMARY KEY,
    subject       TEXT NOT NULL UNIQUE,
    username      TEXT NOT NULL DEFAULT '',
    display_name  TEXT NOT NULL,
    email         TEXT NOT NULL DEFAULT '',
    is_admin      INTEGER NOT NULL DEFAULT 0 CHECK (is_admin IN (0, 1)),
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    last_login_at TEXT
);

-- Préférences propres à chaque personne.
CREATE TABLE user_settings (
    user_id   INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    theme     TEXT NOT NULL DEFAULT 'auto' CHECK (theme IN ('light', 'dark', 'auto')),
    accent    TEXT NOT NULL DEFAULT 'terracotta',
    language  TEXT NOT NULL DEFAULT 'fr',
    onboarded INTEGER NOT NULL DEFAULT 0 CHECK (onboarded IN (0, 1))
);

-- Modules activés ou non, par personne. Une ligne absente vaut « activé ».
CREATE TABLE user_modules (
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    module  TEXT NOT NULL,
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    PRIMARY KEY (user_id, module)
);
