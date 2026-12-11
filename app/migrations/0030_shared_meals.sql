-- Repas partagés : un repas organisé par un foyer, ses invités et leurs réponses.
-- Les membres du foyer organisateur le voient et le modifient ; les comptes d'autres
-- foyers sont invités par leur nom ; tous les autres répondent par le lien public.
CREATE TABLE shared_meals (
    id             INTEGER PRIMARY KEY,
    household_id   INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    title          TEXT NOT NULL CHECK (length(title) BETWEEN 1 AND 100),
    day            TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    -- Heure locale HH:MM, ou vide.
    time           TEXT NOT NULL DEFAULT '' CHECK (time = '' OR time GLOB '[0-2][0-9]:[0-5][0-9]'),
    place          TEXT NOT NULL DEFAULT '' CHECK (length(place) <= 100),
    note           TEXT NOT NULL DEFAULT '' CHECK (length(note) <= 500),
    -- « Invité par » : le seul nom montré aux invités sans compte.
    host_name      TEXT NOT NULL CHECK (length(host_name) BETWEEN 1 AND 60),
    -- Les invités voient les prénoms et les réponses des autres.
    show_responses INTEGER NOT NULL DEFAULT 1 CHECK (show_responses IN (0, 1)),
    -- Date (UTC) du dernier changement de jour ou d'heure, montrée aux invités.
    moved_at       TEXT,
    cancelled_at   TEXT,
    -- Archivé 7 jours après le repas : lien fermé, prénoms et mots des invités sans compte effacés.
    archived_at    TEXT,
    created_by     INTEGER REFERENCES users (id) ON DELETE SET NULL,
    created_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX shared_meals_household ON shared_meals (household_id, day);

-- Comptes d'autres foyers invités par leur nom : le repas apparaît dans leur onglet Repas.
CREATE TABLE shared_meal_guests (
    meal_id  INTEGER NOT NULL REFERENCES shared_meals (id) ON DELETE CASCADE,
    user_id  INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    added_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (meal_id, user_id)
);
CREATE INDEX shared_meal_guests_user ON shared_meal_guests (user_id);

-- Réponses : d'un compte invité (user_id), ou d'un invité sans compte (token, son lien personnel).
-- `name` est le prénom choisi par la personne, seul nom montré aux autres.
CREATE TABLE shared_meal_responses (
    id         INTEGER PRIMARY KEY,
    meal_id    INTEGER NOT NULL REFERENCES shared_meals (id) ON DELETE CASCADE,
    user_id    INTEGER REFERENCES users (id) ON DELETE CASCADE,
    token      TEXT UNIQUE CHECK (token IS NULL OR length(token) >= 22),
    name       TEXT NOT NULL DEFAULT '' CHECK (length(name) <= 40),
    status     TEXT NOT NULL CHECK (status IN ('yes', 'maybe', 'no')),
    people     INTEGER NOT NULL DEFAULT 1 CHECK (people BETWEEN 1 AND 20),
    note       TEXT NOT NULL DEFAULT '' CHECK (length(note) <= 280),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX shared_meal_responses_meal ON shared_meal_responses (meal_id);
CREATE UNIQUE INDEX shared_meal_responses_account ON shared_meal_responses (meal_id, user_id) WHERE user_id IS NOT NULL;

-- Un repas supprimé emporte son lien d'invitation.
CREATE TRIGGER public_links_meal_gone AFTER DELETE ON shared_meals
BEGIN
    DELETE FROM public_links WHERE kind = 'meal' AND object_id = OLD.id;
END;
