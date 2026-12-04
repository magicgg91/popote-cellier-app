-- Tuiles de l'accueil, par personne. Aucune ligne : disposition par défaut.
CREATE TABLE user_tiles (
    user_id  INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    tile     TEXT NOT NULL,
    size     TEXT NOT NULL CHECK (size IN ('small', 'wide', 'large')),
    PRIMARY KEY (user_id, tile)
);

-- Une personne qui a vidé son accueil garde ce choix (au lieu de revenir au défaut).
CREATE TABLE user_home (
    user_id    INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    customized INTEGER NOT NULL DEFAULT 1 CHECK (customized IN (0, 1))
);

-- Recette du jour : tirée une fois par jour, la même pour toute la famille.
CREATE TABLE daily_recipe (
    day       TEXT PRIMARY KEY CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    recipe_id INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE
);
