-- popote: foreign_keys=off
-- Nouvelle source de provenance : un tableur importé (CSV ou Excel).
-- SQLite ne sait pas changer une contrainte CHECK : la table est reconstruite à l'identique.
CREATE TABLE cellar_provenance_new (
    item_id     INTEGER NOT NULL REFERENCES cellar_items (id) ON DELETE CASCADE,
    field       TEXT NOT NULL,
    source      TEXT NOT NULL CHECK (source IN ('label', 'openfoodfacts', 'grapeminds', 'lmdw', 'untappd', 'vandb', 'wdm', 'assistant', 'spreadsheet')),
    method      TEXT NOT NULL CHECK (method IN ('read', 'deduced')),
    confidence  TEXT NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
    reader      TEXT NOT NULL DEFAULT '',
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (item_id, field)
);
INSERT INTO cellar_provenance_new SELECT item_id, field, source, method, confidence, reader, imported_at FROM cellar_provenance;
DROP TABLE cellar_provenance;
ALTER TABLE cellar_provenance_new RENAME TO cellar_provenance;
