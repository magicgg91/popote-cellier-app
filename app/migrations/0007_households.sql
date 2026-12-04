-- Foyers : le stock et la cave appartiennent à un foyer ; une personne peut être
-- dans plusieurs foyers. On entre dans un foyer en le demandant ; le propriétaire
-- (ou un copropriétaire) accepte et choisit les accès de la personne.

CREATE TABLE households (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 60),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Personnes du foyer. Le propriétaire et les copropriétaires ont tous les accès ;
-- pour les autres, accès au stock et à la cave réglés séparément.
CREATE TABLE household_members (
    household_id     INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    user_id          INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    role             TEXT NOT NULL DEFAULT 'member' CHECK (role IN ('owner', 'coowner', 'member')),
    stock_access     TEXT NOT NULL DEFAULT 'none' CHECK (stock_access IN ('none', 'read', 'write')),
    cellar_access    TEXT NOT NULL DEFAULT 'none' CHECK (cellar_access IN ('none', 'read', 'write')),
    -- 1 : toute la cave ; 0 : seulement les types listés dans household_cellar_types.
    cellar_all_types INTEGER NOT NULL DEFAULT 1 CHECK (cellar_all_types IN (0, 1)),
    joined_at        TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (household_id, user_id)
);
CREATE INDEX household_members_user ON household_members (user_id);
-- Un seul propriétaire par foyer.
CREATE UNIQUE INDEX household_one_owner ON household_members (household_id) WHERE role = 'owner';

-- Types de bouteilles visibles quand l'accès à la cave est limité.
CREATE TABLE household_cellar_types (
    household_id INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    type         TEXT NOT NULL CHECK (type IN ('wine', 'whisky', 'rum', 'gin', 'other_spirit')),
    PRIMARY KEY (household_id, user_id, type),
    FOREIGN KEY (household_id, user_id) REFERENCES household_members (household_id, user_id) ON DELETE CASCADE
);

-- Demandes pour rejoindre un foyer, en attente de réponse.
CREATE TABLE household_requests (
    household_id INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    user_id      INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (household_id, user_id)
);
