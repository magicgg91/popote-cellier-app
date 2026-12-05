-- Cave d'un foyer : emplacements, fiches (un vin ou un spiritueux donné), bouteilles,
-- avis par personne et dégustations datées. Les types sont fixes ; ce qui est propre
-- à un type (appellation, couleur, fenêtre de dégustation…) vit dans `details` (JSON
-- validé par le code).

-- Emplacements : une pièce, puis un rangement en grille (rangées × colonnes),
-- une étagère ou un carton.
CREATE TABLE cellar_places (
    id           INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    room         TEXT NOT NULL CHECK (length(trim(room)) BETWEEN 1 AND 40),
    name         TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 40),
    kind         TEXT NOT NULL CHECK (kind IN ('grid', 'shelf', 'box')),
    rows         INTEGER CHECK (rows IS NULL OR rows BETWEEN 1 AND 30),
    cols         INTEGER CHECK (cols IS NULL OR cols BETWEEN 1 AND 30),
    position     INTEGER NOT NULL DEFAULT 0,
    CHECK ((kind = 'grid') = (rows IS NOT NULL AND cols IS NOT NULL)),
    UNIQUE (household_id, room, name)
);

CREATE TABLE cellar_items (
    id           INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    type         TEXT NOT NULL CHECK (type IN ('wine', 'whisky', 'rum', 'gin', 'other_spirit')),
    -- Sous-type libre d'un « autre spiritueux » (cognac, calvados…).
    subtype      TEXT NOT NULL DEFAULT '',
    -- Cuvée d'un vin, nom d'un spiritueux.
    name         TEXT NOT NULL CHECK (length(trim(name)) BETWEEN 1 AND 120),
    producer     TEXT NOT NULL DEFAULT '',
    country      TEXT NOT NULL DEFAULT '',
    region       TEXT NOT NULL DEFAULT '',
    vintage      INTEGER CHECK (vintage IS NULL OR vintage BETWEEN 1800 AND 2200),
    abv          REAL CHECK (abv IS NULL OR abv BETWEEN 0 AND 100),
    details      TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(details)),
    photo_id     TEXT REFERENCES photos (id) ON DELETE SET NULL,
    created_by   INTEGER REFERENCES users (id) ON DELETE SET NULL,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX cellar_items_household ON cellar_items (household_id, type);

-- Provenance des champs importés : lu sur l'étiquette (par un modèle de vision), lu sur
-- une base (Open Food Facts, GrapeMinds…), ou déduit par le modèle. Une ligne disparaît
-- quand la personne modifie le champ.
CREATE TABLE cellar_provenance (
    item_id     INTEGER NOT NULL REFERENCES cellar_items (id) ON DELETE CASCADE,
    field       TEXT NOT NULL,
    source      TEXT NOT NULL CHECK (source IN ('label', 'openfoodfacts', 'grapeminds')),
    method      TEXT NOT NULL CHECK (method IN ('read', 'deduced')),
    confidence  TEXT NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
    -- Modèle ou service qui a lu le champ (par exemple « ollama »), pour mémoire.
    reader      TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (item_id, field)
);

-- Bouteilles d'une fiche. Une bouteille en cave ou ouverte occupe au plus une case.
CREATE TABLE cellar_bottles (
    id           INTEGER PRIMARY KEY,
    item_id      INTEGER NOT NULL REFERENCES cellar_items (id) ON DELETE CASCADE,
    place_id     INTEGER REFERENCES cellar_places (id) ON DELETE SET NULL,
    slot_row     INTEGER CHECK (slot_row IS NULL OR slot_row >= 1),
    slot_col     INTEGER CHECK (slot_col IS NULL OR slot_col >= 1),
    volume_ml    INTEGER CHECK (volume_ml IS NULL OR volume_ml BETWEEN 1 AND 30000),
    price        REAL CHECK (price IS NULL OR price >= 0),
    purchased_on TEXT CHECK (purchased_on IS NULL OR purchased_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    purchased_at TEXT NOT NULL DEFAULT '',
    barcode      TEXT CHECK (barcode IS NULL OR (length(barcode) IN (8, 12, 13, 14) AND barcode NOT GLOB '*[^0-9]*')),
    status       TEXT NOT NULL DEFAULT 'cellar' CHECK (status IN ('cellar', 'opened', 'drunk', 'gifted', 'broken')),
    opened_on    TEXT CHECK (opened_on IS NULL OR opened_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    out_on       TEXT CHECK (out_on IS NULL OR out_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK ((slot_row IS NULL) = (slot_col IS NULL))
);
CREATE INDEX cellar_bottles_item ON cellar_bottles (item_id);
CREATE INDEX cellar_bottles_barcode ON cellar_bottles (barcode) WHERE barcode IS NOT NULL;
CREATE UNIQUE INDEX cellar_bottles_slot ON cellar_bottles (place_id, slot_row, slot_col)
    WHERE slot_row IS NOT NULL AND status IN ('cellar', 'opened');

-- Avis d'une personne sur une fiche : note en demi-points (1 à 10, affichée sur 5) et commentaire.
CREATE TABLE cellar_reviews (
    item_id    INTEGER NOT NULL REFERENCES cellar_items (id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    rating     INTEGER CHECK (rating IS NULL OR rating BETWEEN 1 AND 10),
    comment    TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (item_id, user_id)
);

-- Dégustations datées : la note et le commentaire du moment, avec qui.
CREATE TABLE cellar_tastings (
    id         INTEGER PRIMARY KEY,
    item_id    INTEGER NOT NULL REFERENCES cellar_items (id) ON DELETE CASCADE,
    user_id    INTEGER REFERENCES users (id) ON DELETE SET NULL,
    bottle_id  INTEGER REFERENCES cellar_bottles (id) ON DELETE SET NULL,
    tasted_on  TEXT NOT NULL CHECK (tasted_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    rating     INTEGER CHECK (rating IS NULL OR rating BETWEEN 1 AND 10),
    comment    TEXT NOT NULL DEFAULT '',
    guests     TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(guests)),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX cellar_tastings_item ON cellar_tastings (item_id, tasted_on);

-- Réglages de la cave par personne : foyer affiché, alerte de fin de fenêtre.
CREATE TABLE cellar_user (
    user_id      INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    household_id INTEGER REFERENCES households (id) ON DELETE SET NULL,
    alert_months INTEGER NOT NULL DEFAULT 12 CHECK (alert_months BETWEEN 0 AND 60)
);

-- Types que la personne a masqués (menus, accueil, recherche) ; rien n'est effacé.
CREATE TABLE cellar_hidden_types (
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    type    TEXT NOT NULL CHECK (type IN ('wine', 'whisky', 'rum', 'gin', 'other_spirit')),
    PRIMARY KEY (user_id, type)
);

-- Accès à la cave limité à certains emplacements (en plus de la limite par type).
ALTER TABLE household_members ADD COLUMN cellar_all_places INTEGER NOT NULL DEFAULT 1 CHECK (cellar_all_places IN (0, 1));
CREATE TABLE household_cellar_places (
    household_id INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    place_id     INTEGER NOT NULL REFERENCES cellar_places (id) ON DELETE CASCADE,
    PRIMARY KEY (household_id, user_id, place_id),
    FOREIGN KEY (household_id, user_id) REFERENCES household_members (household_id, user_id) ON DELETE CASCADE
);

-- Réglages de l'instance choisis par l'administrateur (lecture des étiquettes…).
CREATE TABLE app_settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- Lectures d'étiquettes par mois et par lecteur, pour la limite de coût.
CREATE TABLE vision_usage (
    month  TEXT NOT NULL CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
    reader TEXT NOT NULL,
    count  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (month, reader)
);

-- Références de vin du foyer (producteur + nom, sans millésime : GrapeMinds n'en a pas).
-- Les infos principales lues sur GrapeMinds y sont gardées une fois pour toutes : un nouveau
-- millésime les reprend sans nouvelle requête.
CREATE TABLE cellar_wines (
    id            INTEGER PRIMARY KEY,
    household_id  INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    producer_key  TEXT NOT NULL,
    name_key      TEXT NOT NULL,
    grapeminds_id INTEGER NOT NULL,
    data          TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(data)),
    enriched_by   INTEGER REFERENCES users (id) ON DELETE SET NULL,
    enriched_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (household_id, producer_key, name_key)
);

-- Clés d'API personnelles pour un service tiers, chiffrées (AES-GCM, liées au compte).
-- Seule la personne les enregistre ou les retire ; elles ne sortent jamais vers le navigateur.
CREATE TABLE user_api_keys (
    user_id     INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    service     TEXT NOT NULL CHECK (service IN ('grapeminds')),
    sealed      TEXT NOT NULL,
    -- Quatre derniers caractères, pour reconnaître la clé.
    hint        TEXT NOT NULL,
    -- Empreinte (HMAC) de la clé : le compteur du mois la suit, sans la clé.
    fingerprint TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    checked_at  TEXT,
    PRIMARY KEY (user_id, service)
);

-- Requêtes du mois par clé, recalées sur le compteur que renvoie le service.
CREATE TABLE api_usage (
    service     TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    month       TEXT NOT NULL CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
    used        INTEGER NOT NULL DEFAULT 0,
    quota       INTEGER,
    PRIMARY KEY (service, fingerprint, month)
);
