"""Lecture d'une étiquette de bouteille par un modèle de vision.

Deux lecteurs : un modèle local servi par Ollama (POPOTE_OLLAMA_URL), et Claude
(API d'Anthropic) si l'administrateur a donné une clé. Le mode, choisi par
l'administrateur, dit lequel servir :

- local_first : le modèle local, et Claude en secours s'il échoue ou ne trouve pas de nom ;
- local : le modèle local seulement (rien ne sort de chez soi) ;
- claude : Claude seulement ;
- off : pas de lecture.

La clé de Claude est chiffrée dans la base (`app_settings`), jamais dans une variable.
Les lectures par Claude sont comptées par mois (`vision_usage`) et plafonnées.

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

import httpx

from . import cellar
from .config import Settings
from .sealing import Sealer

MODES = ("local_first", "local", "claude", "off")
DEFAULT_MODE = "local_first"
DEFAULT_LIMIT = 50
MAX_LIMIT = 10_000
KEY_CONTEXT = "vision:claude-key"
OLLAMA_TIMEOUT = 180.0
CLAUDE_TIMEOUT = 120.0
# Champs demandés au modèle ; chacun revient avec sa valeur, s'il est imprimé et si le modèle en est sûr.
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


# --- Réglages de l'administrateur


def _get(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else None


def _put(conn: sqlite3.Connection, key: str, value: str | None) -> None:
    if value is None:
        conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))
    else:
        conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def _month(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m")


def mode(conn: sqlite3.Connection) -> str:
    value = _get(conn, "vision_mode")
    return value if value in MODES else DEFAULT_MODE


def limit(conn: sqlite3.Connection) -> int:
    value = _get(conn, "vision_claude_limit")
    return int(value) if value and value.isdigit() else DEFAULT_LIMIT


def used(conn: sqlite3.Connection, reader: str = "claude", now: datetime | None = None) -> int:
    row = conn.execute("SELECT count FROM vision_usage WHERE month = ? AND reader = ?", (_month(now), reader)).fetchone()
    return row["count"] if row else 0


def _count(conn: sqlite3.Connection, reader: str) -> None:
    conn.execute(
        "INSERT INTO vision_usage (month, reader, count) VALUES (?, ?, 1)"
        " ON CONFLICT (month, reader) DO UPDATE SET count = count + 1",
        (_month(), reader),
    )


def claude_key(conn: sqlite3.Connection, sealer: Sealer) -> str:
    sealed = _get(conn, "vision_claude_key")
    if not sealed:
        return ""
    try:
        return sealer.open(sealed, KEY_CONTEXT).decode()
    except Exception:
        # Clé maîtresse changée ou valeur abîmée : comme s'il n'y avait pas de clé.
        return ""


def _readers(conn: sqlite3.Connection, settings: Settings, sealer: Sealer) -> list[str]:
    """Lecteurs à essayer, dans l'ordre, selon le mode et ce qui est configuré."""
    current = mode(conn)
    local = ["ollama"] if settings.ollama_url else []
    remote = ["claude"] if claude_key(conn, sealer) and limit(conn) > 0 else []
    return {"local_first": local + remote, "local": local, "claude": remote, "off": []}[current]


def status(conn: sqlite3.Connection, settings: Settings, sealer: Sealer) -> dict:
    """État pour l'administrateur (jamais la clé elle-même)."""
    key = claude_key(conn, sealer)
    return {
        "mode": mode(conn),
        "modes": list(MODES),
        "available": bool(_readers(conn, settings, sealer)),
        "ollama": {"configured": bool(settings.ollama_url), "model": settings.ollama_model},
        "claude": {
            "key_set": bool(key),
            # Les quatre derniers caractères seulement, pour reconnaître la clé.
            "key_hint": key[-4:] if len(key) > 12 else "",
            "model": settings.claude_model,
            "limit": limit(conn),
            "used": used(conn),
        },
    }


def available(conn: sqlite3.Connection, settings: Settings, sealer: Sealer) -> dict:
    """Ce que voit une personne de la cave : la lecture est-elle possible, et envoie-t-elle la photo dehors ?"""
    readers = _readers(conn, settings, sealer)
    return {"available": bool(readers), "remote": "claude" in readers}


def update(conn: sqlite3.Connection, sealer: Sealer, changes: dict) -> None:
    """Change le mode, le plafond mensuel de Claude ou la clé ("" : retirer la clé)."""
    if "mode" in changes and changes["mode"] not in MODES:
        raise VisionError("vision_mode_invalid", 422)
    if "limit" in changes:
        value = changes["limit"]
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= MAX_LIMIT:
            raise VisionError("vision_limit_invalid", 422)
    key = changes.get("api_key")
    if key is not None:
        key = key.strip()
        if key and (len(key) > 300 or not key.isprintable() or " " in key):
            raise VisionError("vision_key_invalid", 422)
    conn.execute("BEGIN IMMEDIATE")
    try:
        if "mode" in changes:
            _put(conn, "vision_mode", changes["mode"])
        if "limit" in changes:
            _put(conn, "vision_claude_limit", str(changes["limit"]))
        if key is not None:
            _put(conn, "vision_claude_key", sealer.seal(key.encode(), KEY_CONTEXT) if key else None)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


# --- Appels aux modèles (remplacés dans les tests)


def ask_ollama(settings: Settings, image_b64: str) -> dict:
    try:
        response = httpx.post(
            f"{settings.ollama_url}/api/chat",
            json={
                "model": settings.ollama_model,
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


def ask_claude(key: str, model: str, image_b64: str) -> dict:
    import anthropic

    client = anthropic.Anthropic(api_key=key, timeout=CLAUDE_TIMEOUT, max_retries=1)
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
    except anthropic.RateLimitError as error:
        raise VisionError("vision_busy") from error
    except (anthropic.APIStatusError, anthropic.APIConnectionError) as error:
        raise VisionError("vision_remote_failed") from error
    if response.stop_reason == "refusal":
        raise VisionError("vision_remote_failed")
    text = next((block.text for block in response.content if block.type == "text"), "")
    try:
        return json.loads(text)
    except ValueError as error:
        raise VisionError("vision_remote_failed") from error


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


def read(conn: sqlite3.Connection, settings: Settings, sealer: Sealer, image: bytes) -> dict:
    """Lit l'étiquette (photo en JPEG) avec le premier lecteur qui donne un nom ; en mode
    local_first, Claude n'est appelé que si le modèle local échoue ou ne trouve pas de nom."""
    readers = _readers(conn, settings, sealer)
    if mode(conn) == "off":
        raise VisionError("vision_off", 409)
    if not readers:
        raise VisionError("vision_unavailable", 409)
    image_b64 = base64.b64encode(image).decode()
    started = time.monotonic()
    last: VisionError | None = None
    result = None
    tried = []
    for reader in readers:
        if reader == "claude":
            if used(conn) >= limit(conn):
                last = last or VisionError("vision_limit_reached", 429)
                continue
            _count(conn, "claude")
        tried.append(reader)
        try:
            answer = ask_ollama(settings, image_b64) if reader == "ollama" else ask_claude(claude_key(conn, sealer), settings.claude_model, image_b64)
        except VisionError as error:
            last = error
            continue
        if reader == "ollama":
            _count(conn, "ollama")
        result = draft(answer, reader)
        result["reader"] = reader
        if result["fields"].get("name") or reader == readers[-1]:
            break
    if result is None:
        raise last or VisionError("vision_unavailable", 409)
    result["seconds"] = round(time.monotonic() - started, 1)
    result["fallback"] = len(tried) > 1
    return result
