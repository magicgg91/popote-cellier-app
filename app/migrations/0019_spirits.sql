-- Phase 4 : niveau d'une bouteille entamée, par quarts (4 pleine, 3 trois quarts,
-- 2 moitié, 1 un quart) ; vide quand il n'a pas été indiqué. Les champs propres aux
-- spiritueux (catégorie, embouteilleur, tourbe…) vivent dans `details`, validés par le code.
ALTER TABLE cellar_bottles ADD COLUMN level INTEGER CHECK (level IS NULL OR level BETWEEN 1 AND 4);
