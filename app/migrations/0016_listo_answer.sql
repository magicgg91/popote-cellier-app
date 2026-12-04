-- Réponse de Listo arrivée hors de la session qui a lancé « Connecter Listo »
-- (l'application installée sur un iPhone ouvre Listo dans une fenêtre à part,
-- qui n'a pas sa session). Elle est gardée chiffrée, une minute au plus, jusqu'à
-- ce que Popote, dans la bonne session, termine la connexion.
ALTER TABLE listo_requests ADD COLUMN answer TEXT;
ALTER TABLE listo_requests ADD COLUMN answered_at TEXT;
