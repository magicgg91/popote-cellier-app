-- Notifications par personne : ce qui demande son attention (stock, cave, Listo).
-- Une notification vit tant que sa raison existe : quand le produit repasse au-dessus du seuil
-- ou que la bouteille est bue, elle disparaît. key la rend unique par raison (ex. « stock_low:12 ») ;
-- params : données pour le texte, traduit à l'affichage.
CREATE TABLE notifications (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    key        TEXT NOT NULL,
    params     TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(params)),
    created_at TEXT NOT NULL,
    read_at    TEXT,
    -- Date de l'envoi dans un résumé du téléphone : une notification n'y figure qu'une fois.
    pushed_at  TEXT,
    UNIQUE (user_id, key)
);

-- Réglages de chaque personne. kinds : JSON {type: vrai/faux}, seulement ce qui diffère du défaut.
-- timezone : fuseau de l'appareil (ex. Europe/Paris), pour l'heure du résumé ; vide : celui du serveur.
-- digest_on : date locale du dernier résumé envoyé (un par jour au plus).
CREATE TABLE notification_settings (
    user_id     INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    kinds       TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(kinds) AND json_type(kinds) = 'object'),
    digest_hour INTEGER NOT NULL DEFAULT 8 CHECK (digest_hour BETWEEN 0 AND 23),
    timezone    TEXT NOT NULL DEFAULT '',
    digest_on   TEXT
);

-- Appareils qui reçoivent les notifications du téléphone (Web Push) : adresse du service
-- de notification du navigateur et clés de chiffrement propres à cet appareil.
CREATE TABLE push_subscriptions (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    endpoint   TEXT NOT NULL UNIQUE,
    p256dh     TEXT NOT NULL,
    auth       TEXT NOT NULL,
    created_at TEXT NOT NULL,
    sent_at    TEXT,
    failures   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX push_subscriptions_user ON push_subscriptions (user_id);
