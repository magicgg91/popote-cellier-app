-- Un appareil abonné aux notifications suit la session qui l'a enregistré : la déconnexion,
-- « Se déconnecter des autres appareils » ou l'expiration de la session l'arrêtent.
ALTER TABLE push_subscriptions ADD COLUMN session_id TEXT REFERENCES sessions (id) ON DELETE CASCADE;
CREATE INDEX push_subscriptions_session ON push_subscriptions (session_id);
