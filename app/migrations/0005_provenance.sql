-- Provenance des champs importés : d'où vient la valeur et quelle confiance lui accorder.
-- Une ligne par champ ; elle disparaît quand la personne modifie ce champ (saisi à la main).
CREATE TABLE recipe_provenance (
    recipe_id   INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
    field       TEXT NOT NULL,
    source      TEXT NOT NULL,
    method      TEXT NOT NULL CHECK (method IN ('page', 'text', 'derived')),
    confidence  TEXT NOT NULL CHECK (confidence IN ('high', 'medium', 'low')),
    imported_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (recipe_id, field)
);
