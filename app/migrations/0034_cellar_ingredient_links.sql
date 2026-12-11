-- Bouteille de la cave retenue pour un ingrédient de recette, par foyer (« vin rouge » :
-- telle cuvée). item_id NULL : « pas dans la cave » pour cet ingrédient. La fiche effacée,
-- le lien disparaît et Popote cherche de nouveau tout seul.
CREATE TABLE cellar_ingredient_links (
    household_id   INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    ingredient_key TEXT NOT NULL CHECK (length(ingredient_key) BETWEEN 1 AND 120),
    item_id        INTEGER REFERENCES cellar_items (id) ON DELETE CASCADE,
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (household_id, ingredient_key)
);
