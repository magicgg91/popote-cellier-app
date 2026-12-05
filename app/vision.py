"""Lecture d'une étiquette de bouteille par un modèle de vision.

Deux lecteurs possibles pour chaque personne :

- le modèle de la maison : un serveur Ollama, réglé par l'administrateur dans Réglages ›
  Connexions (POPOTE_OLLAMA_URL et POPOTE_OLLAMA_MODEL ne donnent qu'une valeur de départ),
  commun à tous ;
- son propre service d'IA, relié dans Réglages › Connexions : OpenAI (ChatGPT), Anthropic
  (Claude), Mistral, Google Gemini, OpenRouter, ou une adresse libre compatible OpenAI
  (Ollama sur son ordinateur, LM Studio…). Tous sauf Anthropic parlent le protocole
  d'OpenAI (`/chat/completions`) ; Anthropic garde son SDK officiel.

Le mode, choisi par chacun, dit lequel servir :

- house_first : le modèle de la maison, puis son service s'il échoue ou ne trouve pas de nom ;
- house : le modèle de la maison seulement (rien ne sort de chez soi) ;
- mine : son service seulement ;
- off : pas de lecture.

La clé est chiffrée dans la base avec un contexte propre au compte : personne d'autre,
pas même l'administrateur, ne peut la lire, et elle n'est jamais renvoyée au navigateur
(4 derniers caractères seulement). Changer de service ou d'adresse sans donner de clé
efface l'ancienne : une clé n'est jamais envoyée à une autre adresse que la sienne.
Les lectures par son service sont comptées par mois et plafonnées par la personne.

Rien n'est enregistré ici : la lecture donne un brouillon de fiche, avec la
provenance de chaque champ (lu sur l'étiquette ou déduit, et une confiance),
que la personne relit avant d'ajouter la bouteille.
"""

from __future__ import annotations

import base64
import json
import sqlite3
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

import httpx

from . import cellar
from .config import Settings
from .sealing import Sealer

MODES = ("house_first", "house", "mine", "off")
DEFAULT_MODE = "house_first"
DEFAULT_LIMIT = 50
MAX_LIMIT = 10_000
OLLAMA_TIMEOUT = 180.0
REMOTE_TIMEOUT = 120.0
CHECK_TIMEOUT = 15.0
# Services proposés : adresse de l'API et modèle suggéré (modifiable). « custom » : adresse libre.
PROVIDERS = {
    "openai": {"name": "OpenAI (ChatGPT)", "short": "ChatGPT", "url": "https://api.openai.com/v1", "model": "gpt-5-mini"},
    "anthropic": {"name": "Anthropic (Claude)", "short": "Claude", "url": "https://api.anthropic.com", "model": "claude-opus-5-5"},
    "mistral": {"name": "Mistral", "short": "Mistral", "url": "https://api.mistral.ai/v1", "model": "mistral-medium-latest"},
    "gemini": {"name": "Google Gemini", "short": "Gemini", "url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-2.5-flash"},
    "openrouter": {"name": "OpenRouter", "short": "OpenRouter", "url": "https://openrouter.ai/api/v1", "model": "openai/gpt-5-mini"},
    "custom": {"name": "", "url": "", "model": ""},
}
DEFAULT_OLLAMA_MODEL = "qwen2.5vl"
# Anciens réglages de l'administrateur (avant la lecture par compte), repris une fois au démarrage.
LEGACY_KEY_CONTEXT = "vision:claude-key"
LEGACY_MODES = {"local_first": "house_first", "local": "house", "claude": "mine", "off": "off"}
FIELDS = (
    "name", "producer", "appellation", "region", "country", "vintage", "color", "abv", "volume_cl",
    "grapes", "subtype", "age", "drink_from", "drink_until",
)

PROMPT = """You read the label of a bottle (wine or spirit) from a photo.
Identify the bottle type: wine, whisky, rum, gin, or other_spirit (cognac, armagnac, calvados, vodka, liqueur...).
For each field, give:
- value: the text as it should be stored, or an empty string when unknown;
- printed: true only if the value is printed on the label you see;
- sure: true only if you are confident the value is right.
Fields:
- name: the cuvée or the product name (without the producer), e.g. "Les Grandes Terres";
- producer: estate, château, distillery or brand;
- appellation: wine appellation (AOC, DOC...), empty for spirits;
- region, country: in French (e.g. "Bourgogne", "France", "Écosse");
- vintage: four-digit year, empty if none (non-vintage wines, most spirits);
- color: for wine only, one of red, white, rose, sparkling, sweet, orange;
- abv: alcohol by volume as a number, e.g. "13.5";
- volume_cl: bottle size in centilitres, e.g. "75";
- grapes: comma-separated grape varieties;
- subtype: for other_spirit only, its kind in French (e.g. "Calvados");
- age: age statement of a spirit in years, e.g. "12";
- drink_from, drink_until: for wine only, the years of the drinking window. They are rarely printed:
  you may deduce them from the appellation, colour and vintage (printed false, sure false).
Never invent a printed value. Answer with the JSON object only."""

FIELD_SCHEMA = {
    "type": "object",
    "properties": {"value": {"type": "string"}, "printed": {"type": "boolean"}, "sure": {"type": "boolean"}},
    "required": ["value", "printed", "sure"],
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": list(cellar.TYPES)},
        **{field: FIELD_SCHEMA for field in FIELDS},
    },
    "required": ["type", *FIELDS],
    "additionalProperties": False,
}


class VisionError(Exception):
    """Lecture impossible, expliquée par un code (traduit dans l'interface) et un statut HTTP."""

    def __init__(self, code: str, status: int = 503):
        super().__init__(code)
        self.code = code
        self.status = status


# --- Modèle de la maison (administrateur)


def _setting(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def _put_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", (key, value),
    )


def house(conn: sqlite3.Connection, settings: Settings) -> dict:
    """Adresse et modèle du serveur Ollama de la maison : ceux réglés dans l'interface, sinon
    ceux des variables d'environnement (valeur de départ). Adresse vide : pas de modèle de la maison."""
    url = _setting(conn, "ollama_url")
    model = _setting(conn, "ollama_model")
    return {
        "url": settings.ollama_url if url is None else url,
        "model": (settings.ollama_model if model is None else model) or DEFAULT_OLLAMA_MODEL,
    }


def house_status(conn: sqlite3.Connection, settings: Settings) -> dict:
    current = house(conn, settings)
    return {
        **current, "configured": bool(current["url"]), "checked_at": _setting(conn, "ollama_checked_at"),
        "from_env": _setting(conn, "ollama_url") is None and bool(settings.ollama_url),
    }


def update_house(conn: sqlite3.Connection, changes: dict) -> None:
    """Règle l'adresse ("" : plus de modèle de la maison) et le modèle du serveur Ollama."""
    url = changes.get("url")
    if url is not None:
        url = clean_url(url) if url.strip() else ""
    model = changes.get("model")
    if model is not None:
        model = clean_model(model)
    if url is not None:
        _put_setting(conn, "ollama_url", url)
        conn.execute("DELETE FROM app_settings WHERE key = 'ollama_checked_at'")
    if model is not None:
        _put_setting(conn, "ollama_model", model)


def check_house(conn: sqlite3.Connection, settings: Settings) -> dict:
    """Vérifie que le serveur Ollama répond, et que le modèle y est installé."""
    current = house(conn, settings)
    if not current["url"]:
        raise VisionError("vision_house_missing", 409)
    try:
        response = httpx.get(f"{current['url']}/api/tags", timeout=CHECK_TIMEOUT)
        response.raise_for_status()
        names = [str(m.get("name", "")) for m in response.json().get("models", [])]
    except (httpx.HTTPError, ValueError, AttributeError, TypeError) as error:
        raise VisionError("vision_local_failed") from error
    _put_setting(conn, "ollama_checked_at", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    wanted = current["model"]
    found = any(name == wanted or name.split(":")[0] == wanted.split(":")[0] and ":" not in wanted for name in names)
    return {"ok": True, "model_found": found, "models": names[:50]}


# --- Réglages de la personne


def _month(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


def _context(user_id: int) -> str:
    return f"ai-key:{user_id}"


def _row(conn: sqlite3.Connection, user_id: int):
    return conn.execute("SELECT * FROM user_ai WHERE user_id = ?", (user_id,)).fetchone()


def used(conn: sqlite3.Connection, user_id: int, now: datetime | None = None) -> int:
    row = conn.execute("SELECT count FROM user_ai_usage WHERE user_id = ? AND month = ?", (user_id, _month(now))).fetchone()
    return row["count"] if row else 0


def _count(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(
        "INSERT INTO user_ai_usage (user_id, month, count) VALUES (?, ?, 1)"
        " ON CONFLICT (user_id, month) DO UPDATE SET count = count + 1",
        (user_id, _month()),
    )


def _key(conn: sqlite3.Connection, sealer: Sealer, user_id: int, row=None) -> str:
    row = row if row is not None else _row(conn, user_id)
    if row is None or not row["sealed"]:
        return ""
    try:
        return sealer.open(row["sealed"], _context(user_id)).decode()
    except Exception:
        # Clé maîtresse changée ou valeur abîmée : comme s'il n'y avait pas de clé.
        return ""


def service_name(row) -> str:
    """Nom affiché du service : celui du fournisseur, ou l'hôte d'une adresse libre."""
    if row is None or not row["provider"]:
        return ""
    if row["provider"] == "custom":
        return urlsplit(row["base_url"]).hostname or row["base_url"]
    return PROVIDERS[row["provider"]]["name"]


def service_short(row) -> str:
    """Nom court du service pour les phrases de l'interface (« Seulement Claude ») : le produit,
    ou l'hôte d'une adresse libre."""
    if row is None or not row["provider"]:
        return ""
    if row["provider"] == "custom":
        return service_name(row)
    return PROVIDERS[row["provider"]]["short"]


def _url(row) -> str:
    return row["base_url"] if row["provider"] == "custom" else PROVIDERS[row["provider"]]["url"]


def _ready(conn: sqlite3.Connection, sealer: Sealer, user_id: int, row) -> bool:
    """Son service est utilisable : relié, avec un modèle, une clé (sauf adresse libre) et un plafond."""
    if row is None or not row["provider"] or not row["model"] or row["monthly_limit"] <= 0:
        return False
    return row["provider"] == "custom" or bool(_key(conn, sealer, user_id, row))


def _mode(row) -> str:
    return row["mode"] if row is not None else DEFAULT_MODE


def _readers(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int) -> list[str]:
    """Lecteurs à essayer, dans l'ordre, selon le mode de la personne et ce qui est relié."""
    row = _row(conn, user_id)
    house_ = ["house"] if house(conn, settings)["url"] else []
    mine = ["mine"] if _ready(conn, sealer, user_id, row) else []
    return {"house_first": house_ + mine, "house": house_, "mine": mine, "off": []}[_mode(row)]


def status(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int) -> dict:
    """Réglages de la personne (jamais la clé elle-même)."""
    row = _row(conn, user_id)
    key = _key(conn, sealer, user_id, row)
    provider = row["provider"] if row is not None else None
    home = house(conn, settings)
    return {
        "provider": provider,
        "service": service_name(row),
        "service_short": service_short(row),
        "base_url": row["base_url"] if provider == "custom" else "",
        "model": row["model"] if provider else "",
        "key_set": bool(key),
        # Les quatre derniers caractères seulement, pour reconnaître la clé.
        "key_hint": row["hint"] if key else "",
        "checked_at": row["checked_at"] if provider else None,
        "mode": _mode(row),
        "modes": list(MODES),
        "limit": row["monthly_limit"] if row is not None else DEFAULT_LIMIT,
        "used": used(conn, user_id),
        "ready": _ready(conn, sealer, user_id, row),
        "available": bool(_readers(conn, settings, sealer, user_id)),
        "house": {"configured": bool(home["url"]), "model": home["model"] if home["url"] else ""},
        "providers": [{"id": pid, "name": info["name"], "model": info["model"]} for pid, info in PROVIDERS.items()],
    }


def available(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int) -> dict:
    """Ce que voit la personne en ajoutant une bouteille : la lecture est-elle possible, et vers quel service part la photo ?"""
    readers = _readers(conn, settings, sealer, user_id)
    service = service_name(_row(conn, user_id)) if "mine" in readers else ""
    return {"available": bool(readers), "remote": bool(service), "service": service}


def clean_url(value: str) -> str:
    url = (value or "").strip().rstrip("/")
    parts = urlsplit(url)
    if (
        len(url) > 300 or parts.scheme not in ("http", "https") or not parts.hostname
        or parts.username or parts.password or parts.query or parts.fragment or not url.isprintable()
    ):
        raise VisionError("vision_url_invalid", 422)
    return url


def clean_key(value: str) -> str:
    key = (value or "").strip()
    if not 8 <= len(key) <= 300 or not key.isprintable() or any(c.isspace() for c in key):
        raise VisionError("vision_key_invalid", 422)
    return key


def clean_model(value: str) -> str:
    model = (value or "").strip()
    if not 1 <= len(model) <= 120 or not model.isprintable() or any(c.isspace() for c in model):
        raise VisionError("vision_model_invalid", 422)
    return model


def update(conn: sqlite3.Connection, sealer: Sealer, user_id: int, changes: dict) -> None:
    """Change le service (provider "" : le retirer), l'adresse, le modèle, la clé ("" : la retirer),
    le mode ou le plafond. Un autre service ou une autre adresse sans nouvelle clé efface l'ancienne."""
    row = _row(conn, user_id)
    current = dict(row) if row is not None else {
        "provider": None, "base_url": "", "model": "", "sealed": None, "hint": "", "mode": DEFAULT_MODE,
        "monthly_limit": DEFAULT_LIMIT, "checked_at": None,
    }
    new = dict(current)
    if "mode" in changes:
        if changes["mode"] not in MODES:
            raise VisionError("vision_mode_invalid", 422)
        new["mode"] = changes["mode"]
    if "limit" in changes:
        value = changes["limit"]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_LIMIT:
            raise VisionError("vision_limit_invalid", 422)
        new["monthly_limit"] = value
    if "provider" in changes:
        provider = changes["provider"] or None
        if provider is not None and provider not in PROVIDERS:
            raise VisionError("vision_provider_invalid", 422)
        new["provider"] = provider
        if provider != current["provider"]:
            new["model"] = PROVIDERS[provider]["model"] if provider else ""
            new["base_url"] = ""
    if new["provider"] == "custom":
        if "base_url" in changes:
            new["base_url"] = clean_url(changes["base_url"])
        if not new["base_url"]:
            raise VisionError("vision_url_invalid", 422)
    if new["provider"] and changes.get("model") is not None:
        new["model"] = clean_model(changes["model"])
    if new["provider"] and not new["model"]:
        raise VisionError("vision_model_invalid", 422)
    # Une clé ne suit jamais un changement de service ou d'adresse.
    if (new["provider"], new["base_url"]) != (current["provider"], current["base_url"]):
        new["sealed"], new["hint"], new["checked_at"] = None, "", None
    key = changes.get("api_key")
    if key is not None and new["provider"]:
        if key.strip():
            key = clean_key(key)
            new["sealed"], new["hint"], new["checked_at"] = sealer.seal(key.encode(), _context(user_id)), key[-4:], None
        else:
            new["sealed"], new["hint"], new["checked_at"] = None, "", None
    if not new["provider"]:
        new.update(base_url="", model="", sealed=None, hint="", checked_at=None)
    conn.execute(
        "INSERT INTO user_ai (user_id, provider, base_url, model, sealed, hint, mode, monthly_limit, checked_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (user_id) DO UPDATE SET provider = excluded.provider, base_url = excluded.base_url, model = excluded.model,"
        " sealed = excluded.sealed, hint = excluded.hint, mode = excluded.mode, monthly_limit = excluded.monthly_limit,"
        " checked_at = excluded.checked_at, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (user_id, new["provider"], new["base_url"], new["model"], new["sealed"], new["hint"], new["mode"], new["monthly_limit"], new["checked_at"]),
    )


def check(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> dict:
    """Vérifie que le service accepte la clé, par la liste des modèles (gratuite, sans photo).
    Dit aussi si le modèle choisi y figure (None : le service ne le dit pas)."""
    row = _row(conn, user_id)
    if row is None or not row["provider"]:
        raise VisionError("vision_no_service", 409)
    key = _key(conn, sealer, user_id, row)
    if row["provider"] != "custom" and not key:
        raise VisionError("vision_key_missing", 409)
    models = list_models(row["provider"], _url(row), key)
    conn.execute("UPDATE user_ai SET checked_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE user_id = ?", (user_id,))
    return {"ok": True, "model_found": (row["model"] in models) if models else None}


# --- Reprise des anciens réglages de l'administrateur


def adopt_legacy(conn: sqlite3.Connection, sealer: Sealer) -> bool:
    """Avant la lecture par compte, l'administrateur réglait une clé Claude pour tous : elle passe
    sur le compte du plus ancien administrateur actif, avec son mode et son plafond. Une fois."""
    rows = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM app_settings WHERE key LIKE 'vision\\_%' ESCAPE '\\'")}
    if not rows:
        return False
    admin = conn.execute("SELECT id FROM users WHERE is_admin = 1 AND active = 1 ORDER BY id LIMIT 1").fetchone()
    key = ""
    if rows.get("vision_claude_key"):
        try:
            key = sealer.open(rows["vision_claude_key"], LEGACY_KEY_CONTEXT).decode()
        except Exception:
            key = ""
    conn.execute("BEGIN IMMEDIATE")
    try:
        if admin is not None and key and _row(conn, admin["id"]) is None:
            limit = rows.get("vision_claude_limit", "")
            update(conn, sealer, admin["id"], {
                "provider": "anthropic", "api_key": key,
                "mode": LEGACY_MODES.get(rows.get("vision_mode", ""), DEFAULT_MODE),
                "limit": min(int(limit), MAX_LIMIT) if limit.isdigit() else DEFAULT_LIMIT,
            })
        conn.execute("DELETE FROM app_settings WHERE key LIKE 'vision\\_%' ESCAPE '\\'")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return True


# --- Appels aux modèles (remplacés dans les tests)


def ask_ollama(url: str, model: str, image_b64: str) -> dict:
    try:
        response = httpx.post(
            f"{url}/api/chat",
            json={
                "model": model,
                "messages": [{"role": "user", "content": PROMPT, "images": [image_b64]}],
                "stream": False,
                "format": SCHEMA,
                "options": {"temperature": 0},
            },
            timeout=OLLAMA_TIMEOUT,
        )
        response.raise_for_status()
        return json.loads(response.json()["message"]["content"])
    except (httpx.HTTPError, KeyError, ValueError, TypeError) as error:
        raise VisionError("vision_local_failed") from error


def _json_text(text: str) -> dict:
    """Réponse JSON d'un modèle, parfois entourée d'un bloc de code."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").removeprefix("json").strip()
    value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError("objet attendu")
    return value


def _remote_error(status: int) -> VisionError:
    if status in (401, 403):
        return VisionError("vision_key_rejected")
    if status == 429:
        return VisionError("vision_busy")
    if status == 404:
        return VisionError("vision_model_unknown")
    return VisionError("vision_remote_failed")


def ask_openai(url: str, key: str, model: str, image_b64: str) -> dict:
    """Protocole d'OpenAI (`/chat/completions`), parlé par OpenAI, Mistral, Gemini, OpenRouter,
    Ollama, LM Studio… Réponse demandée au format du schéma ; un service qui ne connaît pas ce
    format reçoit une seconde demande en JSON simple."""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    message = {"role": "user", "content": [
        {"type": "text", "text": PROMPT},
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
    ]}
    formats = (
        {"type": "json_schema", "json_schema": {"name": "bottle_label", "schema": SCHEMA, "strict": True}},
        {"type": "json_object"},
    )
    for attempt, response_format in enumerate(formats):
        try:
            response = httpx.post(
                f"{url}/chat/completions",
                json={"model": model, "messages": [message], "response_format": response_format},
                headers=headers, timeout=REMOTE_TIMEOUT,
            )
        except httpx.HTTPError as error:
            raise VisionError("vision_remote_failed") from error
        if response.status_code == 400 and attempt == 0:
            continue
        if response.status_code >= 400:
            raise _remote_error(response.status_code)
        try:
            return _json_text(response.json()["choices"][0]["message"]["content"])
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as error:
            raise VisionError("vision_remote_failed") from error
    raise VisionError("vision_remote_failed")


def ask_claude(key: str, model: str, image_b64: str) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=key, timeout=REMOTE_TIMEOUT, max_retries=1)
    try:
        response = client.messages.create(
            model=model,
            max_tokens=8000,
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
                    {"type": "text", "text": PROMPT},
                ],
            }],
        )
    except anthropic.AuthenticationError as error:
        raise VisionError("vision_key_rejected") from error
    except anthropic.NotFoundError as error:
        raise VisionError("vision_model_unknown") from error
    except anthropic.RateLimitError as error:
        raise VisionError("vision_busy") from error
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
        raise VisionError("vision_remote_failed") from error
    if response.stop_reason == "refusal":
        raise VisionError("vision_remote_failed")
    text = next((block.text for block in response.content if block.type == "text"), "")
    try:
        return _json_text(text)
    except ValueError as error:
        raise VisionError("vision_remote_failed") from error


def list_models(provider: str, url: str, key: str) -> list[str]:
    """Modèles que le service propose à cette clé (une clé refusée lève vision_key_rejected)."""
    if provider == "anthropic":
        import anthropic

        client = anthropic.Anthropic(api_key=key, timeout=CHECK_TIMEOUT, max_retries=0)
        try:
            return [model.id for model in client.models.list(limit=1000)]
        except anthropic.AuthenticationError as error:
            raise VisionError("vision_key_rejected") from error
        except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
            raise VisionError("vision_remote_failed") from error
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        response = httpx.get(f"{url}/models", headers=headers, timeout=CHECK_TIMEOUT)
    except httpx.HTTPError as error:
        raise VisionError("vision_remote_failed") from error
    if response.status_code >= 400:
        raise _remote_error(response.status_code)
    try:
        return [str(model.get("id", "")).removeprefix("models/") for model in response.json().get("data", [])]
    except (ValueError, AttributeError, TypeError):
        return []


# --- Lecture


def _confidence(field: dict) -> str:
    printed, sure = bool(field.get("printed")), bool(field.get("sure"))
    if printed and sure:
        return "high"
    return "medium" if printed or sure else "low"


def _number(text: str) -> float | None:
    cleaned = text.replace(",", ".").replace("%", "").replace("cl", "").replace("vol", "").replace("°", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def draft(answer: dict, reader: str) -> dict:
    """Brouillon de fiche tiré de la réponse du modèle : chaque valeur est vérifiée une à une,
    une valeur refusée est simplement laissée de côté."""
    item_type = answer.get("type") if answer.get("type") in cellar.TYPES else "wine"
    fields: dict = {"type": item_type, "details": {}}
    origin: dict = {}
    bottle: dict = {}

    def raw(name: str) -> dict:
        value = answer.get(name)
        return value if isinstance(value, dict) else {}

    def keep(name: str, value, into: dict, key: str | None = None) -> None:
        key = key or name
        into[key] = value
        origin[key] = {"source": "label", "method": "read" if raw(name).get("printed") else "deduced", "confidence": _confidence(raw(name)), "reader": reader}

    def text(name: str) -> str:
        return " ".join(str(raw(name).get("value") or "").split())

    for name in ("name", "producer", "region", "country"):
        value = text(name)[:120 if name in ("name", "producer") else 60]
        if value:
            keep(name, value, fields)
    if item_type == "other_spirit" and text("subtype"):
        keep("subtype", text("subtype")[:60], fields)
    for name, low, high in (("vintage", 1800, 2200),):
        number = _number(text(name))
        if number is not None and number.is_integer() and low <= number <= high:
            keep(name, int(number), fields)
    abv = _number(text("abv"))
    if abv is not None and 0 < abv <= 100:
        keep("abv", round(abv, 1), fields)
    volume = _number(text("volume_cl"))
    if volume is not None and 1 <= volume <= 3000:
        bottle["volume_ml"] = int(round(volume * 10))
    details: dict = {}
    if item_type == "wine":
        if text("appellation"):
            details["appellation"] = text("appellation")[:120]
        if text("color") in cellar.COLORS:
            details["color"] = text("color")
        if text("grapes"):
            details["grapes"] = [g.strip() for g in text("grapes").split(",") if g.strip()][:30]
        for name in ("drink_from", "drink_until"):
            number = _number(text(name))
            if number is not None and number.is_integer() and 1800 <= number <= 2300:
                details[name] = int(number)
        if details.get("drink_from") and details.get("drink_until") and details["drink_from"] > details["drink_until"]:
            details.pop("drink_from")
            details.pop("drink_until")
    else:
        age = _number(text("age"))
        if age is not None and age.is_integer() and 0 < age <= 100:
            details["age"] = int(age)
    for key, value in details.items():
        keep(key, value, fields["details"])
    # Dernière vérification par les règles de la cave ; le nom peut manquer (à saisir).
    try:
        cellar.clean_details(item_type, fields["details"])
    except cellar.CellarError:
        fields["details"] = {}
        origin = {k: v for k, v in origin.items() if k not in details}
    return {"fields": fields, "origin": origin, "bottle": bottle}


def read(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, user_id: int, image: bytes) -> dict:
    """Lit l'étiquette (photo en JPEG) avec le premier lecteur qui donne un nom ; en mode
    house_first, le service de la personne n'est appelé que si le modèle de la maison échoue
    ou ne trouve pas de nom."""
    row = _row(conn, user_id)
    if _mode(row) == "off":
        raise VisionError("vision_off", 409)
    readers = _readers(conn, settings, sealer, user_id)
    if not readers:
        raise VisionError("vision_unavailable", 409)
    image_b64 = base64.b64encode(image).decode()
    started = time.monotonic()
    last: VisionError | None = None
    result = None
    tried = []
    for reader in readers:
        if reader == "mine":
            if used(conn, user_id) >= row["monthly_limit"]:
                last = last or VisionError("vision_limit_reached", 429)
                continue
            _count(conn, user_id)
        tried.append(reader)
        try:
            if reader == "house":
                home = house(conn, settings)
                answer = ask_ollama(home["url"], home["model"], image_b64)
            elif row["provider"] == "anthropic":
                answer = ask_claude(_key(conn, sealer, user_id, row), row["model"], image_b64)
            else:
                answer = ask_openai(_url(row), _key(conn, sealer, user_id, row), row["model"], image_b64)
        except VisionError as error:
            last = error
            continue
        result = draft(answer, reader)
        result["reader"] = reader
        result["service"] = service_name(row) if reader == "mine" else ""
        if result["fields"].get("name") or reader == readers[-1]:
            break
    if result is None:
        raise last or VisionError("vision_unavailable", 409)
    result["seconds"] = round(time.monotonic() - started, 1)
    result["fallback"] = len(tried) > 1
    return result
