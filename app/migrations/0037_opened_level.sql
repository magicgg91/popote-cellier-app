-- Le niveau d'une bouteille se règle directement ; l'entame en découle. Une bouteille déjà
-- entamée sans niveau connu passe à ¾.
UPDATE cellar_bottles SET level = 3 WHERE status = 'opened' AND level IS NULL;
