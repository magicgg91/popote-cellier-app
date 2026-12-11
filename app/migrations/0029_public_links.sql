-- Liens publics : une recette ou une bouteille ouverte, en lecture seule, à qui a le lien.
-- Un seul lien par objet ; le retirer supprime la ligne (le lien ne répond plus).
-- `kind` accepte déjà « meal » pour les repas partagés à venir.
CREATE TABLE public_links (
    id         INTEGER PRIMARY KEY,
    token      TEXT NOT NULL UNIQUE CHECK (length(token) >= 22),
    kind       TEXT NOT NULL CHECK (kind IN ('recipe', 'bottle', 'meal')),
    object_id  INTEGER NOT NULL,
    created_by INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    -- Nombre d'ouvertures, rien d'autre (ni adresse, ni appareil).
    opened     INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX public_links_object ON public_links (kind, object_id);
CREATE INDEX public_links_creator ON public_links (created_by);

-- Un objet supprimé emporte son lien.
CREATE TRIGGER public_links_recipe_gone AFTER DELETE ON recipes
BEGIN
    DELETE FROM public_links WHERE kind = 'recipe' AND object_id = OLD.id;
END;
CREATE TRIGGER public_links_bottle_gone AFTER DELETE ON cellar_items
BEGIN
    DELETE FROM public_links WHERE kind = 'bottle' AND object_id = OLD.id;
END;
