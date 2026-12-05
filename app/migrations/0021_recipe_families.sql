-- Familles de plat d'une recette choisies par la famille, pour les accords avec la cave.
-- Sans ligne : les familles sont déduites de la recette (catégorie, titre, ingrédients).
CREATE TABLE recipe_families (
    recipe_id  INTEGER PRIMARY KEY REFERENCES recipes (id) ON DELETE CASCADE,
    -- Liste JSON de familles connues (voir app/pairing.py), éventuellement vide.
    families   TEXT NOT NULL CHECK (json_valid(families) AND json_type(families) = 'array'),
    updated_by INTEGER REFERENCES users (id) ON DELETE SET NULL,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
