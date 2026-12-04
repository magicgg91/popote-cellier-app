-- popote: foreign_keys=off
-- Langue de l'interface : « auto » (celle du navigateur), « fr » ou « en ».
-- Jusqu'ici le français était la seule langue, jamais choisie : chacun passe en « auto ».
CREATE TABLE user_settings_new (
    user_id   INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    theme     TEXT NOT NULL DEFAULT 'auto' CHECK (theme IN ('light', 'dark', 'auto')),
    accent    TEXT NOT NULL DEFAULT 'terracotta',
    language  TEXT NOT NULL DEFAULT 'auto' CHECK (language IN ('auto', 'fr', 'en')),
    onboarded INTEGER NOT NULL DEFAULT 0 CHECK (onboarded IN (0, 1))
);

INSERT INTO user_settings_new (user_id, theme, accent, language, onboarded)
    SELECT user_id, theme, accent, 'auto', onboarded FROM user_settings;

DROP TABLE user_settings;
ALTER TABLE user_settings_new RENAME TO user_settings;
