-- « Quoi de neuf » : la dernière entrée du journal vue dans la page, et la dernière
-- dont le bandeau de l'accueil a été fermé. Les comptes existants partent de 0 :
-- ils verront le bandeau après cette mise à jour ; un nouveau compte reçoit le
-- numéro le plus récent à sa création.
ALTER TABLE user_settings ADD COLUMN changelog_seen INTEGER NOT NULL DEFAULT 0 CHECK (changelog_seen >= 0);
ALTER TABLE user_settings ADD COLUMN changelog_dismissed INTEGER NOT NULL DEFAULT 0 CHECK (changelog_dismissed >= 0);
