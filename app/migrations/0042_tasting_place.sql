-- Lieu d'une dégustation (restaurant, chez des amis…), facultatif. Sert surtout aux vins et
-- spiritueux goûtés ailleurs : une fiche de la cave qui n'a jamais eu de bouteille.
ALTER TABLE cellar_tastings ADD COLUMN place TEXT NOT NULL DEFAULT '';
