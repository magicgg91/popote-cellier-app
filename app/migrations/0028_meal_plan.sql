-- Planning des repas : commun au foyer, chaque membre le lit et le modifie.
-- Une case par jour et par moment ; une recette, ou un repas libre (label seul).
CREATE TABLE meal_plan (
    id           INTEGER PRIMARY KEY,
    household_id INTEGER NOT NULL REFERENCES households (id) ON DELETE CASCADE,
    day          TEXT NOT NULL CHECK (day GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    moment       TEXT NOT NULL CHECK (moment IN ('breakfast', 'lunch', 'snack', 'dinner')),
    recipe_id    INTEGER REFERENCES recipes (id) ON DELETE SET NULL,
    -- Repas libre : ce qui est prévu. Pour une recette : son titre, gardé si elle est supprimée.
    label        TEXT NOT NULL DEFAULT '' CHECK (length(label) <= 100),
    servings     INTEGER CHECK (servings BETWEEN 1 AND 100),
    -- Date locale où le repas a été cuisiné (AAAA-MM-JJ), sinon NULL.
    cooked_on    TEXT CHECK (cooked_on GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    -- Entrée « cuisinée le » ajoutée avec ; si elle est retirée, le repas redevient prévu.
    cooked_entry INTEGER REFERENCES recipe_cooked (id) ON DELETE SET NULL,
    created_by   INTEGER REFERENCES users (id) ON DELETE SET NULL,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (household_id, day, moment)
);
CREATE INDEX meal_plan_recipe ON meal_plan (recipe_id);

-- Une recette supprimée : le repas garde son titre et devient un repas libre, cuisiné ou non
-- (le lien vers l'historique, effacé avec la recette, est coupé avant).
CREATE TRIGGER meal_plan_recipe_deleted BEFORE DELETE ON recipes
BEGIN
    UPDATE meal_plan SET label = substr(OLD.title, 1, 100), cooked_entry = NULL WHERE recipe_id = OLD.id;
END;

-- L'entrée « cuisinée le » retirée (annuler, historique) : le repas redevient prévu.
CREATE TRIGGER meal_plan_cooked_deleted BEFORE DELETE ON recipe_cooked
BEGIN
    UPDATE meal_plan SET cooked_on = NULL, cooked_entry = NULL WHERE cooked_entry = OLD.id;
END;

-- Réglages du planning, par personne : foyer affiché et moments de la journée montrés.
CREATE TABLE planning_user (
    user_id      INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    household_id INTEGER REFERENCES households (id) ON DELETE SET NULL,
    -- Liste séparée par des virgules, dans l'ordre de la journée.
    moments      TEXT NOT NULL DEFAULT 'lunch,dinner'
);
