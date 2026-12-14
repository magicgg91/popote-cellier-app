-- popote: foreign_keys=off
-- Nouveau type de la cave : la bière. SQLite ne sait pas changer une contrainte CHECK :
-- les trois tables qui listent les types sont reconstruites à l'identique, avec « beer ».
CREATE TABLE cellar_items_new (
    id           INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    type         TEXT NOT NULL CHECK (type IN ('wine', 'beer', 'whisky', 'rum', 'gin', 'other_spirit')),
    subtype      TEXT NOT NULL DEFAULT '',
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
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    rebuy_at     TEXT
);
INSERT INTO cellar_items_new (id, household_id, type, subtype, name, producer, country, region, vintage, abv, details, photo_id, created_by, created_at, updated_at, rebuy_at)
    SELECT id, household_id, type, subtype, name, producer, country, region, vintage, abv, details, photo_id, created_by, created_at, updated_at, rebuy_at FROM cellar_items;
DROP TABLE cellar_items;
ALTER TABLE cellar_items_new RENAME TO cellar_items;
CREATE INDEX cellar_items_household ON cellar_items (household_id, type);
CREATE INDEX cellar_items_rebuy ON cellar_items (household_id) WHERE rebuy_at IS NOT NULL;
CREATE TRIGGER public_links_bottle_gone AFTER DELETE ON cellar_items
BEGIN
    DELETE FROM public_links WHERE kind = 'bottle' AND object_id = OLD.id;
END;

CREATE TABLE cellar_hidden_types_new (
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    type    TEXT NOT NULL CHECK (type IN ('wine', 'beer', 'whisky', 'rum', 'gin', 'other_spirit')),
    PRIMARY KEY (user_id, type)
);
INSERT INTO cellar_hidden_types_new SELECT user_id, type FROM cellar_hidden_types;
DROP TABLE cellar_hidden_types;
ALTER TABLE cellar_hidden_types_new RENAME TO cellar_hidden_types;

CREATE TABLE household_cellar_types_new (
    household_id INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    type         TEXT NOT NULL CHECK (type IN ('wine', 'beer', 'whisky', 'rum', 'gin', 'other_spirit')),
    PRIMARY KEY (household_id, user_id, type),
    FOREIGN KEY (household_id, user_id) REFERENCES household_members (household_id, user_id) ON DELETE CASCADE
);
INSERT INTO household_cellar_types_new SELECT household_id, user_id, type FROM household_cellar_types;
DROP TABLE household_cellar_types;
ALTER TABLE household_cellar_types_new RENAME TO household_cellar_types;

-- Date limite d'une bouteille (bière) : « À boire avant », propre à chaque achat.
ALTER TABLE cellar_bottles ADD COLUMN best_before TEXT
    CHECK (best_before IS NULL OR best_before GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]');
