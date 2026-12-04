-- Stock d'un foyer : emplacements, produits et lots (chaque lot a ses dates).

CREATE TABLE stock_locations (
    id           INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    name         TEXT NOT NULL COLLATE NOCASE CHECK (length(trim(name)) BETWEEN 1 AND 40),
    position     INTEGER NOT NULL DEFAULT 0,
    UNIQUE (household_id, name)
);

CREATE TABLE stock_products (
    id           INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    -- NULL : sans emplacement (par exemple après la suppression d'un emplacement).
    location_id  INTEGER REFERENCES stock_locations (id) ON DELETE SET NULL,
    name         TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 120),
    brand        TEXT NOT NULL DEFAULT '',
    category     TEXT NOT NULL DEFAULT 'other'
                 CHECK (category IN ('fresh', 'dry', 'frozen', 'grocery', 'drinks', 'household', 'other')),
    -- Unité de toutes les quantités du produit ; '' : à l'unité.
    unit         TEXT NOT NULL DEFAULT '',
    -- « Prévenir sous » : signalé sous le seuil quand la quantité totale y passe.
    threshold    REAL CHECK (threshold IS NULL OR threshold > 0),
    -- Produit habituel : acheté régulièrement, repart d'un geste vers les courses.
    usual        INTEGER NOT NULL DEFAULT 0 CHECK (usual IN (0, 1)),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX stock_products_household ON stock_products (household_id);

-- Lots : une quantité avec ses dates. Un produit sans lot n'est plus en stock
-- (il reste connu, avec son seuil et sa marque « habituel »).
CREATE TABLE stock_lots (
    id           INTEGER PRIMARY KEY,
    product_id   INTEGER NOT NULL REFERENCES stock_products (id) ON DELETE CASCADE,
    quantity     REAL NOT NULL CHECK (quantity > 0),
    purchased_on TEXT CHECK (purchased_on IS NULL OR purchased_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    -- « À consommer avant » (DLC) et « à consommer de préférence avant » (DDM).
    use_by       TEXT CHECK (use_by IS NULL OR use_by GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    best_before  TEXT CHECK (best_before IS NULL OR best_before GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX stock_lots_product ON stock_lots (product_id);

-- Foyer affiché dans le stock, par personne.
CREATE TABLE stock_user (
    user_id      INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    household_id INTEGER REFERENCES households (id) ON DELETE SET NULL
);
