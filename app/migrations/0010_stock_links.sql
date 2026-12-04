-- Association retenue entre un ingrédient de recette et un produit du stock, par foyer :
-- « Un ingrédient mal reconnu ? Touchez-le pour choisir le bon produit : Popote s'en souviendra. »
-- Sans produit, l'ingrédient n'est pas suivi dans le stock (sel, poivre…).
CREATE TABLE stock_ingredient_links (
    household_id   INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    ingredient_key TEXT NOT NULL CHECK (length(ingredient_key) BETWEEN 1 AND 120),
    product_id     INTEGER REFERENCES stock_products (id) ON DELETE CASCADE,
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (household_id, ingredient_key)
);
