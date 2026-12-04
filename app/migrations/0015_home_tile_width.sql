-- Tuiles de l'accueil : la taille unique (petite, large, grande) devient, comme dans Listo,
-- une largeur (moitié ou pleine largeur) et un contenu propre à la tuile.
-- petite → moitié ; large → pleine largeur ; grande → pleine largeur avec plus de contenu.
CREATE TABLE user_tiles_new (
    user_id  INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    position INTEGER NOT NULL,
    tile     TEXT NOT NULL,
    width    TEXT NOT NULL CHECK (width IN ('half', 'full')),
    -- Recette du jour : photo ou compact ; listes : 3 ou 6 éléments ; vide pour les autres.
    content  TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (user_id, tile)
);

INSERT INTO user_tiles_new (user_id, position, tile, width, content)
SELECT
    user_id,
    position,
    tile,
    CASE size WHEN 'small' THEN 'half' ELSE 'full' END,
    CASE
        WHEN tile = 'recipe_of_day' THEN CASE size WHEN 'large' THEN 'photo' ELSE 'compact' END
        WHEN tile IN ('favorites', 'recent', 'stock_soon', 'stock_below') THEN CASE size WHEN 'large' THEN '6' ELSE '3' END
        ELSE ''
    END
FROM user_tiles;

DROP TABLE user_tiles;
ALTER TABLE user_tiles_new RENAME TO user_tiles;
