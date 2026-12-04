-- Nom envoyé à Listo quand la personne l'a changé (« Oignons » pour « Oignon émincé ») :
-- proposé d'office au prochain envoi du même produit. Vide : le nom d'origine.
-- list_id vide : liste oubliée (supprimée côté Listo), le nom changé reste retenu.
ALTER TABLE listo_last_lists ADD COLUMN sent_name TEXT NOT NULL DEFAULT '' CHECK (length(sent_name) <= 100);
