-- Code-barres, photo et provenance des produits du stock.
-- Un code-barres est unique dans un foyer : le scanner retrouve le produit déjà connu.
ALTER TABLE stock_products ADD COLUMN barcode TEXT
    CHECK (barcode IS NULL OR (length(barcode) IN (8, 12, 13, 14) AND barcode NOT GLOB '*[^0-9]*'));
ALTER TABLE stock_products ADD COLUMN photo_id TEXT REFERENCES photos (id) ON DELETE SET NULL;
CREATE UNIQUE INDEX stock_products_barcode ON stock_products (household_id, barcode) WHERE barcode IS NOT NULL;

-- Provenance des champs importés (Open Food Facts) ; une ligne disparaît
-- quand la personne modifie le champ.
CREATE TABLE stock_provenance (
    product_id  INTEGER NOT NULL REFERENCES stock_products (id) ON DELETE CASCADE,
    field       TEXT NOT NULL CHECK (field IN ('name', 'brand', 'unit', 'photo')),
    source      TEXT NOT NULL CHECK (source IN ('openfoodfacts')),
    confidence  TEXT NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (product_id, field)
);
