-- Nutrition des recettes : calories et apports calculés avec la table Ciqual (ANSES),
-- livrée avec l'application (app/data/ciqual.csv), ou valeurs données par le site importé.

-- Aliment retenu pour un ingrédient, pour toute la maison (les recettes sont communes).
-- ingredient_key : forme de comparaison du nom (sans accents, au singulier).
-- food_code : code de l'aliment dans la table ; NULL : « ne pas compter » (eau, décor…).
-- piece_grams : poids d'une pièce ou d'une mesure comptée (1 gousse = 5 g) ; NULL : celui de l'aliment.
CREATE TABLE nutrition_links (
    ingredient_key TEXT PRIMARY KEY CHECK (length(ingredient_key) BETWEEN 1 AND 120),
    food_code      TEXT CHECK (food_code IS NULL OR length(food_code) BETWEEN 1 AND 12),
    piece_grams    REAL CHECK (piece_grams IS NULL OR (piece_grams > 0 AND piece_grams <= 100000)),
    updated_by     INTEGER REFERENCES users (id) ON DELETE SET NULL,
    updated_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Valeurs données par le site d'une recette importée (schema.org NutritionInformation),
-- par personne ; leur provenance est dans recipe_provenance (champ « nutrition »).
-- use_computed : la personne a choisi « Utiliser le calcul de Popote ».
CREATE TABLE recipe_nutrition (
    recipe_id    INTEGER PRIMARY KEY REFERENCES recipes (id) ON DELETE CASCADE,
    kcal         REAL CHECK (kcal IS NULL OR kcal >= 0),
    protein      REAL CHECK (protein IS NULL OR protein >= 0),
    carbs        REAL CHECK (carbs IS NULL OR carbs >= 0),
    sugars       REAL CHECK (sugars IS NULL OR sugars >= 0),
    fat          REAL CHECK (fat IS NULL OR fat >= 0),
    sat_fat      REAL CHECK (sat_fat IS NULL OR sat_fat >= 0),
    fibre        REAL CHECK (fibre IS NULL OR fibre >= 0),
    salt         REAL CHECK (salt IS NULL OR salt >= 0),
    use_computed INTEGER NOT NULL DEFAULT 0 CHECK (use_computed IN (0, 1))
);

-- Afficher la nutrition sur les recettes : choix de chaque personne, désactivé par défaut.
ALTER TABLE user_settings ADD COLUMN show_nutrition INTEGER NOT NULL DEFAULT 0 CHECK (show_nutrition IN (0, 1));
