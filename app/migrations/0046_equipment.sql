-- Équipement nécessaire à une recette (four, mixeur, robot cuiseur…), et celui de la cuisine de chaque foyer.
CREATE TABLE recipe_equipment (
    recipe_id INTEGER NOT NULL REFERENCES recipes (id) ON DELETE CASCADE,
    equipment TEXT NOT NULL,
    PRIMARY KEY (recipe_id, equipment)
);
CREATE INDEX recipe_equipment_by_key ON recipe_equipment (equipment, recipe_id);
-- NULL : rien de déclaré, le foyer est censé tout avoir ; sinon les clés, séparées par des virgules.
ALTER TABLE households ADD COLUMN equipment TEXT;
