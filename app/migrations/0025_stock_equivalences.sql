-- Équivalences d'un produit du stock : « 1 tasse = 120 g ». Elles servent à retirer du stock
-- une quantité donnée dans une unité qui ne se convertit pas en celle du produit
-- (pièces, tasses, cuillères…).
-- unit : unité de la recette ('' : à l'unité) ; quantity et to_unit : ce que vaut 1 unit
-- dans une unité du stock (gardée telle quelle : l'unité du produit peut changer ensuite).
-- source : 'deduct' (retenue au retrait après cuisson, avec le titre de la recette)
-- ou 'manual' (saisie ou modifiée sur la fiche du produit).
CREATE TABLE stock_equivalences (
    id           INTEGER PRIMARY KEY,
    product_id   INTEGER NOT NULL REFERENCES stock_products (id) ON DELETE CASCADE,
    unit         TEXT NOT NULL CHECK (length(unit) <= 20),
    quantity     REAL NOT NULL CHECK (quantity > 0),
    to_unit      TEXT NOT NULL CHECK (length(to_unit) <= 20),
    source       TEXT NOT NULL CHECK (source IN ('deduct', 'manual')),
    recipe_title TEXT CHECK (recipe_title IS NULL OR length(recipe_title) <= 200),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (product_id, unit)
);
