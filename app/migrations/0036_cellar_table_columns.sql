-- Colonnes de la table de la cave (ordinateur), choisies par la personne pour chaque type :
-- objet JSON { type: [colonnes] } ; un type absent garde les colonnes par défaut.
ALTER TABLE cellar_user ADD COLUMN table_columns TEXT NOT NULL DEFAULT '{}';
