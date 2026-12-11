-- Provenance : nouvelle méthode « read », pour une recette recopiée par un modèle de
-- lecture depuis des photos de ses pages ou un PDF.
CREATE TABLE recipe_provenance_new (
    recipe_id   INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
    field       TEXT NOT NULL,
    source      TEXT NOT NULL,
    method      TEXT NOT NULL CHECK (method IN ('page', 'text', 'derived', 'read')),
    confidence  TEXT NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (recipe_id, field)
);

INSERT INTO recipe_provenance_new (recipe_id, field, source, method, confidence, imported_at)
SELECT recipe_id, field, source, method, confidence, imported_at FROM recipe_provenance;

DROP TABLE recipe_provenance;
ALTER TABLE recipe_provenance_new RENAME TO recipe_provenance;
