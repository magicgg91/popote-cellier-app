-- Photos : fichiers redimensionnés dans DATA_DIR/photos, décrits ici.
CREATE TABLE photos (
    id         TEXT PRIMARY KEY,
    width      INTEGER NOT NULL,
    height     INTEGER NOT NULL,
    created_by INTEGER REFERENCES users (id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Recettes, partagées par toute la famille.
CREATE TABLE recipes (
    id           INTEGER PRIMARY KEY,
    title        TEXT NOT NULL CHECK (length(trim(title)) > 0),
    category     TEXT CHECK (category IN ('starter', 'main', 'side', 'dessert', 'sauce', 'drink', 'other')),
    servings     INTEGER NOT NULL DEFAULT 4 CHECK (servings BETWEEN 1 AND 100),
    prep_minutes INTEGER CHECK (prep_minutes >= 0),
    cook_minutes INTEGER CHECK (cook_minutes >= 0),
    rest_minutes INTEGER CHECK (rest_minutes >= 0),
    source       TEXT NOT NULL DEFAULT '',
    photo_id     TEXT REFERENCES photos (id) ON DELETE SET NULL,
    parent_id    INTEGER REFERENCES recipes (id) ON DELETE SET NULL,
    created_by   INTEGER REFERENCES users (id) ON DELETE SET NULL,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX recipes_parent ON recipes (parent_id);

CREATE TABLE recipe_tags (
    recipe_id INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
    tag       TEXT NOT NULL CHECK (length(trim(tag)) > 0),
    PRIMARY KEY (recipe_id, tag)
);

-- Ingrédients structurés. `unit` vaut une clé connue (g, tbsp…) ou un texte libre.
CREATE TABLE recipe_ingredients (
    id           INTEGER PRIMARY KEY,
    recipe_id    INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    group_name   TEXT NOT NULL DEFAULT '',
    quantity     REAL CHECK (quantity >= 0),
    quantity_max REAL CHECK (quantity_max >= 0),
    unit         TEXT NOT NULL DEFAULT '',
    name         TEXT NOT NULL CHECK (length(trim(name)) > 0),
    note         TEXT NOT NULL DEFAULT ''
);
CREATE INDEX recipe_ingredients_recipe ON recipe_ingredients (recipe_id, position);

CREATE TABLE recipe_steps (
    id            INTEGER PRIMARY KEY,
    recipe_id     INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
    position      INTEGER NOT NULL,
    text          TEXT NOT NULL CHECK (length(trim(text)) > 0),
    photo_id      TEXT REFERENCES photos (id) ON DELETE SET NULL,
    timer_minutes INTEGER CHECK (timer_minutes > 0)
);
CREATE INDEX recipe_steps_recipe ON recipe_steps (recipe_id, position);

-- Ce qui est propre à chaque personne : favori, note (en demi-points, 1 à 10), commentaire.
CREATE TABLE recipe_user (
    user_id   INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    recipe_id INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
    favorite  INTEGER NOT NULL DEFAULT 0 CHECK (favorite IN (0, 1)),
    rating    INTEGER CHECK (rating BETWEEN 1 AND 10),
    comment   TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, recipe_id)
);

-- Historique « cuisinée le… », par personne. `cooked_on` est une date locale (AAAA-MM-JJ).
CREATE TABLE recipe_cooked (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    recipe_id  INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
    cooked_on  TEXT NOT NULL CHECK (cooked_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX recipe_cooked_user ON recipe_cooked (user_id, recipe_id, cooked_on);
