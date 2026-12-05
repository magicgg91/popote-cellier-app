-- « À racheter » : marque commune au foyer sur une fiche de la cave, jamais envoyée à Listo.
-- NULL : fiche non marquée ; sinon date de la marque (ISO 8601 UTC). La marque s'enlève à la
-- main, ou d'elle-même quand une bouteille de la fiche revient en cave.
ALTER TABLE cellar_items ADD COLUMN rebuy_at TEXT;
CREATE INDEX cellar_items_rebuy ON cellar_items (household_id) WHERE rebuy_at IS NOT NULL;
