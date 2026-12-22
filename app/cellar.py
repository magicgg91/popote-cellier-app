"""Cave d'un foyer : emplacements, fiches, bouteilles, avis et dégustations.

Une fiche décrit un vin (une cuvée d'un millésime), une bière ou un spiritueux ; ses bouteilles
sont rangées dans des emplacements (une grille de cases, une étagère, un carton).

Ce que la personne voit vient de son accès à la cave du foyer (`households.access`) :
« read » ou « write », éventuellement limité à certains types et à certains
emplacements. Une bouteille est visible si son type est permis et, quand les
emplacements sont limités, si elle est rangée dans l'un d'eux ; une fiche l'est si
son type est permis et, avec une limite d'emplacements, si l'une de ses bouteilles
est visible. Sans accès, le foyer est traité comme inexistant.

Les types masqués par la personne (`cellar_hidden_types`) disparaissent des menus,
de l'accueil et de la recherche ; rien n'est effacé et l'accès n'en dépend pas.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime

from . import beer_styles, households, photos
from .units import fold

TYPES = households.CELLAR_TYPES
SPIRITS = ("whisky", "rum", "gin", "other_spirit")
COLORS = ("red", "white", "rose", "sparkling", "sweet", "orange")
IN_CELLAR = ("cellar", "opened")
OUT = ("drunk", "gifted", "broken")
PLACE_KINDS = ("grid", "shelf", "box")
GRID_MAX = 30
MAX_BOTTLES = 120
MAX_GUESTS = 20
TASTING_PLACE_MAX = 120
CONFIDENCES = ("high", "medium", "low")
SOURCES = ("label", "openfoodfacts", "grapeminds", "lmdw", "untappd", "vandb", "wdm", "assistant", "spreadsheet")
METHODS = ("read", "deduced")
# Champs d'une fiche (colonnes) et détails propres à chaque type (JSON).
ITEM_FIELDS = ("subtype", "name", "producer", "country", "region", "vintage", "abv")
WINE_DETAILS = (
    "appellation", "color", "grapes", "drink_from", "drink_until", "peak", "serving_temp", "decanting", "pairings",
    "description", "tasting_note", "pairing_note", "window_note", "flavor", "source_url",
)
# Bière : couleur et style (codes de `beer_styles`, le style peut aussi être un texte libre),
# amertume en IBU ; pas de millésime ni de garde, mais une date limite par bouteille (`best_before`).
BEER_DETAILS = ("beer_color", "style", "ibu", "serving_temp", "pairings", "description", "source_url")
SPIRIT_DETAILS = (
    "category", "age", "cask", "style", "botanicals", "pairings", "bottler", "peat",
    "non_chill_filtered", "natural_color", "limited_edition", "sugar", "nose", "palate", "finish", "description", "source_url",
)
# Catégories proposées par type (codes traduits dans l'interface) ; le style d'un gin reste libre
# (codes proposés dans l'interface, texte accepté).
CATEGORIES = {
    "whisky": ("single_malt", "blended_malt", "single_grain", "blend", "bourbon", "rye", "other"),
    "rum": ("agricole", "traditional", "molasses", "spiced", "other"),
}
BOTTLERS = ("official", "independent")
PEATS = ("none", "light", "peated")
FLAGS = ("non_chill_filtered", "natural_color", "limited_edition")
# Notes de référence d'un spiritueux (nez, bouche, finale).
NOTE_DETAILS = ("nose", "palate", "finish")
NOTE_MAX = 1000
LEVELS = (1, 2, 3, 4)
LIST_DETAILS = ("grapes", "botanicals", "pairings")
YEAR_DETAILS = ("drink_from", "drink_until", "peak")
# Textes longs (souvent venus de GrapeMinds) et profil de goût (chaque trait de 0 à 5).
LONG_DETAILS = ("description", "tasting_note", "pairing_note", "window_note")
LONG_MAX = 3000
FLAVORS = ("sweetness", "acidity", "tannins", "alcohol", "body", "finish")
# Champs dont la provenance est gardée (importés d'une étiquette ou d'une base).
PROVENANCE_FIELDS = ITEM_FIELDS + tuple(dict.fromkeys(WINE_DETAILS + SPIRIT_DETAILS + BEER_DETAILS)) + ("photo",)
# Bière : prévenir à l'approche de la date limite (jours).
BEST_BEFORE_DAYS = 30


class CellarError(Exception):
    """Refus expliqué par un code (traduit dans l'interface) et un statut HTTP."""

    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


@contextmanager
def transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


# --- Accès


def require(conn: sqlite3.Connection, household_id: int, user_id: int, write: bool = False) -> dict:
    """Accès à la cave du foyer ; « not_found » sans accès, « read_only » s'il faut écrire."""
    access = households.access(conn, household_id, user_id)
    if access["cellar"] == "none":
        raise CellarError("not_found", 404)
    if write and access["cellar"] != "write":
        raise CellarError("read_only", 403)
    return access


def _type_allowed(access: dict, item_type: str) -> bool:
    return access["cellar_types"] is None or item_type in access["cellar_types"]


def _place_allowed(access: dict, place_id: int | None) -> bool:
    return access["cellar_places"] is None or place_id in access["cellar_places"]


def _bottle_visible(access: dict, item_type: str, place_id: int | None) -> bool:
    return _type_allowed(access, item_type) and _place_allowed(access, place_id)


def _item_row(conn: sqlite3.Connection, item_id: int):
    row = conn.execute("SELECT * FROM cellar_items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise CellarError("not_found", 404)
    return row


def _item_visible(conn: sqlite3.Connection, access: dict, row) -> bool:
    if not _type_allowed(access, row["type"]):
        return False
    if access["cellar_places"] is None:
        return True
    marks = ",".join("?" * len(access["cellar_places"])) or "NULL"
    return conn.execute(
        f"SELECT 1 FROM cellar_bottles WHERE item_id = ? AND place_id IN ({marks}) LIMIT 1", (row["id"], *access["cellar_places"])
    ).fetchone() is not None


def _item_access(conn: sqlite3.Connection, item_id: int, user_id: int, write: bool = False):
    """Fiche et accès de la personne ; « not_found » si elle ne la voit pas."""
    row = _item_row(conn, item_id)
    access = require(conn, row["household_id"], user_id)
    if not _item_visible(conn, access, row):
        raise CellarError("not_found", 404)
    if write and access["cellar"] != "write":
        raise CellarError("read_only", 403)
    return row, access


def _bottle_access(conn: sqlite3.Connection, bottle_id: int, user_id: int, write: bool = True):
    bottle = conn.execute(
        "SELECT b.*, i.household_id, i.type FROM cellar_bottles b JOIN cellar_items i ON i.id = b.item_id WHERE b.id = ?",
        (bottle_id,),
    ).fetchone()
    if bottle is None:
        raise CellarError("not_found", 404)
    access = require(conn, bottle["household_id"], user_id)
    if not _bottle_visible(access, bottle["type"], bottle["place_id"]):
        raise CellarError("not_found", 404)
    if write and access["cellar"] != "write":
        raise CellarError("read_only", 403)
    return bottle, access


def _place_row(conn: sqlite3.Connection, place_id: int, user_id: int, manage: bool = False):
    row = conn.execute("SELECT * FROM cellar_places WHERE id = ?", (place_id,)).fetchone()
    if row is None:
        raise CellarError("not_found", 404)
    access = require(conn, row["household_id"], user_id, write=manage)
    if not _place_allowed(access, place_id):
        raise CellarError("not_found", 404)
    if manage and access["cellar_places"] is not None:
        # Gérer les emplacements demande l'accès à toute la cave.
        raise CellarError("read_only", 403)
    return row, access


def readable_households(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Foyers dont la personne voit la cave, avec son niveau d'accès."""
    return [
        {"id": h["id"], "name": h["name"], "access": h["access"]["cellar"]}
        for h in households.overview(conn, user_id)["mine"]
        if h["access"]["cellar"] != "none"
    ]


def _user_row(conn: sqlite3.Connection, user_id: int):
    return conn.execute("SELECT * FROM cellar_user WHERE user_id = ?", (user_id,)).fetchone()


def current_household(conn: sqlite3.Connection, user_id: int, requested: int | None = None) -> int | None:
    """Foyer affiché : celui demandé (retenu pour la suite), sinon le dernier choisi, sinon le premier."""
    readable = [h["id"] for h in readable_households(conn, user_id)]
    if requested is not None:
        if requested not in readable:
            raise CellarError("not_found", 404)
        conn.execute(
            "INSERT INTO cellar_user (user_id, household_id) VALUES (?, ?)"
            " ON CONFLICT (user_id) DO UPDATE SET household_id = excluded.household_id",
            (user_id, requested),
        )
        return requested
    row = _user_row(conn, user_id)
    if row and row["household_id"] in readable:
        return row["household_id"]
    return readable[0] if readable else None


# --- Réglages de la personne

# Colonnes de la table (ordinateur), dans leur ordre d'affichage, avec les types qui les ont ;
# le nom et le nombre de bouteilles sont toujours affichés.
TABLE_COLUMNS = {
    "vintage": ("wine",), "color": ("wine",), "country": TYPES, "region": TYPES, "appellation": ("wine",),
    "producer": TYPES, "category": ("whisky", "rum", "gin"), "beer_color": ("beer",), "style": ("beer",), "age": ("whisky", "rum", "other_spirit"), "abv": TYPES,
    "ibu": ("beer",), "volumes": TYPES, "rating": TYPES, "my_rating": TYPES, "bought_at": TYPES, "places": TYPES, "window": ("wine",),
    "best_before": ("beer",),
}
DEFAULT_COLUMNS = {
    t: ["country", "producer", "beer_color", "style", "abv", "best_before"] if t == "beer" else ["country", "region", "producer", "abv", *(["window"] if t == "wine" else [])]
    for t in TYPES
}


def table_columns(stored: str) -> dict[str, list[str]]:
    """Colonnes de chaque type : le choix enregistré, sinon celles par défaut."""
    try:
        chosen = json.loads(stored or "{}")
    except ValueError:
        chosen = {}
    return {t: chosen[t] if isinstance(chosen.get(t), list) else list(DEFAULT_COLUMNS[t]) for t in TYPES}


def _columns_for(item_type: str, keys: list[str]) -> list[str]:
    if item_type not in TYPES:
        raise CellarError("type_invalid")
    if any(item_type not in TABLE_COLUMNS.get(k, ()) for k in keys):
        raise CellarError("column_invalid")
    return [k for k in TABLE_COLUMNS if k in keys]


def settings(conn: sqlite3.Connection, user_id: int) -> dict:
    row = _user_row(conn, user_id)
    hidden = {r["type"] for r in conn.execute("SELECT type FROM cellar_hidden_types WHERE user_id = ?", (user_id,))}
    return {
        "hidden_types": [t for t in TYPES if t in hidden],
        "alert_months": row["alert_months"] if row else 12,
        "table_columns": table_columns(row["table_columns"] if row else "{}"),
    }


def update_settings(
    conn: sqlite3.Connection, user_id: int, hidden_types: list[str] | None = None, alert_months: int | None = None,
    columns: dict[str, list[str]] | None = None,
) -> dict:
    if hidden_types is not None and any(t not in TYPES for t in hidden_types):
        raise CellarError("type_invalid")
    if alert_months is not None and not 0 <= alert_months <= 60:
        raise CellarError("alert_months_invalid")
    if columns is not None:
        row = _user_row(conn, user_id)
        stored = json.loads(row["table_columns"]) if row else {}
        stored.update({t: _columns_for(t, keys) for t, keys in columns.items()})
    with transaction(conn):
        if columns is not None:
            conn.execute(
                "INSERT INTO cellar_user (user_id, table_columns) VALUES (?, ?)"
                " ON CONFLICT (user_id) DO UPDATE SET table_columns = excluded.table_columns",
                (user_id, json.dumps(stored, sort_keys=True)),
            )
        if alert_months is not None:
            conn.execute(
                "INSERT INTO cellar_user (user_id, alert_months) VALUES (?, ?)"
                " ON CONFLICT (user_id) DO UPDATE SET alert_months = excluded.alert_months",
                (user_id, alert_months),
            )
        if hidden_types is not None:
            conn.execute("DELETE FROM cellar_hidden_types WHERE user_id = ?", (user_id,))
            conn.executemany(
                "INSERT INTO cellar_hidden_types (user_id, type) VALUES (?, ?)", [(user_id, t) for t in set(hidden_types)]
            )
    return settings(conn, user_id)


# --- Validation


def _text(value, limit: int, code: str, required: bool = False) -> str:
    text = " ".join(str(value or "").split())
    if (required and not text) or len(text) > limit:
        raise CellarError(code)
    return text


def _date(value, code: str = "date_invalid") -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as error:
        raise CellarError(code) from error


def _int(value, low: int, high: int, code: str) -> int | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise CellarError(code)
    try:
        number = int(value)
    except (TypeError, ValueError) as error:
        raise CellarError(code) from error
    if number != value and not isinstance(value, str) or not low <= number <= high:
        raise CellarError(code)
    return number


def _number(value, low: float, high: float, code: str) -> float | None:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise CellarError(code)
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise CellarError(code) from error
    if not low <= number <= high:
        raise CellarError(code)
    return round(number, 2)


def rating_in(value) -> int | None:
    """Note sur 5 par demi-points (0 ou rien : pas de note) → demi-points stockés (1 à 10)."""
    if value in (None, 0, 0.0):
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.5 <= value <= 5 or (value * 2) % 1:
        raise CellarError("rating_invalid")
    return int(value * 2)


def rating_out(value: int | None) -> float | None:
    return value / 2 if value else None


def _list(value, code: str, limit: int = 30, size: int = 60) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list) or len(value) > limit:
        raise CellarError(code)
    result = []
    for part in value:
        text = _text(part, size, code)
        if text and text.casefold() not in {r.casefold() for r in result}:
            result.append(text)
    return result


def clean_details(item_type: str, details: dict | None) -> dict:
    """Détails propres au type ; les clés vides sont retirées, les clés d'un autre type refusées."""
    details = details or {}
    if not isinstance(details, dict):
        raise CellarError("details_invalid")
    allowed = WINE_DETAILS if item_type == "wine" else BEER_DETAILS if item_type == "beer" else SPIRIT_DETAILS
    unknown = set(details) - set(allowed)
    if unknown:
        raise CellarError("details_invalid")
    result: dict = {}
    for key in allowed:
        value = details.get(key)
        if key in LIST_DETAILS:
            value = _list(value, "details_invalid")
        elif key in YEAR_DETAILS:
            value = _int(value, 1800, 2300, "year_invalid")
        elif key == "color":
            value = value or None
            if value is not None and value not in COLORS:
                raise CellarError("color_invalid")
        elif key == "beer_color":
            value = value or None
            if value is not None and value not in beer_styles.COLORS:
                raise CellarError("color_invalid")
        elif key == "age":
            value = _int(value, 0, 100, "age_invalid")
        elif key == "ibu":
            value = _int(value, 0, 300, "ibu_invalid")
        elif key == "category":
            value = value or None
            if value is not None and value not in CATEGORIES.get(item_type, ()):
                raise CellarError("category_invalid")
        elif key == "bottler":
            value = value or None
            if value is not None and value not in BOTTLERS:
                raise CellarError("details_invalid")
        elif key == "peat":
            value = value or None
            if value is not None and value not in PEATS:
                raise CellarError("details_invalid")
        elif key in FLAGS:
            if value not in (None, False, True):
                raise CellarError("details_invalid")
            value = value or None
        elif key == "sugar":
            # Sucre ajouté en grammes par litre.
            value = _number(value, 0, 500, "sugar_invalid")
        elif key == "source_url":
            # Fiche d'origine (La Maison du Whisky…), ouverte par un lien.
            value = str(value or "").strip()
            if value and (not value.startswith("https://") or len(value) > 500 or any(c.isspace() for c in value)):
                raise CellarError("details_invalid")
        elif key in NOTE_DETAILS:
            value = str(value or "").strip()
            if len(value) > NOTE_MAX:
                raise CellarError("details_invalid")
        elif key == "decanting":
            # Minutes en carafe.
            value = _int(value, 0, 1440, "details_invalid")
        elif key in LONG_DETAILS:
            value = str(value or "").strip()
            if len(value) > LONG_MAX:
                raise CellarError("details_invalid")
        elif key == "flavor":
            value = value or {}
            if not isinstance(value, dict) or set(value) - set(FLAVORS):
                raise CellarError("details_invalid")
            value = {k: _int(value[k], 0, 5, "details_invalid") for k in FLAVORS if value.get(k) is not None}
        else:
            value = _text(value, 120, "details_invalid")
        if value not in (None, "", [], {}):
            result[key] = value
    if result.get("drink_from") and result.get("drink_until") and result["drink_from"] > result["drink_until"]:
        raise CellarError("window_invalid")
    return result


def clean_item(data: dict) -> dict:
    item_type = data.get("type")
    if item_type not in TYPES:
        raise CellarError("type_invalid")
    values = {
        "type": item_type,
        "subtype": _text(data.get("subtype"), 60, "subtype_invalid") if item_type == "other_spirit" else "",
        "name": _text(data.get("name"), 120, "name_invalid", required=True),
        "producer": _text(data.get("producer"), 120, "producer_invalid"),
        "country": _text(data.get("country"), 60, "country_invalid"),
        "region": _text(data.get("region"), 80, "region_invalid"),
        # Une bière n'a pas de millésime (une édition annuelle se nomme « … (2025) »).
        "vintage": None if item_type == "beer" else _int(data.get("vintage"), 1800, 2200, "vintage_invalid"),
        "abv": _number(data.get("abv"), 0, 100, "abv_invalid"),
        "details": clean_details(item_type, data.get("details")),
        "photo_id": data.get("photo_id") or None,
    }
    return values


def clean_origin(origin: dict | None) -> dict[str, dict]:
    """Provenance des champs importés : {champ: {source, method, confidence, reader}}."""
    result = {}
    for field, value in (origin or {}).items():
        if field not in PROVENANCE_FIELDS or not isinstance(value, dict):
            raise CellarError("origin_invalid")
        source, method, confidence = value.get("source"), value.get("method", "read"), value.get("confidence")
        if source not in SOURCES or method not in METHODS or confidence not in CONFIDENCES:
            raise CellarError("origin_invalid")
        result[field] = {
            "source": source,
            "method": method,
            "confidence": confidence,
            "reader": _text(value.get("reader"), 60, "origin_invalid"),
        }
    return result


def _place_of(conn: sqlite3.Connection, household_id: int, place_id: int | None):
    if place_id is None:
        return None
    row = conn.execute("SELECT * FROM cellar_places WHERE id = ? AND household_id = ?", (place_id, household_id)).fetchone()
    if row is None:
        raise CellarError("place_invalid")
    return row


def clean_bottle(conn: sqlite3.Connection, household_id: int, access: dict, data: dict) -> dict:
    """Bouteille valide ; la case doit exister dans une grille du foyer et l'emplacement être permis."""
    place_id = data.get("place_id")
    place = _place_of(conn, household_id, place_id)
    if not _place_allowed(access, place_id):
        raise CellarError("place_invalid")
    row, col = data.get("slot_row"), data.get("slot_col")
    if (row is None) != (col is None):
        raise CellarError("slot_invalid")
    if row is not None:
        if place is None or place["kind"] != "grid":
            raise CellarError("slot_invalid")
        row = _int(row, 1, place["rows"], "slot_invalid")
        col = _int(col, 1, place["cols"], "slot_invalid")
    gift = data.get("gift") is True
    barcode = data.get("barcode") or None
    if barcode is not None and (not str(barcode).isdigit() or len(str(barcode)) not in (8, 12, 13, 14)):
        raise CellarError("barcode_invalid")
    return {
        "place_id": place_id,
        "slot_row": row,
        "slot_col": col,
        "volume_ml": _int(data.get("volume_ml"), 1, 30000, "volume_invalid"),
        # Offerte : ni prix ni lieu d'achat ; la date est celle de la réception.
        "price": None if gift else _number(data.get("price"), 0, 1_000_000, "price_invalid"),
        "purchased_on": _date(data.get("purchased_on")),
        "purchased_at": "" if gift else _text(data.get("purchased_at"), 120, "purchased_at_invalid"),
        "gift": int(gift),
        "gift_from": _text(data.get("gift_from"), 120, "gift_from_invalid") if gift else "",
        "barcode": barcode,
        # Date limite (bière) : « À boire avant », propre à chaque achat.
        "best_before": _date(data.get("best_before"), "best_before_invalid"),
    }


def _slot_free(conn: sqlite3.Connection, bottle: dict, except_id: int | None = None) -> None:
    if bottle["slot_row"] is None:
        return
    taken = conn.execute(
        "SELECT id FROM cellar_bottles WHERE place_id = ? AND slot_row = ? AND slot_col = ? AND status IN ('cellar', 'opened')"
        " AND id IS NOT ?",
        (bottle["place_id"], bottle["slot_row"], bottle["slot_col"], except_id),
    ).fetchone()
    if taken:
        raise CellarError("slot_taken", 409)


# --- Lecture


def _now_status(details: dict, today: date, alert_months: int) -> str | None:
    """Fenêtre de dégustation : early (trop tôt), ready, ending (fin proche), past (passée), None (inconnue)."""
    start, end = details.get("drink_from"), details.get("drink_until")
    if not start and not end:
        return None
    if start and today.year < start:
        return "early"
    if end:
        if today.year > end:
            return "past"
        months_left = (end - today.year) * 12 + 12 - today.month
        if months_left <= alert_months:
            return "ending"
    return "ready"


def _beer_window(best_before: str | None, today: date) -> str | None:
    """Bière : « past » (date passée), « ending » (dans les 30 jours), sinon rien à signaler."""
    if not best_before:
        return None
    if best_before < today.isoformat():
        return "past"
    return "ending" if (date.fromisoformat(best_before) - today).days <= BEST_BEFORE_DAYS else None


def _bottles_by_item(conn: sqlite3.Connection, item_ids: list[int]) -> dict[int, list]:
    found: dict[int, list] = {i: [] for i in item_ids}
    if not item_ids:
        return found
    for start in range(0, len(item_ids), 500):
        chunk = item_ids[start:start + 500]
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(f"SELECT * FROM cellar_bottles WHERE item_id IN ({marks}) ORDER BY id", chunk):
            found[row["item_id"]].append(row)
    return found


def _places(conn: sqlite3.Connection, household_id: int, access: dict | None = None) -> list[dict]:
    rows = conn.execute(
        "SELECT p.*, (SELECT COUNT(*) FROM cellar_bottles b WHERE b.place_id = p.id AND b.status IN ('cellar', 'opened')) AS bottles"
        " FROM cellar_places p WHERE p.household_id = ? ORDER BY p.room COLLATE NOCASE, p.position, p.name COLLATE NOCASE, p.id",
        (household_id,),
    ).fetchall()
    return [
        {k: row[k] for k in ("id", "room", "name", "kind", "rows", "cols", "position", "bottles")}
        for row in rows
        if access is None or _place_allowed(access, row["id"])
    ]


def _gauge(present: list) -> dict | None:
    opened = sorted((b for b in present if b["status"] == "opened"), key=lambda b: (b["opened_on"] or "", b["id"]))
    if opened:
        return {"bottle_id": opened[0]["id"], "level": opened[0]["level"] or OPENED_LEVEL, "opened": True}
    full = sorted(b["id"] for b in present)
    return {"bottle_id": full[0], "level": FULL, "opened": False} if full else None


def _tasted(conn: sqlite3.Connection, household_id: int) -> dict[int, dict]:
    """Par fiche : dernière dégustation (date, lieu) et note moyenne des dégustations notées.
    Sert aux fiches « goûté ailleurs », qui n'ont que leurs dégustations."""
    found: dict[int, dict] = {}
    for t in conn.execute(
        "SELECT t.item_id, t.tasted_on, t.place, t.rating FROM cellar_tastings t JOIN cellar_items i ON i.id = t.item_id"
        " WHERE i.household_id = ? ORDER BY t.tasted_on DESC, t.id DESC",
        (household_id,),
    ):
        entry = found.setdefault(t["item_id"], {"on": t["tasted_on"], "place": t["place"], "ratings": []})
        if t["rating"] is not None:
            entry["ratings"].append(t["rating"])
    return {
        item_id: {"on": e["on"], "place": e["place"], "rating": round(sum(e["ratings"]) / len(e["ratings"])) / 2 if e["ratings"] else None}
        for item_id, e in found.items()
    }


def _volumes(bottles: list) -> list[dict]:
    """[{volume_ml, count}] des bouteilles données, par contenance croissante, la non précisée en dernier."""
    counts: dict = {}
    for b in bottles:
        counts[b["volume_ml"]] = counts.get(b["volume_ml"], 0) + 1
    return [{"volume_ml": ml, "count": n} for ml, n in sorted(counts.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))]


def _summary(row, bottles: list, access: dict, today: date, alert_months: int, ratings: dict, tasted: dict | None = None, imported: frozenset | set = frozenset()) -> dict:
    details = json.loads(row["details"])
    visible = [b for b in bottles if _place_allowed(access, b["place_id"])]
    present = [b for b in visible if b["status"] in IN_CELLAR]
    mine, average, rated = ratings.get(row["id"], (None, None, 0))
    # Dernier lieu d'achat connu (bouteilles sorties comprises), pour savoir où racheter.
    bought = sorted((b for b in visible if b["purchased_at"]), key=lambda b: (b["purchased_on"] or "", b["id"]))
    # Bière : la date limite la plus proche des bouteilles en cave.
    best_before = min((b["best_before"] for b in present if b["best_before"]), default=None)
    if row["type"] == "beer":
        window = _beer_window(best_before, today) if present else None
    else:
        window = _now_status(details, today, alert_months) if present else None
    return {
        "id": row["id"],
        "type": row["type"],
        "subtype": row["subtype"],
        "name": row["name"],
        "producer": row["producer"],
        "country": row["country"],
        "region": row["region"],
        "vintage": row["vintage"],
        "abv": row["abv"],
        "color": details.get("color"),
        "appellation": details.get("appellation", ""),
        "age": details.get("age"),
        "category": details.get("category"),
        "beer_color": details.get("beer_color"),
        "style": details.get("style", ""),
        "ibu": details.get("ibu"),
        "best_before": best_before,
        "drink_from": details.get("drink_from"),
        "drink_until": details.get("drink_until"),
        "photo_id": row["photo_id"],
        "count": len(present),
        "opened": sum(b["status"] == "opened" for b in present),
        # Contenances des bouteilles en cave, de la plus petite à la plus grande (None : non précisée).
        "volumes": _volumes(present),
        # Bouteilles entamées : date d'ouverture et niveau, pour la liste.
        "open_bottles": [{"opened_on": b["opened_on"], "level": b["level"]} for b in present if b["status"] == "opened"],
        # Bouteille dont la liste montre le niveau : l'entamée la plus ancienne, sinon la prochaine pleine.
        "gauge": _gauge(present),
        "out": len(visible) - len(present),
        "places": sorted({b["place_id"] for b in present if b["place_id"] is not None}),
        "window": window,
        "my_rating": rating_out(mine),
        "rating": average,
        # Nombre de notes du foyer : la fiche le montre quand la note est une moyenne.
        "rating_count": rated,
        "rebuy_at": row["rebuy_at"],
        # « Goûté ailleurs » : la fiche n'a jamais eu de bouteille ; dernière dégustation et note moyenne.
        "elsewhere": not bottles,
        "tasted": (tasted or {}).get(row["id"]) if not bottles else None,
        "bought_at": bought[-1]["purchased_at"] if bought else "",
        # Fiche venue d'un tableur, encore sans photo ni lien vers un site : « À compléter ».
        "to_complete": row["id"] in imported and not row["photo_id"] and not details.get("source_url"),
        "updated_at": row["updated_at"],
    }


def _ratings(conn: sqlite3.Connection, household_id: int, user_id: int) -> dict[int, tuple]:
    result = {}
    for row in conn.execute(
        "SELECT r.item_id, MAX(CASE WHEN r.user_id = ? THEN r.rating END) AS mine, AVG(r.rating) AS average, COUNT(*) AS rated"
        " FROM cellar_reviews r JOIN cellar_items i ON i.id = r.item_id"
        " WHERE i.household_id = ? AND r.rating IS NOT NULL GROUP BY r.item_id",
        (user_id, household_id),
    ):
        result[row["item_id"]] = (row["mine"], round(row["average"]) / 2 if row["average"] else None, row["rated"])
    return result


def _visible_items(conn: sqlite3.Connection, household_id: int, access: dict, user_id: int, today: date, extra: str = "", params: tuple = ()) -> list[dict]:
    alert_months = settings(conn, user_id)["alert_months"]
    rows = conn.execute(
        f"SELECT * FROM cellar_items WHERE household_id = ? {extra} ORDER BY fold(name), vintage, id", (household_id, *params)
    ).fetchall()
    rows = [r for r in rows if _type_allowed(access, r["type"])]
    bottles = _bottles_by_item(conn, [r["id"] for r in rows])
    ratings = _ratings(conn, household_id, user_id)
    tasted = _tasted(conn, household_id) if any(not bottles[r["id"]] for r in rows) else {}
    imported = _imported(conn, household_id)
    result = []
    for row in rows:
        mine = bottles[row["id"]]
        if access["cellar_places"] is not None and not any(_place_allowed(access, b["place_id"]) for b in mine):
            continue
        result.append(_summary(row, mine, access, today, alert_months, ratings, tasted, imported))
    return result


def _imported(conn: sqlite3.Connection, household_id: int) -> set[int]:
    """Fiches du foyer dont au moins un champ vient d'un tableur importé."""
    return {
        row["item_id"] for row in conn.execute(
            "SELECT DISTINCT p.item_id FROM cellar_provenance p JOIN cellar_items i ON i.id = p.item_id"
            " WHERE i.household_id = ? AND p.source = 'spreadsheet'",
            (household_id,),
        )
    }


def overview(conn: sqlite3.Connection, user_id: int, requested: int | None, today: date) -> dict:
    """Cave du foyer affiché : fiches résumées (les filtres se font dans la page), emplacements, compteurs."""
    readable = readable_households(conn, user_id)
    household_id = current_household(conn, user_id, requested)
    mine = settings(conn, user_id)
    base = {
        "households": readable, "types": list(TYPES), "colors": list(COLORS), **mine,
        # Colonnes de la table : les types qui ont chacune, et le choix par défaut.
        "column_types": {k: list(v) for k, v in TABLE_COLUMNS.items()}, "default_columns": DEFAULT_COLUMNS,
    }
    if household_id is None:
        return {**base, "household": None, "items": [], "places": [], "counts": {}}
    access = require(conn, household_id, user_id)
    items = _visible_items(conn, household_id, access, user_id, today)
    household = next(h for h in readable if h["id"] == household_id)
    counts = {t: sum(i["count"] for i in items if i["type"] == t) for t in TYPES}
    return {
        **base,
        "household": {**household, "types": access["cellar_types"], "places_limited": access["cellar_places"] is not None},
        "items": items,
        "places": _places(conn, household_id, access),
        "counts": counts,
        "bottles": sum(counts.values()),
    }


def item(conn: sqlite3.Connection, item_id: int, user_id: int, today: date) -> dict:
    row, access = _item_access(conn, item_id, user_id)
    alert_months = settings(conn, user_id)["alert_months"]
    bottles = [b for b in _bottles_by_item(conn, [item_id])[item_id] if _place_allowed(access, b["place_id"])]
    spreadsheet = conn.execute("SELECT 1 FROM cellar_provenance WHERE item_id = ? AND source = 'spreadsheet' LIMIT 1", (row["id"],)).fetchone()
    result = _summary(
        row, bottles, access, today, alert_months, _ratings(conn, row["household_id"], user_id), _tasted(conn, row["household_id"]),
        {row["id"]} if spreadsheet else set(),
    )
    result["details"] = json.loads(row["details"])
    places = {p["id"]: p for p in _places(conn, row["household_id"])}
    result["bottles"] = [
        {
            **{k: b[k] for k in ("id", "place_id", "slot_row", "slot_col", "volume_ml", "price", "purchased_on", "purchased_at", "gift", "gift_from", "barcode", "best_before", "status", "opened_on", "level", "out_on", "created_at")},
            "gift": bool(b["gift"]),
            "place": {"room": places[b["place_id"]]["room"], "name": places[b["place_id"]]["name"]} if b["place_id"] in places else None,
        }
        for b in bottles
    ]
    result["reviews"] = [
        {"user_id": r["user_id"], "name": r["name"], "rating": rating_out(r["rating"]), "comment": r["comment"], "updated_at": r["updated_at"], "mine": r["user_id"] == user_id}
        for r in conn.execute(
            "SELECT r.*, u.display_name AS name FROM cellar_reviews r JOIN users u ON u.id = r.user_id"
            " WHERE r.item_id = ? ORDER BY r.user_id = ? DESC, r.updated_at DESC",
            (item_id, user_id),
        )
    ]
    result["tastings"] = [_tasting(t, user_id) for t in conn.execute(
        "SELECT t.*, u.display_name AS name FROM cellar_tastings t LEFT JOIN users u ON u.id = t.user_id"
        " WHERE t.item_id = ? ORDER BY t.tasted_on DESC, t.id DESC",
        (item_id,),
    )]
    result["provenance"] = provenance(conn, item_id)
    name = conn.execute("SELECT name FROM households WHERE id = ?", (row["household_id"],)).fetchone()["name"]
    result["household"] = {"id": row["household_id"], "name": name, "access": access["cellar"]}
    result["places_list"] = _places(conn, row["household_id"], access)
    result["created_at"] = row["created_at"]
    # Repère des repas partagés (module actif) : la bouteille est prévue pour un repas.
    # Rien n'est réservé : elle reste dans la cave jusqu'à sa sortie, faite à la main.
    from . import meals, users

    planned = any(m["id"] == "meals" and m["enabled"] for m in users.modules(conn, user_id))
    result["meals"] = meals.for_item(conn, user_id, item_id, today) if planned else []
    return result


def _tasting(row, user_id: int) -> dict:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "name": row["name"],
        "bottle_id": row["bottle_id"],
        "tasted_on": row["tasted_on"],
        "rating": rating_out(row["rating"]),
        "comment": row["comment"],
        "guests": json.loads(row["guests"]),
        "place": row["place"],
        "mine": row["user_id"] == user_id,
    }


def provenance(conn: sqlite3.Connection, item_id: int) -> dict[str, dict]:
    return {
        row["field"]: {k: row[k] for k in ("source", "method", "confidence", "reader", "imported_at")}
        for row in conn.execute("SELECT * FROM cellar_provenance WHERE item_id = ? ORDER BY field", (item_id,))
    }


def place(conn: sqlite3.Connection, place_id: int, user_id: int, today: date | None = None) -> dict:
    """Un emplacement et ce qu'il contient : cases occupées d'une grille, bouteilles sans case."""
    row, access = _place_row(conn, place_id, user_id)
    alert_months = settings(conn, user_id)["alert_months"]
    today = today or date.today()
    bottles = conn.execute(
        "SELECT b.id, b.item_id, b.slot_row, b.slot_col, b.status, b.level, b.volume_ml, b.opened_on,"
        " i.type, i.subtype, i.name, i.vintage, i.producer, i.region, i.photo_id, i.details"
        " FROM cellar_bottles b JOIN cellar_items i ON i.id = b.item_id"
        " WHERE b.place_id = ? AND b.status IN ('cellar', 'opened') ORDER BY b.slot_row, b.slot_col, fold(i.name), b.id",
        (place_id,),
    ).fetchall()
    shown = []
    for b in bottles:
        if not _type_allowed(access, b["type"]):
            # Une case occupée par un type que la personne ne voit pas reste marquée prise.
            shown.append({"id": None, "slot_row": b["slot_row"], "slot_col": b["slot_col"], "hidden": True})
            continue
        details = json.loads(b["details"])
        shown.append({
            **{k: b[k] for k in (
                "id", "item_id", "slot_row", "slot_col", "status", "level", "volume_ml", "opened_on",
                "type", "subtype", "name", "vintage", "producer", "region", "photo_id",
            )},
            "color": details.get("color"),
            "window": _now_status(details, today, alert_months),
            "hidden": False,
        })
    return {
        "place": {k: row[k] for k in ("id", "household_id", "room", "name", "kind", "rows", "cols", "position")},
        "access": access["cellar"],
        "manage": access["cellar"] == "write" and access["cellar_places"] is None,
        "bottles": shown,
    }


def free_slots(conn: sqlite3.Connection, place_id: int, count: int) -> list[tuple[int, int]]:
    """Premières cases libres d'une grille, ligne par ligne (comme l'interface)."""
    place = conn.execute("SELECT kind, rows, cols FROM cellar_places WHERE id = ?", (place_id,)).fetchone()
    if place is None or place["kind"] != "grid":
        return []
    taken = {
        (r["slot_row"], r["slot_col"])
        for r in conn.execute(
            "SELECT slot_row, slot_col FROM cellar_bottles WHERE place_id = ? AND slot_row IS NOT NULL AND status IN ('cellar', 'opened')",
            (place_id,),
        )
    }
    free = [(r, c) for r in range(1, place["rows"] + 1) for c in range(1, place["cols"] + 1) if (r, c) not in taken]
    return free[:count]


def places(conn: sqlite3.Connection, household_id: int, user_id: int) -> dict:
    access = require(conn, household_id, user_id)
    return {
        "places": _places(conn, household_id, access),
        "access": access["cellar"],
        "manage": access["cellar"] == "write" and access["cellar_places"] is None,
    }


def _hidden(conn: sqlite3.Connection, user_id: int) -> set[str]:
    return set(settings(conn, user_id)["hidden_types"])


def search(conn: sqlite3.Connection, user_id: int, q: str, today: date, limit: int) -> dict:
    """Recherche globale : fiches du foyer affiché dont le nom, le producteur, la région ou
    l'appellation contient chaque mot cherché (sans accents). Lecture seule ; types masqués exclus."""
    household_id = current_household(conn, user_id)
    words = fold(q).split()
    if household_id is None or not words:
        return {"household": None, "items": [], "total": 0}
    access = require(conn, household_id, user_id)
    where, params = [], []
    for word in words:
        like = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append(
            "(fold(name) LIKE ? ESCAPE '\\' OR fold(producer) LIKE ? ESCAPE '\\' OR fold(region) LIKE ? ESCAPE '\\'"
            " OR fold(COALESCE(json_extract(details, '$.appellation'), '')) LIKE ? ESCAPE '\\' OR CAST(vintage AS TEXT) = ?)"
        )
        params += [like, like, like, like, word]
    hidden = _hidden(conn, user_id)
    found = [
        i for i in _visible_items(conn, household_id, access, user_id, today, "AND " + " AND ".join(where), tuple(params))
        if i["type"] not in hidden
    ]
    found.sort(key=lambda i: (i["count"] == 0, fold(i["name"]), i["vintage"] or 0, i["id"]))
    names = {p["id"]: p for p in _places(conn, household_id, access)}
    household = conn.execute("SELECT id, name FROM households WHERE id = ?", (household_id,)).fetchone()
    return {
        "household": dict(household),
        "items": [
            {**i, "where": [f"{names[p]['room']} › {names[p]['name']}" for p in i["places"] if p in names]}
            for i in found[:limit]
        ],
        "total": len(found),
    }


def now(conn: sqlite3.Connection, user_id: int, today: date, limit: int) -> dict:
    """Tuile « À boire » : fiches en cave dont la fenêtre est ouverte, passée ou bientôt finie.
    Les plus urgentes d'abord (passée, fin proche, puis la fin la plus proche). Lecture seule."""
    readable = readable_households(conn, user_id)
    household_id = current_household(conn, user_id)
    if household_id is None:
        return {"household": None, "several": False, "items": [], "total": 0}
    access = require(conn, household_id, user_id)
    hidden = _hidden(conn, user_id)
    order = {"past": 0, "ending": 1, "ready": 2}
    found = [
        i for i in _visible_items(conn, household_id, access, user_id, today)
        if i["type"] not in hidden and i["window"] in order and i["count"] > 0
    ]
    found.sort(key=lambda i: (order[i["window"]], i["best_before"] or str(i["drink_until"] or 9999), fold(i["name"]), i["id"]))
    household = next(h for h in readable if h["id"] == household_id)
    keys = ("id", "type", "name", "producer", "vintage", "color", "count", "window", "drink_from", "drink_until", "best_before")
    return {
        "household": {"id": household["id"], "name": household["name"]},
        "several": len(readable) > 1,
        "items": [{k: i[k] for k in keys} for i in found[:limit]],
        "total": len(found),
    }


def rebuy(conn: sqlite3.Connection, user_id: int, today: date, limit: int) -> dict:
    """Tuile « À racheter » du foyer affiché : les fiches marquées, la plus récente d'abord,
    avec le dernier lieu d'achat (sinon le producteur). Lecture seule."""
    readable = readable_households(conn, user_id)
    household_id = current_household(conn, user_id)
    if household_id is None:
        return {"household": None, "several": False, "items": [], "total": 0}
    access = require(conn, household_id, user_id)
    hidden = _hidden(conn, user_id)
    found = [
        i for i in _visible_items(conn, household_id, access, user_id, today, "AND rebuy_at IS NOT NULL")
        if i["type"] not in hidden
    ]
    found.sort(key=lambda i: (i["rebuy_at"], i["id"]), reverse=True)
    household = next(h for h in readable if h["id"] == household_id)
    keys = ("id", "type", "subtype", "name", "producer", "vintage", "color", "count", "bought_at")
    return {
        "household": {"id": household["id"], "name": household["name"]},
        "several": len(readable) > 1,
        "items": [{k: i[k] for k in keys} for i in found[:limit]],
        "total": len(found),
    }


def recent_tastings(conn: sqlite3.Connection, user_id: int, limit: int) -> dict:
    """Tuile « Dernières dégustations » du foyer affiché (celles de tout le foyer, fiches visibles)."""
    household_id = current_household(conn, user_id)
    if household_id is None:
        return {"household": None, "items": [], "total": 0}
    access = require(conn, household_id, user_id)
    hidden = _hidden(conn, user_id)
    rows = conn.execute(
        "SELECT t.*, u.display_name AS name, i.name AS item_name, i.vintage, i.type, i.id AS item"
        " FROM cellar_tastings t JOIN cellar_items i ON i.id = t.item_id LEFT JOIN users u ON u.id = t.user_id"
        " WHERE i.household_id = ? ORDER BY t.tasted_on DESC, t.id DESC",
        (household_id,),
    ).fetchall()
    visible_cache: dict[int, bool] = {}
    found = []
    for t in rows:
        if t["type"] in hidden:
            continue
        if t["item"] not in visible_cache:
            visible_cache[t["item"]] = _item_visible(conn, access, _item_row(conn, t["item"]))
        if visible_cache[t["item"]]:
            found.append({**_tasting(t, user_id), "item_id": t["item"], "item_name": t["item_name"], "vintage": t["vintage"], "type": t["type"]})
    household = conn.execute("SELECT id, name FROM households WHERE id = ?", (household_id,)).fetchone()
    return {"household": dict(household), "items": found[:limit], "total": len(found)}


def find_by_barcode(conn: sqlite3.Connection, household_id: int, user_id: int, barcode: str) -> int | None:
    """Fiche du foyer dont une bouteille visible porte ce code-barres."""
    access = require(conn, household_id, user_id)
    for row in conn.execute(
        "SELECT b.item_id, b.place_id, i.type FROM cellar_bottles b JOIN cellar_items i ON i.id = b.item_id"
        " WHERE i.household_id = ? AND b.barcode = ? ORDER BY b.status IN ('cellar', 'opened') DESC, b.id DESC",
        (household_id, barcode),
    ):
        if _bottle_visible(access, row["type"], row["place_id"]):
            return row["item_id"]
    return None


# Mots trop courants pour rapprocher deux fiches (« 12 ans » ne fait pas un doublon).
MATCH_STOP_WORDS = {
    "ans", "years", "year", "old", "les", "des", "the", "and", "aux", "sur", "domaine", "chateau", "maison", "distillerie",
    "distillery", "distilleries", "rhumerie", "whisky", "whiskey", "rhum", "rum", "gin", "single", "malt", "cuvee",
    "brasserie", "brewery", "brewing", "biere", "beer",
}


def matches(conn: sqlite3.Connection, household_id: int, user_id: int, item_type: str, name: str, producer: str, vintage: int | None, limit: int = 3) -> list[dict]:
    """Fiches proches d'une lecture d'étiquette (« déjà en cave ? ») : même type, nom ou producteur communs."""
    access = require(conn, household_id, user_id)
    words = [w for w in fold(f"{name} {producer}").split() if len(w) > 2 and w not in MATCH_STOP_WORDS][:8]
    if not words or item_type not in TYPES:
        return []
    clauses = " OR ".join(["fold(name) LIKE ? OR fold(producer) LIKE ?"] * len(words))
    params = [p for w in words for p in (f"%{w}%", f"%{w}%")]
    found = _visible_items(conn, household_id, access, user_id, date.today(), f"AND type = ? AND ({clauses})", (item_type, *params))

    def score(i: dict) -> tuple:
        text = fold(f"{i['name']} {i['producer']}").split()
        common = sum(w in text for w in words)
        return (-common, i["vintage"] != vintage, -i["count"])

    found.sort(key=score)
    keys = ("id", "type", "name", "producer", "vintage", "color", "count")
    return [{k: i[k] for k in keys} for i in found[:limit]]


# --- Écriture : fiches


def _store_origin(conn: sqlite3.Connection, item_id: int, origin: dict[str, dict]) -> None:
    conn.executemany(
        "INSERT INTO cellar_provenance (item_id, field, source, method, confidence, reader) VALUES (?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (item_id, field) DO UPDATE SET source = excluded.source, method = excluded.method,"
        " confidence = excluded.confidence, reader = excluded.reader, imported_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        [(item_id, f, o["source"], o["method"], o["confidence"], o["reader"]) for f, o in origin.items()],
    )


def _insert_bottles(conn: sqlite3.Connection, item_id: int, bottles: list[dict]) -> list[int]:
    ids = []
    for bottle in bottles:
        _slot_free(conn, bottle)
        cursor = conn.execute(
            "INSERT INTO cellar_bottles (item_id, place_id, slot_row, slot_col, volume_ml, price, purchased_on, purchased_at, gift, gift_from, barcode, best_before)"
            " VALUES (:item_id, :place_id, :slot_row, :slot_col, :volume_ml, :price, :purchased_on, :purchased_at, :gift, :gift_from, :barcode, :best_before)",
            {**bottle, "item_id": item_id},
        )
        ids.append(cursor.lastrowid)
    return ids


def _clean_bottles(conn: sqlite3.Connection, household_id: int, access: dict, bottles: list[dict]) -> list[dict]:
    if len(bottles) > MAX_BOTTLES:
        raise CellarError("too_many_bottles")
    cleaned = [clean_bottle(conn, household_id, access, b) for b in bottles]
    slots = [(b["place_id"], b["slot_row"], b["slot_col"]) for b in cleaned if b["slot_row"] is not None]
    if len(slots) != len(set(slots)):
        raise CellarError("slot_taken", 409)
    return cleaned


def create_item(
    conn: sqlite3.Connection, user_id: int, household_id: int, data: dict, bottles: list[dict], origin: dict | None = None,
    tasting: dict | None = None, rebuy: bool = False, today: date | None = None,
) -> int:
    """Nouvelle fiche avec ses premières bouteilles. Avec une limite d'emplacements, au moins une
    bouteille rangée dans un emplacement permis (sinon la personne ne verrait pas sa fiche).

    « Goûté ailleurs » : sans bouteille, avec une dégustation (note ou commentaire) et, si
    `rebuy`, la marque « À acheter »."""
    access = require(conn, household_id, user_id, write=True)
    values = clean_item(data)
    if not _type_allowed(access, values["type"]):
        raise CellarError("type_invalid")
    if values["photo_id"] and not photos.exists(conn, values["photo_id"]):
        raise CellarError("photo_invalid")
    cleaned = _clean_bottles(conn, household_id, access, bottles)
    if access["cellar_places"] is not None and not cleaned:
        raise CellarError("place_required")
    clean = clean_origin(origin)
    first = None
    if tasting is not None:
        if cleaned:
            raise CellarError("tasting_with_bottles")
        first = _clean_tasting(tasting, today or date.today())
        if first["rating"] is None and not first["comment"]:
            raise CellarError("tasting_empty")
    with transaction(conn):
        cursor = conn.execute(
            "INSERT INTO cellar_items (household_id, type, subtype, name, producer, country, region, vintage, abv, details, photo_id, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                household_id, values["type"], values["subtype"], values["name"], values["producer"], values["country"],
                values["region"], values["vintage"], values["abv"], json.dumps(values["details"], ensure_ascii=False),
                values["photo_id"], user_id,
            ),
        )
        item_id = cursor.lastrowid
        _insert_bottles(conn, item_id, cleaned)
        _store_origin(conn, item_id, clean)
        if first is not None:
            _insert_tasting(conn, item_id, user_id, None, first)
        if rebuy:
            _mark_rebuy(conn, item_id)
    return item_id


def update_item(conn: sqlite3.Connection, item_id: int, user_id: int, data: dict) -> int:
    """Modifie une fiche ; un champ changé perd sa provenance (il vient désormais de la personne).
    Le type ne change pas (les détails en dépendent)."""
    row, access = _item_access(conn, item_id, user_id, write=True)
    values = clean_item({**data, "type": row["type"]})
    if values["photo_id"] and values["photo_id"] != row["photo_id"] and not photos.exists(conn, values["photo_id"]):
        raise CellarError("photo_invalid")
    old_details = json.loads(row["details"])
    changed = [f for f in ITEM_FIELDS if values[f] != row[f]]
    changed += [k for k in set(old_details) | set(values["details"]) if old_details.get(k) != values["details"].get(k)]
    if values["photo_id"] != row["photo_id"]:
        changed.append("photo")
    with transaction(conn):
        conn.execute(
            "UPDATE cellar_items SET subtype = ?, name = ?, producer = ?, country = ?, region = ?, vintage = ?, abv = ?,"
            " details = ?, photo_id = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (
                values["subtype"], values["name"], values["producer"], values["country"], values["region"], values["vintage"],
                values["abv"], json.dumps(values["details"], ensure_ascii=False), values["photo_id"], item_id,
            ),
        )
        conn.executemany("DELETE FROM cellar_provenance WHERE item_id = ? AND field = ?", [(item_id, f) for f in changed])
    return item_id


def apply_import(conn: sqlite3.Connection, item_id: int, user_id: int, data: dict, origin: dict[str, dict]) -> int:
    """Reprend dans une fiche des champs choisis par la personne depuis une source (mise à jour
    depuis La Maison du Whisky) : données complètes revalidées, provenance des champs repris."""
    row, _ = _item_access(conn, item_id, user_id, write=True)
    values = clean_item({**data, "type": row["type"]})
    if values["photo_id"] != row["photo_id"] and (values["photo_id"] is None or not photos.exists(conn, values["photo_id"])):
        raise CellarError("photo_invalid")
    origin = clean_origin(origin)
    with transaction(conn):
        conn.execute(
            "UPDATE cellar_items SET subtype = ?, name = ?, producer = ?, country = ?, region = ?, vintage = ?, abv = ?,"
            " details = ?, photo_id = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (
                values["subtype"], values["name"], values["producer"], values["country"], values["region"], values["vintage"],
                values["abv"], json.dumps(values["details"], ensure_ascii=False), values["photo_id"], item_id,
            ),
        )
        _store_origin(conn, item_id, origin)
    return item_id


def delete_item(conn: sqlite3.Connection, item_id: int, user_id: int) -> int:
    """Supprime la fiche et tout ce qui s'y rattache. Avec une limite d'emplacements, seulement si
    toutes ses bouteilles sont dans des emplacements permis."""
    row, access = _item_access(conn, item_id, user_id, write=True)
    if access["cellar_places"] is not None:
        outside = [b for b in _bottles_by_item(conn, [item_id])[item_id] if not _place_allowed(access, b["place_id"])]
        if outside:
            raise CellarError("read_only", 403)
    with transaction(conn):
        conn.execute("DELETE FROM cellar_items WHERE id = ?", (item_id,))
    return row["household_id"]


def _touch(conn: sqlite3.Connection, item_id: int) -> None:
    conn.execute("UPDATE cellar_items SET updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?", (item_id,))


def _mark_rebuy(conn: sqlite3.Connection, item_id: int) -> None:
    conn.execute(
        "UPDATE cellar_items SET rebuy_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ? AND rebuy_at IS NULL", (item_id,)
    )


def _clear_rebuy(conn: sqlite3.Connection, item_id: int) -> None:
    conn.execute("UPDATE cellar_items SET rebuy_at = NULL WHERE id = ?", (item_id,))


def set_rebuy(conn: sqlite3.Connection, item_id: int, user_id: int, on: bool) -> int:
    """Marque « À racheter », commune au foyer : posée ou enlevée à la main (écriture requise).
    Une marque déjà posée garde sa date."""
    _item_access(conn, item_id, user_id, write=True)
    with transaction(conn):
        if on:
            _mark_rebuy(conn, item_id)
        else:
            _clear_rebuy(conn, item_id)
    return item_id


# --- Écriture : bouteilles


def add_bottles(conn: sqlite3.Connection, item_id: int, user_id: int, bottles: list[dict]) -> list[int]:
    row, access = _item_access(conn, item_id, user_id, write=True)
    if not bottles:
        raise CellarError("bottles_required")
    cleaned = _clean_bottles(conn, row["household_id"], access, bottles)
    with transaction(conn):
        ids = _insert_bottles(conn, item_id, cleaned)
        # Ce vin est de nouveau en cave : plus à racheter.
        _clear_rebuy(conn, item_id)
        _touch(conn, item_id)
    return ids


def update_bottle(conn: sqlite3.Connection, bottle_id: int, user_id: int, data: dict) -> int:
    """Change l'emplacement, la case ou l'achat d'une bouteille (déplacer = choisir une autre case)."""
    bottle, access = _bottle_access(conn, bottle_id, user_id)
    values = clean_bottle(conn, bottle["household_id"], access, data)
    if bottle["status"] in IN_CELLAR:
        _slot_free(conn, values, except_id=bottle_id)
    with transaction(conn):
        conn.execute(
            "UPDATE cellar_bottles SET place_id = :place_id, slot_row = :slot_row, slot_col = :slot_col, volume_ml = :volume_ml,"
            " price = :price, purchased_on = :purchased_on, purchased_at = :purchased_at, gift = :gift, gift_from = :gift_from, barcode = :barcode,"
            " best_before = :best_before WHERE id = :id",
            {**values, "id": bottle_id},
        )
        _touch(conn, bottle["item_id"])
    return bottle["item_id"]


def swap_bottles(conn: sqlite3.Connection, first_id: int, second_id: int, user_id: int) -> None:
    """Échange les places de deux bouteilles en cave (une case occupée devient la destination)."""
    first, _ = _bottle_access(conn, first_id, user_id)
    second, _ = _bottle_access(conn, second_id, user_id)
    if first_id == second_id or first["household_id"] != second["household_id"]:
        raise CellarError("swap_invalid")
    if first["status"] not in IN_CELLAR or second["status"] not in IN_CELLAR:
        raise CellarError("swap_invalid")
    with transaction(conn):
        # La case de la première est libérée le temps de l'échange (index unique des cases).
        conn.execute("UPDATE cellar_bottles SET slot_row = NULL, slot_col = NULL WHERE id = ?", (first_id,))
        conn.execute(
            "UPDATE cellar_bottles SET place_id = ?, slot_row = ?, slot_col = ? WHERE id = ?",
            (first["place_id"], first["slot_row"], first["slot_col"], second_id),
        )
        conn.execute(
            "UPDATE cellar_bottles SET place_id = ?, slot_row = ?, slot_col = ? WHERE id = ?",
            (second["place_id"], second["slot_row"], second["slot_col"], first_id),
        )


OPENED_LEVEL = 3  # Niveau d'une bouteille entamée sans niveau dit : ¾.
FULL = 4


def open_bottle(conn: sqlite3.Connection, bottle_id: int, user_id: int, day: date, level: int = OPENED_LEVEL) -> int:
    """Bouteille entamée (un spiritueux, un vin gardé ouvert) : elle reste à sa place, à ¾ si
    le niveau n'est pas dit."""
    bottle, _ = _bottle_access(conn, bottle_id, user_id)
    if bottle["status"] != "cellar" or bottle["type"] == "beer":
        # Une bière ne s'entame pas : elle sort, bue.
        raise CellarError("status_invalid", 409)
    if isinstance(level, bool) or level not in LEVELS:
        raise CellarError("level_invalid")
    with transaction(conn):
        conn.execute("UPDATE cellar_bottles SET status = 'opened', opened_on = ?, level = ? WHERE id = ?", (day.isoformat(), level, bottle_id))
        _touch(conn, bottle["item_id"])
    return bottle["item_id"]


def set_level(conn: sqlite3.Connection, bottle_id: int, user_id: int, level, day: date | None = None) -> int:
    """Niveau d'une bouteille en cave, par quarts. Sous « pleine », une bouteille fermée est
    entamée ce jour-là ; « pleine » referme une bouteille entamée (l'entame est annulée)."""
    bottle, _ = _bottle_access(conn, bottle_id, user_id)
    if bottle["status"] not in IN_CELLAR or bottle["type"] == "beer":
        raise CellarError("status_invalid", 409)
    if isinstance(level, bool) or level not in LEVELS:
        raise CellarError("level_invalid")
    with transaction(conn):
        if level == FULL:
            conn.execute("UPDATE cellar_bottles SET status = 'cellar', opened_on = NULL, level = NULL WHERE id = ?", (bottle_id,))
        elif bottle["status"] == "cellar":
            opened_on = (day or datetime.now(UTC).date()).isoformat()
            conn.execute("UPDATE cellar_bottles SET status = 'opened', opened_on = ?, level = ? WHERE id = ?", (opened_on, level, bottle_id))
        else:
            conn.execute("UPDATE cellar_bottles SET level = ? WHERE id = ?", (level, bottle_id))
        _touch(conn, bottle["item_id"])
    return bottle["item_id"]


def take_out(
    conn: sqlite3.Connection, bottle_id: int, user_id: int, status: str, day: date, tasting: dict | None = None,
    rebuy: bool = False,
) -> int:
    """Sortie d'une bouteille (bue, offerte, cassée), avec une dégustation facultative.
    La case est libérée ; la bouteille reste dans l'historique de la fiche. `rebuy` : la
    personne a coché « À racheter » (proposé à la sortie de la dernière bouteille)."""
    bottle, _ = _bottle_access(conn, bottle_id, user_id)
    if status not in OUT:
        raise CellarError("status_invalid")
    if bottle["status"] not in IN_CELLAR:
        raise CellarError("status_invalid", 409)
    clean = _clean_tasting(tasting, day) if tasting else None
    with transaction(conn):
        conn.execute(
            "UPDATE cellar_bottles SET status = ?, out_on = ?, slot_row = NULL, slot_col = NULL WHERE id = ?",
            (status, day.isoformat(), bottle_id),
        )
        if clean:
            _insert_tasting(conn, bottle["item_id"], user_id, bottle_id, clean)
        if rebuy:
            _mark_rebuy(conn, bottle["item_id"])
        _touch(conn, bottle["item_id"])
    return bottle["item_id"]


def _slot_back(conn: sqlite3.Connection, bottle, slot_row, slot_col) -> tuple:
    """Case où remettre une bouteille sortie (« Annuler » juste après la sortie) : seulement
    une case de son emplacement, dans la grille et encore libre ; sinon, pas de case."""
    if slot_row is None or slot_col is None or bottle["place_id"] is None:
        return None, None
    place = conn.execute("SELECT * FROM cellar_places WHERE id = ?", (bottle["place_id"],)).fetchone()
    if place is None or place["kind"] != "grid" or not (1 <= slot_row <= place["rows"] and 1 <= slot_col <= place["cols"]):
        return None, None
    try:
        _slot_free(conn, {"place_id": place["id"], "slot_row": slot_row, "slot_col": slot_col}, except_id=bottle["id"])
    except CellarError:
        return None, None
    return slot_row, slot_col


def restore(conn: sqlite3.Connection, bottle_id: int, user_id: int, slot_row: int | None = None, slot_col: int | None = None) -> int:
    """Annule une sortie ou une ouverture. Une bouteille sortie revient comme elle était : entamée
    (avec son niveau) si elle l'était, dans la case donnée si elle est encore libre, sinon sans case."""
    bottle, _ = _bottle_access(conn, bottle_id, user_id)
    if bottle["status"] == "cellar":
        raise CellarError("status_invalid", 409)
    with transaction(conn):
        if bottle["status"] == "opened":
            conn.execute("UPDATE cellar_bottles SET status = 'cellar', opened_on = NULL, level = NULL WHERE id = ?", (bottle_id,))
        else:
            row, col = _slot_back(conn, bottle, slot_row, slot_col)
            status = "opened" if bottle["opened_on"] else "cellar"
            conn.execute(
                "UPDATE cellar_bottles SET status = ?, out_on = NULL, slot_row = ?, slot_col = ? WHERE id = ?",
                (status, row, col, bottle_id),
            )
            _clear_rebuy(conn, bottle["item_id"])
        _touch(conn, bottle["item_id"])
    return bottle["item_id"]


def delete_bottle(conn: sqlite3.Connection, bottle_id: int, user_id: int) -> int:
    """Retire une bouteille saisie par erreur (pour une bouteille bue, préférer la sortie)."""
    bottle, _ = _bottle_access(conn, bottle_id, user_id)
    with transaction(conn):
        conn.execute("DELETE FROM cellar_bottles WHERE id = ?", (bottle_id,))
        _touch(conn, bottle["item_id"])
    return bottle["item_id"]


# --- Avis et dégustations (personnels : l'accès en lecture suffit)


def set_review(conn: sqlite3.Connection, item_id: int, user_id: int, rating, comment: str) -> None:
    _item_access(conn, item_id, user_id)
    value = rating_in(rating)
    text = str(comment or "").strip()
    if len(text) > 5000:
        raise CellarError("comment_invalid")
    with transaction(conn):
        if value is None and not text:
            conn.execute("DELETE FROM cellar_reviews WHERE item_id = ? AND user_id = ?", (item_id, user_id))
        else:
            conn.execute(
                "INSERT INTO cellar_reviews (item_id, user_id, rating, comment) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (item_id, user_id) DO UPDATE SET rating = excluded.rating, comment = excluded.comment,"
                " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
                (item_id, user_id, value, text),
            )


def _clean_tasting(data: dict, today: date) -> dict:
    tasted_on = _date(data.get("tasted_on")) or today.isoformat()
    if date.fromisoformat(tasted_on) > today:
        raise CellarError("date_invalid")
    comment = str(data.get("comment") or "").strip()
    if len(comment) > 5000:
        raise CellarError("comment_invalid")
    guests = _list(data.get("guests"), "guests_invalid", limit=MAX_GUESTS)
    place = _text(data.get("place"), TASTING_PLACE_MAX, "tasting_place_invalid")
    return {"tasted_on": tasted_on, "rating": rating_in(data.get("rating")), "comment": comment, "guests": guests, "place": place}


def _insert_tasting(conn: sqlite3.Connection, item_id: int, user_id: int, bottle_id: int | None, clean: dict) -> int:
    cursor = conn.execute(
        "INSERT INTO cellar_tastings (item_id, user_id, bottle_id, tasted_on, rating, comment, guests, place) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (item_id, user_id, bottle_id, clean["tasted_on"], clean["rating"], clean["comment"], json.dumps(clean["guests"], ensure_ascii=False), clean["place"]),
    )
    return cursor.lastrowid


def add_tasting(conn: sqlite3.Connection, item_id: int, user_id: int, data: dict, today: date) -> int:
    _item_access(conn, item_id, user_id)
    clean = _clean_tasting(data, today)
    with transaction(conn):
        return _insert_tasting(conn, item_id, user_id, None, clean)


def _own_tasting(conn: sqlite3.Connection, tasting_id: int, user_id: int):
    row = conn.execute("SELECT * FROM cellar_tastings WHERE id = ?", (tasting_id,)).fetchone()
    if row is None:
        raise CellarError("not_found", 404)
    _item_access(conn, row["item_id"], user_id)
    if row["user_id"] != user_id:
        # Chacun ne change que ses propres dégustations.
        raise CellarError("read_only", 403)
    return row


def update_tasting(conn: sqlite3.Connection, tasting_id: int, user_id: int, data: dict, today: date) -> int:
    row = _own_tasting(conn, tasting_id, user_id)
    clean = _clean_tasting(data, today)
    with transaction(conn):
        conn.execute(
            "UPDATE cellar_tastings SET tasted_on = ?, rating = ?, comment = ?, guests = ?, place = ? WHERE id = ?",
            (clean["tasted_on"], clean["rating"], clean["comment"], json.dumps(clean["guests"], ensure_ascii=False), clean["place"], tasting_id),
        )
    return row["item_id"]


def delete_tasting(conn: sqlite3.Connection, tasting_id: int, user_id: int) -> int:
    row = _own_tasting(conn, tasting_id, user_id)
    with transaction(conn):
        conn.execute("DELETE FROM cellar_tastings WHERE id = ?", (tasting_id,))
    return row["item_id"]


# --- Écriture : emplacements (accès en écriture à toute la cave)


def clean_place(data: dict) -> dict:
    kind = data.get("kind")
    if kind not in PLACE_KINDS:
        raise CellarError("kind_invalid")
    rows = cols = None
    if kind == "grid":
        rows = _int(data.get("rows"), 1, GRID_MAX, "grid_invalid")
        cols = _int(data.get("cols"), 1, GRID_MAX, "grid_invalid")
        if rows is None or cols is None:
            raise CellarError("grid_invalid")
    return {
        "room": _text(data.get("room"), 40, "room_invalid", required=True),
        "name": _text(data.get("name"), 40, "name_invalid", required=True),
        "kind": kind,
        "rows": rows,
        "cols": cols,
        "position": _int(data.get("position"), 0, 10_000, "position_invalid") or 0,
    }


def _place_name_free(conn: sqlite3.Connection, household_id: int, values: dict, except_id: int | None = None) -> None:
    taken = conn.execute(
        "SELECT 1 FROM cellar_places WHERE household_id = ? AND room = ? AND name = ? AND id IS NOT ?",
        (household_id, values["room"], values["name"], except_id),
    ).fetchone()
    if taken:
        raise CellarError("name_taken", 409)


def _require_manage(conn: sqlite3.Connection, household_id: int, user_id: int) -> None:
    access = require(conn, household_id, user_id, write=True)
    if access["cellar_places"] is not None:
        raise CellarError("read_only", 403)


def add_place(conn: sqlite3.Connection, household_id: int, user_id: int, data: dict) -> int:
    _require_manage(conn, household_id, user_id)
    values = clean_place(data)
    _place_name_free(conn, household_id, values)
    with transaction(conn):
        cursor = conn.execute(
            "INSERT INTO cellar_places (household_id, room, name, kind, rows, cols, position) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (household_id, values["room"], values["name"], values["kind"], values["rows"], values["cols"], values["position"]),
        )
    return cursor.lastrowid


def update_place(conn: sqlite3.Connection, place_id: int, user_id: int, data: dict) -> int:
    """Renomme, change le genre ou la taille ; refusé si une bouteille en cave perdrait sa case."""
    row, _ = _place_row(conn, place_id, user_id, manage=True)
    values = clean_place(data)
    _place_name_free(conn, row["household_id"], values, place_id)
    outside = conn.execute(
        "SELECT COUNT(*) FROM cellar_bottles WHERE place_id = ? AND slot_row IS NOT NULL AND status IN ('cellar', 'opened')"
        " AND (? IS NULL OR slot_row > ? OR slot_col > ?)",
        (place_id, values["rows"], values["rows"], values["cols"]),
    ).fetchone()[0]
    if outside:
        raise CellarError("slots_used", 409)
    with transaction(conn):
        if values["kind"] != "grid":
            # Les bouteilles sorties gardaient leur ancienne case pour mémoire : elle n'a plus de sens.
            conn.execute("UPDATE cellar_bottles SET slot_row = NULL, slot_col = NULL WHERE place_id = ?", (place_id,))
        conn.execute(
            "UPDATE cellar_places SET room = ?, name = ?, kind = ?, rows = ?, cols = ?, position = ? WHERE id = ?",
            (values["room"], values["name"], values["kind"], values["rows"], values["cols"], values["position"], place_id),
        )
    return row["household_id"]


def delete_place(conn: sqlite3.Connection, place_id: int, user_id: int) -> int:
    """Supprime l'emplacement ; ses bouteilles restent dans la cave, sans emplacement."""
    row, _ = _place_row(conn, place_id, user_id, manage=True)
    with transaction(conn):
        conn.execute("UPDATE cellar_bottles SET place_id = NULL, slot_row = NULL, slot_col = NULL WHERE place_id = ?", (place_id,))
        conn.execute("DELETE FROM cellar_places WHERE id = ?", (place_id,))
    return row["household_id"]


# --- Export


def translation_export(conn: sqlite3.Connection, kind: str, object_id: int) -> list[dict]:
    from . import translation  # import tardif : translation importe vision, qui importe ce module

    return translation.export(conn, kind, object_id)


def export(conn: sqlite3.Connection, user_id: int, family: bool) -> list[dict]:
    """Cave des foyers que la personne voit (dans la limite de ses accès), ou de tous pour la famille."""
    if family:
        targets = [(row["id"], None) for row in conn.execute("SELECT id FROM households ORDER BY id")]
    else:
        targets = [(h["id"], households.access(conn, h["id"], user_id)) for h in readable_households(conn, user_id)]
    result = []
    for household_id, access in targets:
        access = access or dict(households.FULL_ACCESS)
        rows = conn.execute("SELECT * FROM cellar_items WHERE household_id = ? ORDER BY id", (household_id,)).fetchall()
        bottles = _bottles_by_item(conn, [r["id"] for r in rows])
        place_list = _places(conn, household_id, access)
        items = []
        for row in rows:
            mine = [b for b in bottles[row["id"]] if _place_allowed(access, b["place_id"])]
            if not _type_allowed(access, row["type"]) or (access["cellar_places"] is not None and not mine):
                continue
            items.append({
                **{k: row[k] for k in ("id", "type", "subtype", "name", "producer", "country", "region", "vintage", "abv", "photo_id", "rebuy_at", "created_by", "created_at", "updated_at", "lang")},
                "translations": translation_export(conn, "cellar", row["id"]),
                "details": json.loads(row["details"]),
                "provenance": provenance(conn, row["id"]),
                "bottles": [
                    {k: b[k] for k in ("id", "place_id", "slot_row", "slot_col", "volume_ml", "price", "purchased_on", "purchased_at", "gift", "gift_from", "barcode", "best_before", "status", "opened_on", "level", "out_on", "created_at")}
                    for b in mine
                ],
                "reviews": [
                    {"user_id": r["user_id"], "rating": rating_out(r["rating"]), "comment": r["comment"], "updated_at": r["updated_at"]}
                    for r in conn.execute("SELECT * FROM cellar_reviews WHERE item_id = ? ORDER BY user_id", (row["id"],))
                ],
                "tastings": [
                    {
                        "user_id": t["user_id"], "bottle_id": t["bottle_id"], "tasted_on": t["tasted_on"], "rating": rating_out(t["rating"]),
                        "comment": t["comment"], "guests": json.loads(t["guests"]), "place": t["place"], "created_at": t["created_at"],
                    }
                    for t in conn.execute("SELECT * FROM cellar_tastings WHERE item_id = ? ORDER BY tasted_on, id", (row["id"],))
                ],
            })
        # Références de vin du foyer (infos principales lues sur GrapeMinds).
        wines = [
            {"producer_key": w["producer_key"], "name_key": w["name_key"], "grapeminds_id": w["grapeminds_id"], "data": json.loads(w["data"]), "enriched_at": w["enriched_at"]}
            for w in conn.execute("SELECT * FROM cellar_wines WHERE household_id = ? ORDER BY id", (household_id,))
        ]
        if not items and not place_list and not wines:
            continue
        result.append({
            "household_id": household_id,
            "places": [{k: p[k] for k in ("id", "room", "name", "kind", "rows", "cols", "position")} for p in place_list],
            "items": items,
            "wines": wines,
        })
    return result
