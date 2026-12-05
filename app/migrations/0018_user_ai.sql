-- Lecture des étiquettes : chaque personne relie son propre service d'IA (OpenAI, Anthropic,
-- Mistral, Gemini, OpenRouter, ou une adresse compatible OpenAI), avec sa clé, son modèle,
-- son mode de lecture et son plafond mensuel. L'Ollama du serveur reste le modèle de la maison.
-- La clé est chiffrée (contexte propre au compte) : personne d'autre, pas même
-- l'administrateur, ne peut la lire ; seuls ses 4 derniers caractères sont gardés en clair.
CREATE TABLE user_ai (
    user_id       INTEGER PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    -- NULL : aucun service relié.
    provider      TEXT CHECK (provider IN ('openai', 'anthropic', 'mistral', 'gemini', 'openrouter', 'custom')),
    base_url      TEXT NOT NULL DEFAULT '',
    model         TEXT NOT NULL DEFAULT '',
    sealed        TEXT,
    hint          TEXT NOT NULL DEFAULT '',
    mode          TEXT NOT NULL DEFAULT 'house_first' CHECK (mode IN ('house_first', 'house', 'mine', 'off')),
    monthly_limit INTEGER NOT NULL DEFAULT 50 CHECK (monthly_limit BETWEEN 0 AND 10000),
    checked_at    TEXT,
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

-- Lectures faites par le service de chacun, par mois.
CREATE TABLE user_ai_usage (
    user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    month   TEXT NOT NULL CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
    count   INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, month)
);
