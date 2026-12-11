-- Repas partagés, « qui apporte quoi » : ce qu'il faut (types et nombre voulu) et les apports.

-- Ce qu'il faut : un type de départ (apéritif, entrée, plat, dessert, boissons) ou un type
-- libre (pain, fromage…), avec un nombre voulu ; 0 signifie « pas de compteur ».
CREATE TABLE shared_meal_needs (
    id       INTEGER PRIMARY KEY,
    meal_id  INTEGER NOT NULL REFERENCES shared_meals (id) ON DELETE CASCADE,
    kind     TEXT NOT NULL CHECK (kind IN ('aperitif', 'starter', 'main', 'dessert', 'drinks', 'custom')),
    -- Nom d'un type libre ; vide pour un type de départ (nommé dans la langue de qui lit).
    label    TEXT NOT NULL DEFAULT '' CHECK (length(label) <= 40),
    wanted   INTEGER NOT NULL DEFAULT 0 CHECK (wanted BETWEEN 0 AND 20),
    position INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX shared_meal_needs_meal ON shared_meal_needs (meal_id, position);

-- Un apport : des hôtes (signé « Les hôtes »), ou d'un invité, rattaché à sa réponse
-- (un compte invité, ou un invité sans compte et son lien personnel).
CREATE TABLE shared_meal_contributions (
    id          INTEGER PRIMARY KEY,
    meal_id     INTEGER NOT NULL REFERENCES shared_meals (id) ON DELETE CASCADE,
    -- Type parmi ceux du repas ; NULL : « Autre » (ou type retiré depuis).
    need_id     INTEGER REFERENCES shared_meal_needs (id) ON DELETE SET NULL,
    response_id INTEGER REFERENCES shared_meal_responses (id) ON DELETE CASCADE,
    by_hosts    INTEGER NOT NULL DEFAULT 0 CHECK (by_hosts IN (0, 1)),
    text        TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 80),
    people      INTEGER CHECK (people BETWEEN 1 AND 100),
    origin      TEXT NOT NULL DEFAULT 'any' CHECK (origin IN ('made', 'bought', 'any')),
    -- Lien vers sa recette (http ou https seulement), ou vide.
    recipe_url  TEXT NOT NULL DEFAULT '' CHECK (length(recipe_url) <= 500),
    -- Raccourcis des comptes : une recette du livre (et ses portions), une bouteille de la cave.
    recipe_id   INTEGER REFERENCES recipes (id) ON DELETE SET NULL,
    servings    INTEGER CHECK (servings BETWEEN 1 AND 100),
    -- Simple repère « pour ce repas » : rien n'est réservé ni retiré de la cave.
    cellar_item INTEGER REFERENCES cellar_items (id) ON DELETE SET NULL,
    bottles     INTEGER CHECK (bottles BETWEEN 1 AND 24),
    created_by  INTEGER REFERENCES users (id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK (by_hosts = 1 OR response_id IS NOT NULL)
);
CREATE INDEX shared_meal_contributions_meal ON shared_meal_contributions (meal_id);
CREATE INDEX shared_meal_contributions_response ON shared_meal_contributions (response_id);
CREATE INDEX shared_meal_contributions_recipe ON shared_meal_contributions (recipe_id);
CREATE INDEX shared_meal_contributions_item ON shared_meal_contributions (cellar_item);

-- Dernière visite d'un hôte sur le repas : les réponses et apports arrivés depuis font
-- une notification regroupée.
CREATE TABLE shared_meal_seen (
    meal_id INTEGER NOT NULL REFERENCES shared_meals (id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    seen_at TEXT NOT NULL,
    PRIMARY KEY (meal_id, user_id)
);
