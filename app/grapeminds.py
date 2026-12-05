"""Enrichissement des vins par l'API GrapeMinds, avec la clé personnelle de chaque personne.

Principes :
- l'enrichissement est demandé par la personne, vin par vin, jamais en masse ;
- une référence de vin du foyer (producteur + nom, sans millésime : GrapeMinds n'en a pas)
  n'est demandée qu'une fois ; ses infos principales sont gardées (`cellar_wines`) et
  reprises pour chaque millésime, sans nouvelle requête ;
- la clé d'API de chacun est chiffrée en base, liée à son compte, jamais renvoyée au
  navigateur (seulement ses quatre derniers caractères) ; l'administrateur ne la lit pas ;
- le quota du mois est suivi par clé et recalé sur le compteur que renvoie GrapeMinds
  (X-Monthly-Used, X-Monthly-Limit) : une action est refusée si les requêtes restantes ne
  suffisent pas. Les réponses 401, 429 et 5xx ne sont pas comptées par GrapeMinds.

Documentation : https://grapeminds.eu/wine-api-llms.txt
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections import deque
from datetime import datetime, timezone

import httpx

from . import cellar
from .sealing import Sealer
from .units import fold

BASE_URL = "https://api.grapeminds.eu/public/v1"
SERVICE = "grapeminds"
FREE_QUOTA = 250
PER_SECOND = 5
PER_MINUTE = 60
TIMEOUT = 20.0
SEARCH_LIMIT = 5
# Nouvelle tentative de la période de garde quand GrapeMinds la prépare (une seule).
GENERATING_RETRY = 30
# Pays (codes ISO) les plus courants, écrits comme dans la cave.
COUNTRIES = {
    "FR": "France", "IT": "Italie", "ES": "Espagne", "PT": "Portugal", "DE": "Allemagne", "AT": "Autriche",
    "CH": "Suisse", "US": "États-Unis", "AR": "Argentine", "CL": "Chili", "AU": "Australie", "NZ": "Nouvelle-Zélande",
    "ZA": "Afrique du Sud", "GR": "Grèce", "HU": "Hongrie", "LB": "Liban", "GB": "Royaume-Uni", "CA": "Canada",
}


class GrapeMindsError(Exception):
    """Refus expliqué par un code (traduit dans l'interface), un statut HTTP et un délai éventuel."""

    def __init__(self, code: str, status: int = 503, retry_after: int | None = None):
        super().__init__(code)
        self.code = code
        self.status = status
        self.retry_after = retry_after


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _month() -> str:
    return _now().strftime("%Y-%m")


# --- Clé personnelle


def _context(user_id: int) -> str:
    return f"api-key:{SERVICE}:{user_id}"


def clean_key(value: str) -> str:
    key = (value or "").strip()
    if not 8 <= len(key) <= 300 or not key.isprintable() or any(c.isspace() for c in key):
        raise GrapeMindsError("grapeminds_key_invalid", 422)
    return key


def save_key(conn: sqlite3.Connection, sealer: Sealer, user_id: int, value: str) -> dict:
    key = clean_key(value)
    conn.execute(
        "INSERT INTO user_api_keys (user_id, service, sealed, hint, fingerprint) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT (user_id, service) DO UPDATE SET sealed = excluded.sealed, hint = excluded.hint,"
        " fingerprint = excluded.fingerprint, created_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now'), checked_at = NULL",
        (user_id, SERVICE, sealer.seal(key.encode(), _context(user_id)), key[-4:], sealer.fingerprint(key, SERVICE)),
    )
    return key_status(conn, user_id)


def delete_key(conn: sqlite3.Connection, user_id: int) -> dict:
    conn.execute("DELETE FROM user_api_keys WHERE user_id = ? AND service = ?", (user_id, SERVICE))
    return key_status(conn, user_id)


def _key_row(conn: sqlite3.Connection, user_id: int):
    return conn.execute("SELECT * FROM user_api_keys WHERE user_id = ? AND service = ?", (user_id, SERVICE)).fetchone()


def _open_key(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> tuple[str, str]:
    """Clé en clair (pour l'appel seulement) et son empreinte ; « grapeminds_no_key » sans clé lisible."""
    row = _key_row(conn, user_id)
    if row is None:
        raise GrapeMindsError("grapeminds_no_key", 409)
    try:
        return sealer.open(row["sealed"], _context(user_id)).decode(), row["fingerprint"]
    except Exception as error:
        # Clé maîtresse changée ou valeur abîmée : la clé est à saisir de nouveau.
        raise GrapeMindsError("grapeminds_key_unreadable", 409) from error


def _usage(conn: sqlite3.Connection, fingerprint: str) -> tuple[int, int]:
    row = conn.execute(
        "SELECT used, quota FROM api_usage WHERE service = ? AND fingerprint = ? AND month = ?", (SERVICE, fingerprint, _month())
    ).fetchone()
    return (row["used"], row["quota"] or FREE_QUOTA) if row else (0, FREE_QUOTA)


def key_status(conn: sqlite3.Connection, user_id: int) -> dict:
    """Ce que la personne voit de sa clé : présente ou non, quatre derniers caractères, quota du mois."""
    row = _key_row(conn, user_id)
    if row is None:
        return {"set": False}
    used, quota = _usage(conn, row["fingerprint"])
    return {
        "set": True,
        "hint": row["hint"],
        "checked_at": row["checked_at"],
        "month": _month(),
        "used": used,
        "quota": quota,
        "remaining": max(quota - used, 0),
    }


# --- Appels


_lock = threading.Lock()
_calls: dict[str, deque] = {}


def _throttle(fingerprint: str) -> None:
    """5 requêtes par seconde (on attend un peu) et 60 par minute (on refuse, avec le délai)."""
    with _lock:
        calls = _calls.setdefault(fingerprint, deque())
        now = time.monotonic()
        while calls and now - calls[0] > 60:
            calls.popleft()
        if len(calls) >= PER_MINUTE:
            raise GrapeMindsError("grapeminds_busy", 429, retry_after=int(60 - (now - calls[0])) + 1)
        recent = [t for t in calls if now - t < 1]
        if len(recent) >= PER_SECOND:
            time.sleep(max(0.0, 1 - (now - recent[0])))
        calls.append(time.monotonic())


def _budget(conn: sqlite3.Connection, fingerprint: str, cost: int) -> None:
    used, quota = _usage(conn, fingerprint)
    if quota - used < cost:
        raise GrapeMindsError("grapeminds_quota", 429)


def _record(conn: sqlite3.Connection, fingerprint: str, response: httpx.Response) -> None:
    """Compte la requête : le compteur renvoyé par GrapeMinds s'il est là, sinon un de plus."""
    month = _month()
    used = response.headers.get("X-Monthly-Used", "")
    limit = response.headers.get("X-Monthly-Limit", "")
    quota = int(limit) if limit.isdigit() else None
    if used.isdigit():
        conn.execute(
            "INSERT INTO api_usage (service, fingerprint, month, used, quota) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT (service, fingerprint, month) DO UPDATE SET used = excluded.used, quota = COALESCE(excluded.quota, quota)",
            (SERVICE, fingerprint, month, int(used), quota),
        )
    else:
        conn.execute(
            "INSERT INTO api_usage (service, fingerprint, month, used, quota) VALUES (?, ?, ?, 1, ?)"
            " ON CONFLICT (service, fingerprint, month) DO UPDATE SET used = used + 1, quota = COALESCE(excluded.quota, quota)",
            (SERVICE, fingerprint, month, quota),
        )


def _retry_after(response: httpx.Response) -> int:
    value = response.headers.get("Retry-After", "")
    if value.isdigit():
        return int(value)
    try:
        return int(response.json().get("retry_after") or 30)
    except (ValueError, AttributeError, TypeError):
        return 30


def _get(conn: sqlite3.Connection, sealer: Sealer, user_id: int, path: str, params: dict | None = None) -> httpx.Response:
    key, fingerprint = _open_key(conn, sealer, user_id)
    _budget(conn, fingerprint, 1)
    _throttle(fingerprint)
    try:
        response = httpx.get(
            f"{BASE_URL}{path}",
            params=params,
            headers={"Authorization": f"Bearer {key}", "Accept-Language": "fr", "Accept": "application/json"},
            timeout=TIMEOUT,
        )
    except httpx.HTTPError as error:
        raise GrapeMindsError("grapeminds_unavailable") from error
    if response.status_code == 401:
        raise GrapeMindsError("grapeminds_key_rejected", 409)
    if response.status_code == 429:
        monthly = response.headers.get("X-Monthly-Remaining", "")
        if monthly == "0":
            # Quota épuisé chez GrapeMinds (partagé entre les clés du même compte).
            used = response.headers.get("X-Monthly-Used", "")
            if used.isdigit():
                _record(conn, fingerprint, response)
            raise GrapeMindsError("grapeminds_quota", 429)
        raise GrapeMindsError("grapeminds_busy", 429, retry_after=_retry_after(response))
    if response.status_code >= 500:
        raise GrapeMindsError("grapeminds_unavailable")
    _record(conn, fingerprint, response)
    if response.status_code == 403:
        raise GrapeMindsError("grapeminds_forbidden", 409)
    return response


def _json(response: httpx.Response) -> dict:
    try:
        data = response.json()
    except ValueError as error:
        raise GrapeMindsError("grapeminds_unavailable") from error
    if not isinstance(data, dict):
        raise GrapeMindsError("grapeminds_unavailable")
    return data


def check_key(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> dict:
    """Vérifie la clé par GET /ping (la réponse, qui nomme le compte GrapeMinds, n'est pas gardée)."""
    response = _get(conn, sealer, user_id, "/ping")
    if response.status_code != 200:
        raise GrapeMindsError("grapeminds_unavailable")
    conn.execute(
        "UPDATE user_api_keys SET checked_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE user_id = ? AND service = ?",
        (user_id, SERVICE),
    )
    return key_status(conn, user_id)


# --- Lecture des réponses


def _text(block) -> str:
    if isinstance(block, dict):
        return str(block.get("text_long") or block.get("text") or "").strip()[: cellar.LONG_MAX]
    return ""


def _color(data: dict) -> str | None:
    if data.get("sub_type") == "sparkling":
        return "sparkling"
    if str(data.get("residual_sugar") or "").casefold() in ("sweet", "doux", "liquoreux", "moelleux"):
        return "sweet"
    return data.get("color") if data.get("color") in cellar.COLORS else None


def candidate(row: dict) -> dict:
    return {
        "id": row.get("id"),
        "name": row.get("display_name") or "",
        "producer": row.get("producer_display_name") or row.get("producer_name") or "",
        "color": row.get("color"),
    }


def wine_data(data: dict) -> dict:
    """Infos principales d'un vin, telles qu'elles sont gardées sur la référence."""
    region = data.get("region") or {}
    producer = data.get("producer") or {}
    flavor = data.get("flavor_profile") or {}
    country = str(region.get("country") or "").upper()
    return {
        "grapeminds_id": data.get("id"),
        "lwin": data.get("lwin"),
        "name": data.get("display_name") or "",
        "producer": producer.get("display_name") or producer.get("name") or "",
        "region": region.get("name") or "",
        "country": COUNTRIES.get(country, country),
        "color": _color(data),
        "grapes": [g["name"] for g in data.get("grapes") or [] if isinstance(g, dict) and g.get("name")][:30],
        "description": _text(data.get("description")),
        "tasting_note": _text(data.get("tasting_notes")),
        "pairing_note": _text(data.get("pairing")),
        "flavor": {k: flavor[k] for k in cellar.FLAVORS if isinstance(flavor.get(k), int) and 0 <= flavor[k] <= 5},
    }


def period_data(data: dict) -> dict:
    keys = ("from", "to")
    result = {k: data.get(k) if isinstance(data.get(k), int) else None for k in keys}
    for k in ("statement", "young", "ripe", "storage"):
        result[k] = str(data.get(k) or "").strip()[: cellar.LONG_MAX]
    return result


def window_years(period: dict | None, vintage: int | None) -> tuple[int | None, int | None]:
    """Années de la période de garde. La documentation se contredit : années absolues dans
    l'exemple, années après le millésime dans le texte. Une valeur ≥ 1900 est une année ;
    une valeur < 100 se compte depuis le millésime (sans millésime : rien) ; le reste est ignoré."""
    if not period:
        return None, None

    def year(value):
        if not isinstance(value, int):
            return None
        if value >= 1900:
            return value if value <= 2300 else None
        if 0 <= value < 100 and vintage:
            return vintage + value
        return None

    start, end = year(period.get("from")), year(period.get("to"))
    if start and end and start > end:
        return None, None
    return start, end


# --- Références de vin du foyer


def keys(producer: str, name: str) -> tuple[str, str]:
    return " ".join(fold(producer or "").split()), " ".join(fold(name or "").split())


def reference(conn: sqlite3.Connection, household_id: int, producer: str, name: str) -> dict | None:
    producer_key, name_key = keys(producer, name)
    row = conn.execute(
        "SELECT w.*, u.display_name AS enriched_by_name FROM cellar_wines w LEFT JOIN users u ON u.id = w.enriched_by"
        " WHERE w.household_id = ? AND w.producer_key = ? AND w.name_key = ?",
        (household_id, producer_key, name_key),
    ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "grapeminds_id": row["grapeminds_id"],
        "data": json.loads(row["data"]),
        "enriched_by": row["enriched_by_name"],
        "enriched_at": row["enriched_at"],
    }


def _require(conn: sqlite3.Connection, household_id: int, user_id: int) -> None:
    try:
        cellar.require(conn, household_id, user_id, write=True)
    except cellar.CellarError as error:
        raise GrapeMindsError(error.code, error.status) from error


def search(conn: sqlite3.Connection, sealer: Sealer, user_id: int, household_id: int, producer: str, name: str) -> dict:
    """Candidats pour un vin (1 requête). Une référence déjà connue du foyer est rendue sans requête."""
    _require(conn, household_id, user_id)
    known = reference(conn, household_id, producer, name)
    if known:
        return {"reference": known, "candidates": []}
    query = " ".join(f"{producer or ''} {name or ''}".split())[:255]
    if len(query) < 3:
        raise GrapeMindsError("grapeminds_query_short", 422)
    _, fingerprint = _open_key(conn, sealer, user_id)
    # Une recherche n'a de sens que si la fiche pourra suivre.
    _budget(conn, fingerprint, 2)
    response = _get(conn, sealer, user_id, "/wines/search", {"q": query, "limit": SEARCH_LIMIT})
    if response.status_code != 200:
        raise GrapeMindsError("grapeminds_unavailable")
    rows = _json(response).get("data") or []
    return {"reference": None, "candidates": [candidate(r) for r in rows if isinstance(r, dict) and isinstance(r.get("id"), int)]}


def _store(conn: sqlite3.Connection, household_id: int, user_id: int, producer: str, name: str, wine_id: int, data: dict) -> dict:
    producer_key, name_key = keys(producer, name)
    conn.execute(
        "INSERT INTO cellar_wines (household_id, producer_key, name_key, grapeminds_id, data, enriched_by) VALUES (?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (household_id, producer_key, name_key) DO UPDATE SET grapeminds_id = excluded.grapeminds_id,"
        " data = excluded.data, enriched_by = excluded.enriched_by, enriched_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (household_id, producer_key, name_key, wine_id, json.dumps(data, ensure_ascii=False), user_id),
    )
    return reference(conn, household_id, producer, name)


def _period(conn: sqlite3.Connection, sealer: Sealer, user_id: int, wine_id: int) -> tuple[dict | None, bool]:
    """Période de garde (1 requête) ; (None, True) si GrapeMinds la prépare encore."""
    response = _get(conn, sealer, user_id, f"/drinking-periods/{wine_id}", {"lang": "fr"})
    if response.status_code == 404:
        return None, bool(_json(response).get("generating"))
    if response.status_code != 200:
        raise GrapeMindsError("grapeminds_unavailable")
    return period_data(_json(response)), False


def fetch(
    conn: sqlite3.Connection, sealer: Sealer, user_id: int, household_id: int, producer: str, name: str, wine_id: int, with_period: bool = True,
) -> dict:
    """Le vin choisi par la personne : fiche (1 requête) et période de garde (1 de plus), gardées
    sur la référence du foyer. Une référence déjà connue est rendue sans requête."""
    _require(conn, household_id, user_id)
    known = reference(conn, household_id, producer, name)
    if known:
        return {"reference": known, "generating": False}
    _, fingerprint = _open_key(conn, sealer, user_id)
    _budget(conn, fingerprint, 2 if with_period else 1)
    response = _get(conn, sealer, user_id, f"/wines/{wine_id}")
    if response.status_code == 404:
        raise GrapeMindsError("grapeminds_not_found", 404)
    if response.status_code != 200:
        raise GrapeMindsError("grapeminds_unavailable")
    data = wine_data(_json(response).get("data") or {})
    data["grapeminds_id"] = wine_id
    generating = False
    if with_period:
        try:
            data["period"], generating = _period(conn, sealer, user_id, wine_id)
        except GrapeMindsError:
            # La fiche est déjà payée : on la garde, la période pourra être redemandée.
            data["period"] = None
    return {"reference": _store(conn, household_id, user_id, producer, name, wine_id, data), "generating": generating}


def fetch_period(conn: sqlite3.Connection, sealer: Sealer, user_id: int, household_id: int, producer: str, name: str) -> dict:
    """Redemande la période de garde d'une référence qui ne l'a pas encore (1 requête)."""
    _require(conn, household_id, user_id)
    known = reference(conn, household_id, producer, name)
    if known is None:
        raise GrapeMindsError("not_found", 404)
    if known["data"].get("period"):
        return {"reference": known, "generating": False}
    period, generating = _period(conn, sealer, user_id, known["grapeminds_id"])
    if period is None:
        return {"reference": known, "generating": generating}
    data = {**known["data"], "period": period}
    conn.execute("UPDATE cellar_wines SET data = ? WHERE id = ?", (json.dumps(data, ensure_ascii=False), known["id"]))
    return {"reference": reference(conn, household_id, producer, name), "generating": False}


# --- Application à une fiche


APPLICABLE = ("region", "country", "color", "grapes", "description", "tasting_note", "pairing_note", "flavor", "window")


def proposal(ref: dict | None, vintage: int | None) -> dict:
    """Valeurs que la référence peut donner à une fiche (champ → valeur)."""
    if not ref:
        return {}
    data = ref["data"]
    result = {k: data.get(k) for k in APPLICABLE if k != "window" and data.get(k) not in (None, "", [], {})}
    start, end = window_years(data.get("period"), vintage)
    if start or end:
        result["window"] = {"drink_from": start, "drink_until": end, "note": (data.get("period") or {}).get("statement", "")}
    return result


def apply(conn: sqlite3.Connection, item_id: int, user_id: int, fields: list[str]) -> int:
    """Copie dans la fiche les champs cochés par la personne, depuis la référence du foyer,
    avec la provenance « GrapeMinds ». Rien d'autre n'est touché."""
    if not fields or any(f not in APPLICABLE for f in fields):
        raise GrapeMindsError("fields_invalid", 422)
    try:
        row, _ = cellar._item_access(conn, item_id, user_id, write=True)
    except cellar.CellarError as error:
        raise GrapeMindsError(error.code, error.status) from error
    if row["type"] != "wine":
        raise GrapeMindsError("fields_invalid", 422)
    ref = reference(conn, row["household_id"], row["producer"], row["name"])
    values = proposal(ref, row["vintage"])
    details = json.loads(row["details"])
    columns = {k: row[k] for k in ("region", "country")}
    origin: dict[str, dict] = {}
    read = {"source": "grapeminds", "method": "read", "confidence": "high", "reader": ""}
    for field in fields:
        if field not in values:
            continue
        if field in columns:
            columns[field] = values[field][: 80 if field == "region" else 60]
            origin[field] = read
        elif field == "window":
            window = values["window"]
            for key in ("drink_from", "drink_until"):
                if window[key]:
                    details[key] = window[key]
                    # Période estimée par l'IA de GrapeMinds : déduite, confiance moyenne.
                    origin[key] = {**read, "method": "deduced", "confidence": "medium"}
            if window["note"]:
                details["window_note"] = window["note"]
                origin["window_note"] = {**read, "method": "deduced", "confidence": "medium"}
        else:
            details[field] = values[field]
            origin[field] = read
    try:
        clean = cellar.clean_details("wine", details)
    except cellar.CellarError as error:
        raise GrapeMindsError(error.code, 422) from error
    with cellar.transaction(conn):
        conn.execute(
            "UPDATE cellar_items SET region = ?, country = ?, details = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (columns["region"], columns["country"], json.dumps(clean, ensure_ascii=False), item_id),
        )
        cellar._store_origin(conn, item_id, origin)
    return item_id
