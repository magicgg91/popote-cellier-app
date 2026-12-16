-- Traduction du contenu : langue du texte d'une recette ou d'une fiche de la cave, et
-- traductions gardées à part de l'original (une par langue), avec leur provenance.

-- Langue du texte saisi ('fr' ou 'en') ; NULL : pas encore connue (déduite au démarrage).
ALTER TABLE recipes ADD COLUMN lang TEXT CHECK (lang IS NULL OR lang IN ('fr', 'en'));
ALTER TABLE cellar_items ADD COLUMN lang TEXT CHECK (lang IS NULL OR lang IN ('fr', 'en'));

-- Une traduction par objet et par langue. `content` reprend la forme des textes traduits
-- (titre, ingrédients, étapes ; ou détails de la fiche). `source_hash` est l'empreinte du
-- texte original traduit : si l'original change, la traduction est « à refaire ».
-- method : 'ai' (faite par l'IA) ou 'manual' (modifiée à la main, jamais remplacée d'office).
CREATE TABLE translations (
    kind          TEXT NOT NULL CHECK (kind IN ('recipe', 'cellar')),
    object_id     INTEGER NOT NULL,
    lang          TEXT NOT NULL CHECK (lang IN ('fr', 'en')),
    source_lang   TEXT NOT NULL CHECK (source_lang IN ('fr', 'en')),
    content       TEXT NOT NULL CHECK (json_valid(content)),
    source_hash   TEXT NOT NULL,
    method        TEXT NOT NULL CHECK (method IN ('ai', 'manual')),
    -- Lecteur qui a traduit (« house », « mine »), pour mémoire.
    reader        TEXT NOT NULL DEFAULT '',
    created_by    INTEGER REFERENCES users (id) ON DELETE SET NULL,
    translated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (kind, object_id, lang)
);

CREATE TRIGGER recipes_translations_delete AFTER DELETE ON recipes BEGIN
    DELETE FROM translations WHERE kind = 'recipe' AND object_id = OLD.id;
END;
CREATE TRIGGER cellar_items_translations_delete AFTER DELETE ON cellar_items BEGIN
    DELETE FROM translations WHERE kind = 'cellar' AND object_id = OLD.id;
END;

-- Traduire automatiquement les nouvelles recettes et fiches du foyer (désactivé par défaut).
ALTER TABLE households ADD COLUMN auto_translate INTEGER NOT NULL DEFAULT 0 CHECK (auto_translate IN (0, 1));
