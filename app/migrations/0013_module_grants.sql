-- Fonctions autorisées par compte, réglées par l'admin (sur le modèle de Listo).
-- Sans ligne : autorisé. Un module non autorisé disparaît des écrans de la personne et ses
-- routes lui sont refusées ; rien n'est effacé. Un admin a toujours tous les modules.
CREATE TABLE user_module_grants (
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    module  TEXT NOT NULL,
    allowed INTEGER NOT NULL CHECK (allowed IN (0, 1)),
    PRIMARY KEY (user_id, module)
);
