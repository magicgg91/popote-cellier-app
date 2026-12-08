-- Bouteille reçue en cadeau : pas de prix, la date d'achat devient la date de réception
-- et « offerte par » remplace le lieu d'achat (facultatif).
ALTER TABLE cellar_bottles ADD COLUMN gift INTEGER NOT NULL DEFAULT 0 CHECK (gift IN (0, 1));
ALTER TABLE cellar_bottles ADD COLUMN gift_from TEXT NOT NULL DEFAULT '';
