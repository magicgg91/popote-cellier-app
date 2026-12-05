-- Envois à Listo gardés quand Listo ne répond pas : ils repartent tout seuls, 7 jours au plus.
-- items : JSON [{name, quantity, list_id, key}] ; list_id vide = liste habituelle du produit,
-- choisie au moment du nouvel essai. Un envoi abandonné reste signalé jusqu'à ce qu'on le masque.
CREATE TABLE listo_outbox (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    items      TEXT NOT NULL CHECK (json_valid(items) AND json_type(items) = 'array'),
    status     TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'abandoned')),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    tried_at   TEXT,
    error      TEXT NOT NULL DEFAULT ''
);
CREATE INDEX listo_outbox_user ON listo_outbox (user_id, status);
