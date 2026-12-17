"""Stock d'un foyer : emplacements, produits, lots et alertes.

Chaque foyer a son stock. Ce que la personne peut en faire vient de son accès
au stock du foyer (`households.access`) : « read » pour voir, « write » pour
changer. Sans accès, le foyer est traité comme inexistant.

Une quantité est rangée sur le lot, dans l'unité du produit. Un produit sans
lot n'est plus en stock mais reste connu, avec son seuil et sa marque
« habituel », pour être racheté.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta

from . import households, openfoodfacts, photos
from .units import fold

UNITS = ("", "g", "kg", "ml", "cl", "l", "jar", "can", "packet", "sachet")
CATEGORIES = ("fresh", "dry", "frozen", "grocery", "drinks", "household", "other")
# Emplacements de départ d'un foyer, modifiables ensuite (noms dans la langue de l'installation).
# Emplacements de départ, dans la langue de la personne qui ouvre le stock la première.
DEFAULT_LOCATIONS = {
    "fr": ("Frigo", "Congélateur", "Placard", "Cellier"),
    "en": ("Fridge", "Freezer", "Cupboard", "Pantry"),
}
# « Bientôt périmé » : à consommer avant (DLC) dans 3 jours, de préférence avant (DDM) dans 7 jours.
SOON_USE_BY = 3
SOON_BEST_BEFORE = 7
MAX_QUANTITY = 1_000_000
# Champs dont la provenance est gardée quand ils viennent d'Open Food Facts.
PROVENANCE_FIELDS = ("name", "brand", "unit", "photo")
CONFIDENCES = ("high", "medium", "low")


class StockError(Exception):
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


def level(conn: sqlite3.Connection, household_id: int, user_id: int) -> str:
    return households.access(conn, household_id, user_id)["stock"]


def require(conn: sqlite3.Connection, household_id: int, user_id: int, write: bool = False) -> str:
    """Vérifie l'accès au stock du foyer ; « not_found » sans accès, « read_only » s'il faut écrire."""
    current = level(conn, household_id, user_id)
    if current == "none":
        raise StockError("not_found", 404)
    if write and current != "write":
        raise StockError("read_only", 403)
    return current


def _product_household(conn: sqlite3.Connection, product_id: int) -> int:
    row = conn.execute("SELECT household_id FROM stock_products WHERE id = ?", (product_id,)).fetchone()
    if row is None:
        raise StockError("not_found", 404)
    return row["household_id"]


def _lot_product(conn: sqlite3.Connection, lot_id: int) -> int:
    row = conn.execute("SELECT product_id FROM stock_lots WHERE id = ?", (lot_id,)).fetchone()
    if row is None:
        raise StockError("not_found", 404)
    return row["product_id"]


def _location_household(conn: sqlite3.Connection, location_id: int) -> int:
    row = conn.execute("SELECT household_id FROM stock_locations WHERE id = ?", (location_id,)).fetchone()
    if row is None:
        raise StockError("not_found", 404)
    return row["household_id"]


def readable_households(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    """Foyers dont la personne voit le stock, avec son niveau d'accès."""
    result = []
    for household in households.overview(conn, user_id)["mine"]:
        access = household["access"]["stock"]
        if access != "none":
            result.append({"id": household["id"], "name": household["name"], "access": access})
    return result


def current_household(conn: sqlite3.Connection, user_id: int, requested: int | None = None) -> int | None:
    """Foyer affiché : celui demandé (retenu pour la suite), sinon le dernier choisi, sinon le premier."""
    readable = [h["id"] for h in readable_households(conn, user_id)]
    if requested is not None:
        if requested not in readable:
            raise StockError("not_found", 404)
        conn.execute(
            "INSERT INTO stock_user (user_id, household_id) VALUES (?, ?)"
            " ON CONFLICT (user_id) DO UPDATE SET household_id = excluded.household_id",
            (user_id, requested),
        )
        return requested
    row = conn.execute("SELECT household_id FROM stock_user WHERE user_id = ?", (user_id,)).fetchone()
    if row and row["household_id"] in readable:
        return row["household_id"]
    return readable[0] if readable else None


# --- Validation


def _text(value, limit: int, code: str, required: bool = True) -> str:
    text = " ".join(str(value or "").split())
    if (required and not text) or len(text) > limit:
        raise StockError(code)
    return text


def _date(value) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as error:
        raise StockError("date_invalid") from error


def _quantity(value, code: str = "quantity_invalid") -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise StockError(code) from error
    if not 0 < number <= MAX_QUANTITY:
        raise StockError(code)
    return number


def clean_lot(lot: dict) -> dict:
    return {
        "quantity": _quantity(lot.get("quantity")),
        "purchased_on": _date(lot.get("purchased_on")),
        "use_by": _date(lot.get("use_by")),
        "best_before": _date(lot.get("best_before")),
    }


def clean_product(conn: sqlite3.Connection, household_id: int, data: dict) -> dict:
    location_id = data.get("location_id")
    if location_id is not None and _location_household(conn, location_id) != household_id:
        raise StockError("location_invalid")
    if data.get("category", "other") not in CATEGORIES:
        raise StockError("category_invalid")
    if data.get("unit", "") not in UNITS:
        raise StockError("unit_invalid")
    threshold = data.get("threshold")
    barcode = (data.get("barcode") or "").strip() or None
    if barcode is not None and not openfoodfacts.valid_barcode(barcode):
        raise StockError("barcode_invalid")
    photo_id = data.get("photo_id") or None
    if photo_id is not None and not photos.exists(conn, photo_id):
        raise StockError("photo_invalid")
    return {
        "name": _text(data.get("name"), 120, "name_invalid"),
        "brand": _text(data.get("brand"), 80, "brand_invalid", required=False),
        "category": data.get("category", "other"),
        "unit": data.get("unit", ""),
        "location_id": location_id,
        "threshold": None if threshold in (None, "") else _quantity(threshold, "threshold_invalid"),
        "usual": bool(data.get("usual", False)),
        "barcode": barcode,
        "photo_id": photo_id,
    }


def _barcode_free(conn: sqlite3.Connection, household_id: int, barcode: str | None, except_id: int | None = None) -> None:
    if barcode is None:
        return
    row = conn.execute("SELECT id FROM stock_products WHERE household_id = ? AND barcode = ?", (household_id, barcode)).fetchone()
    if row and row["id"] != except_id:
        raise StockError("barcode_taken", 409)


def find_by_barcode(conn: sqlite3.Connection, household_id: int, barcode: str) -> int | None:
    row = conn.execute("SELECT id FROM stock_products WHERE household_id = ? AND barcode = ?", (household_id, barcode)).fetchone()
    return row["id"] if row else None


# --- Emplacements


def ensure_locations(conn: sqlite3.Connection, household_id: int, language: str = "fr") -> None:
    """Un stock tout neuf (sans emplacement ni produit) reçoit les emplacements de départ."""
    empty = conn.execute(
        "SELECT NOT EXISTS (SELECT 1 FROM stock_locations WHERE household_id = ?)"
        " AND NOT EXISTS (SELECT 1 FROM stock_products WHERE household_id = ?)",
        (household_id, household_id),
    ).fetchone()[0]
    if empty:
        conn.executemany(
            "INSERT INTO stock_locations (household_id, name, position) VALUES (?, ?, ?)",
            [(household_id, name, index) for index, name in enumerate(DEFAULT_LOCATIONS.get(language, DEFAULT_LOCATIONS["fr"]))],
        )


def locations(conn: sqlite3.Connection, household_id: int) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT id, name FROM stock_locations WHERE household_id = ? ORDER BY position, id", (household_id,)
        )
    ]


def _location_name_free(conn: sqlite3.Connection, household_id: int, name: str, except_id: int | None = None) -> None:
    taken = conn.execute(
        "SELECT 1 FROM stock_locations WHERE household_id = ? AND name = ? AND id IS NOT ?",
        (household_id, name, except_id),
    ).fetchone()
    if taken:
        raise StockError("location_taken", 409)


def add_location(conn: sqlite3.Connection, household_id: int, user_id: int, name: str) -> int:
    require(conn, household_id, user_id, write=True)
    name = _text(name, 40, "location_name_invalid")
    _location_name_free(conn, household_id, name)
    position = conn.execute(
        "SELECT COALESCE(MAX(position), -1) + 1 FROM stock_locations WHERE household_id = ?", (household_id,)
    ).fetchone()[0]
    return conn.execute(
        "INSERT INTO stock_locations (household_id, name, position) VALUES (?, ?, ?)", (household_id, name, position)
    ).lastrowid


def rename_location(conn: sqlite3.Connection, location_id: int, user_id: int, name: str) -> int:
    household_id = _location_household(conn, location_id)
    require(conn, household_id, user_id, write=True)
    name = _text(name, 40, "location_name_invalid")
    _location_name_free(conn, household_id, name, location_id)
    conn.execute("UPDATE stock_locations SET name = ? WHERE id = ?", (name, location_id))
    return household_id


def delete_location(conn: sqlite3.Connection, location_id: int, user_id: int) -> int:
    """Supprime l'emplacement ; ses produits restent, « sans emplacement »."""
    household_id = _location_household(conn, location_id)
    require(conn, household_id, user_id, write=True)
    conn.execute("DELETE FROM stock_locations WHERE id = ?", (location_id,))
    return household_id


# --- Lecture


def _summary(product: sqlite3.Row, lots: list[sqlite3.Row], today: date) -> dict:
    quantity = sum(lot["quantity"] for lot in lots)
    use_by = min((lot["use_by"] for lot in lots if lot["use_by"]), default=None)
    best_before = min((lot["best_before"] for lot in lots if lot["best_before"]), default=None)
    # Date affichée : la plus proche des deux, la DLC d'abord à égalité.
    dates = [(d, kind) for d, kind in ((use_by, "use_by"), (best_before, "best_before")) if d]
    next_date, next_kind = min(dates) if dates else (None, None)
    soon = bool(
        (use_by and use_by <= (today + timedelta(days=SOON_USE_BY)).isoformat())
        or (best_before and best_before <= (today + timedelta(days=SOON_BEST_BEFORE)).isoformat())
    )
    return {
        "id": product["id"],
        "name": product["name"],
        "brand": product["brand"],
        "category": product["category"],
        "unit": product["unit"],
        "location_id": product["location_id"],
        "threshold": product["threshold"],
        "usual": bool(product["usual"]),
        "barcode": product["barcode"],
        "photo_id": product["photo_id"],
        "quantity": quantity,
        "lots_count": len(lots),
        "next_date": next_date,
        "next_kind": next_kind,
        "expired": bool(next_date and next_date < today.isoformat()),
        "soon": soon,
        "below": product["threshold"] is not None and quantity < product["threshold"],
    }


def _lots(conn: sqlite3.Connection, product_ids: list[int]) -> dict[int, list[sqlite3.Row]]:
    found: dict[int, list] = {pid: [] for pid in product_ids}
    if not product_ids:
        return found
    marks = ",".join("?" * len(product_ids))
    # Le lot qui périme le plus tôt d'abord ; les lots sans date à la fin.
    for lot in conn.execute(
        f"SELECT * FROM stock_lots WHERE product_id IN ({marks})"
        " ORDER BY COALESCE(MIN(COALESCE(use_by, '9999'), COALESCE(best_before, '9999')), '9999'), id",
        product_ids,
    ):
        found[lot["product_id"]].append(lot)
    return found


def overview(conn: sqlite3.Connection, user_id: int, requested: int | None, today: date, language: str = "fr") -> dict:
    """Stock du foyer affiché, rangé par emplacement, avec les compteurs des filtres."""
    readable = readable_households(conn, user_id)
    household_id = current_household(conn, user_id, requested)
    if household_id is None:
        return {"households": readable, "household": None, "locations": [], "products": [], "units": list(UNITS), "categories": list(CATEGORIES)}
    access = require(conn, household_id, user_id)
    if access == "write":
        ensure_locations(conn, household_id, language)
    rows = conn.execute(
        "SELECT p.* FROM stock_products p LEFT JOIN stock_locations l ON l.id = p.location_id"
        " WHERE p.household_id = ? ORDER BY l.position IS NULL, l.position, p.name COLLATE NOCASE, p.id",
        (household_id,),
    ).fetchall()
    lots = _lots(conn, [row["id"] for row in rows])
    products = [_summary(row, lots[row["id"]], today) for row in rows]
    household = next(h for h in readable if h["id"] == household_id)
    return {
        "households": readable,
        "household": household,
        "locations": locations(conn, household_id),
        "products": products,
        "counts": {
            "soon": sum(p["soon"] for p in products),
            "below": sum(p["below"] for p in products),
            "usual": sum(p["usual"] for p in products),
        },
        "units": list(UNITS),
        "categories": list(CATEGORIES),
    }


ALERTS = ("soon", "below")


def alerts(conn: sqlite3.Connection, user_id: int, kind: str, today: date, limit: int) -> dict:
    """Tuile d'accueil : produits bientôt périmés ou sous le seuil du foyer affiché.

    Lecture seule (ne crée ni emplacement ni choix de foyer). Les bientôt périmés
    vont du plus proche au plus lointain ; les sous le seuil, du plus manquant au moins.
    """
    if kind not in ALERTS:
        raise ValueError(kind)
    readable = readable_households(conn, user_id)
    household_id = current_household(conn, user_id)
    if household_id is None:
        return {"household": None, "several": False, "items": [], "total": 0}
    rows = conn.execute("SELECT * FROM stock_products WHERE household_id = ?", (household_id,)).fetchall()
    lots = _lots(conn, [row["id"] for row in rows])
    found = [p for p in (_summary(row, lots[row["id"]], today) for row in rows) if p[kind]]
    if kind == "soon":
        found.sort(key=lambda p: (p["next_date"] or "9999", p["name"].casefold(), p["id"]))
    else:
        found.sort(key=lambda p: (p["quantity"] / p["threshold"] if p["threshold"] else 0, p["name"].casefold(), p["id"]))
    keys = ("id", "name", "unit", "quantity", "threshold", "next_date", "next_kind", "expired")
    household = next(h for h in readable if h["id"] == household_id)
    return {
        "household": {"id": household["id"], "name": household["name"]},
        "several": len(readable) > 1,
        "items": [{k: p[k] for k in keys} for p in found[:limit]],
        "total": len(found),
    }


def search(conn: sqlite3.Connection, user_id: int, q: str, today: date, limit: int) -> dict:
    """Recherche globale : produits du foyer affiché dont le nom ou la marque contient
    chaque mot cherché, sans tenir compte des accents. Lecture seule, comme alerts."""
    readable = readable_households(conn, user_id)
    household_id = current_household(conn, user_id)
    words = fold(q).split()
    if household_id is None or not words:
        return {"household": None, "items": [], "total": 0}
    where, params = [], [household_id]
    for word in words:
        like = "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(fold(name) LIKE ? ESCAPE '\\' OR fold(brand) LIKE ? ESCAPE '\\')")
        params += [like, like]
    rows = conn.execute(
        f"SELECT * FROM stock_products WHERE household_id = ? AND {' AND '.join(where)} ORDER BY fold(name), id",
        params,
    ).fetchall()
    lots = _lots(conn, [row["id"] for row in rows[:limit]])
    keys = ("id", "name", "brand", "category", "unit", "location_id", "quantity", "lots_count", "threshold", "usual", "next_date", "next_kind", "expired", "soon", "below")
    household = next(h for h in readable if h["id"] == household_id)
    return {
        "household": {"id": household["id"], "name": household["name"]},
        "items": [{k: p[k] for k in keys} for p in (_summary(row, lots[row["id"]], today) for row in rows[:limit])],
        "total": len(rows),
    }


def product(conn: sqlite3.Connection, product_id: int, user_id: int, today: date) -> dict:
    household_id = _product_household(conn, product_id)
    access = require(conn, household_id, user_id)
    row = conn.execute("SELECT * FROM stock_products WHERE id = ?", (product_id,)).fetchone()
    lots = _lots(conn, [product_id])[product_id]
    result = _summary(row, lots, today)
    result["lots"] = [
        {k: lot[k] for k in ("id", "quantity", "purchased_on", "use_by", "best_before")} for lot in lots
    ]
    name = conn.execute("SELECT name FROM households WHERE id = ?", (household_id,)).fetchone()["name"]
    result["household"] = {"id": household_id, "name": name, "access": access}
    result["provenance"] = provenance(conn, product_id)
    from . import stock_equivalences  # import tardif : le module s'appuie sur celui-ci

    result["equivalences"] = stock_equivalences.for_products(conn, [product_id])[product_id]
    result["locations"] = locations(conn, household_id)
    result["units"] = list(UNITS)
    result["categories"] = list(CATEGORIES)
    return result


# --- Écriture


def create_product(
    conn: sqlite3.Connection, user_id: int, household_id: int, data: dict, lots: list[dict], origin: dict | None = None,
) -> int:
    """Nouveau produit avec ses premiers lots (aucun : produit connu mais pas en stock).

    `origin` : confiance de chaque champ lu sur Open Food Facts ({"name": "high", …}).
    """
    require(conn, household_id, user_id, write=True)
    values = clean_product(conn, household_id, data)
    clean_lots = [clean_lot(lot) for lot in lots]
    _barcode_free(conn, household_id, values["barcode"])
    with transaction(conn):
        product_id = conn.execute(
            "INSERT INTO stock_products (household_id, location_id, name, brand, category, unit, threshold, usual, barcode, photo_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (household_id, values["location_id"], values["name"], values["brand"], values["category"],
             values["unit"], values["threshold"], int(values["usual"]), values["barcode"], values["photo_id"]),
        ).lastrowid
        for lot in clean_lots:
            insert_lot(conn, product_id, lot)
        filled = {"name": values["name"], "brand": values["brand"], "unit": values["unit"], "photo": values["photo_id"]}
        conn.executemany(
            "INSERT INTO stock_provenance (product_id, field, source, confidence) VALUES (?, ?, ?, ?)",
            [
                (product_id, field, openfoodfacts.SOURCE, confidence)
                for field, confidence in (origin or {}).items()
                if field in PROVENANCE_FIELDS and confidence in CONFIDENCES and filled[field]
            ],
        )
    return product_id


def update_product(conn: sqlite3.Connection, product_id: int, user_id: int, data: dict) -> None:
    household_id = _product_household(conn, product_id)
    require(conn, household_id, user_id, write=True)
    values = clean_product(conn, household_id, data)
    _barcode_free(conn, household_id, values["barcode"], product_id)
    before = conn.execute("SELECT name, brand, unit, photo_id AS photo FROM stock_products WHERE id = ?", (product_id,)).fetchone()
    after = {"name": values["name"], "brand": values["brand"], "unit": values["unit"], "photo": values["photo_id"]}
    with transaction(conn):
        conn.execute(
            "UPDATE stock_products SET location_id = ?, name = ?, brand = ?, category = ?, unit = ?, threshold = ?, usual = ?,"
            " barcode = ?, photo_id = ?, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (values["location_id"], values["name"], values["brand"], values["category"], values["unit"],
             values["threshold"], int(values["usual"]), values["barcode"], values["photo_id"], product_id),
        )
        # Un champ modifié à la main n'est plus « importé » : sa provenance disparaît.
        conn.executemany(
            "DELETE FROM stock_provenance WHERE product_id = ? AND field = ?",
            [(product_id, field) for field in PROVENANCE_FIELDS if before[field] != after[field]],
        )


def provenance(conn: sqlite3.Connection, product_id: int) -> dict[str, dict]:
    rows = conn.execute("SELECT field, source, confidence, imported_at FROM stock_provenance WHERE product_id = ?", (product_id,))
    return {row["field"]: {k: row[k] for k in ("source", "confidence", "imported_at")} for row in rows}


def delete_product(conn: sqlite3.Connection, product_id: int, user_id: int) -> int:
    household_id = _product_household(conn, product_id)
    require(conn, household_id, user_id, write=True)
    conn.execute("DELETE FROM stock_products WHERE id = ?", (product_id,))
    return household_id


def insert_lot(conn: sqlite3.Connection, product_id: int, lot: dict) -> int:
    return conn.execute(
        "INSERT INTO stock_lots (product_id, quantity, purchased_on, use_by, best_before) VALUES (?, ?, ?, ?, ?)",
        (product_id, lot["quantity"], lot["purchased_on"], lot["use_by"], lot["best_before"]),
    ).lastrowid


def touch(conn: sqlite3.Connection, product_id: int) -> None:
    conn.execute("UPDATE stock_products SET updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?", (product_id,))


def add_lot(conn: sqlite3.Connection, product_id: int, user_id: int, lot: dict) -> int:
    require(conn, _product_household(conn, product_id), user_id, write=True)
    lot_id = insert_lot(conn, product_id, clean_lot(lot))
    touch(conn, product_id)
    return lot_id


def update_lot(conn: sqlite3.Connection, lot_id: int, user_id: int, lot: dict) -> int:
    product_id = _lot_product(conn, lot_id)
    require(conn, _product_household(conn, product_id), user_id, write=True)
    values = clean_lot(lot)
    conn.execute(
        "UPDATE stock_lots SET quantity = ?, purchased_on = ?, use_by = ?, best_before = ? WHERE id = ?",
        (values["quantity"], values["purchased_on"], values["use_by"], values["best_before"], lot_id),
    )
    touch(conn, product_id)
    return product_id


def delete_lot(conn: sqlite3.Connection, lot_id: int, user_id: int) -> int:
    product_id = _lot_product(conn, lot_id)
    require(conn, _product_household(conn, product_id), user_id, write=True)
    conn.execute("DELETE FROM stock_lots WHERE id = ?", (lot_id,))
    touch(conn, product_id)
    return product_id


# --- Export


def export(conn: sqlite3.Connection, user_id: int, family: bool) -> list[dict]:
    """Stock des foyers que la personne voit, ou de tous les foyers pour la famille."""
    if family:
        ids = [row["id"] for row in conn.execute("SELECT id FROM households ORDER BY id")]
    else:
        ids = [h["id"] for h in readable_households(conn, user_id)]
    result = []
    for household_id in ids:
        rows = conn.execute("SELECT * FROM stock_products WHERE household_id = ? ORDER BY id", (household_id,)).fetchall()
        places = locations(conn, household_id)
        if not rows and not places:
            continue
        lots = _lots(conn, [row["id"] for row in rows])
        from . import stock_equivalences  # import tardif : le module s'appuie sur celui-ci

        equivalences = stock_equivalences.for_products(conn, [row["id"] for row in rows])
        result.append({
            "household_id": household_id,
            "locations": places,
            "products": [
                {
                    **{k: row[k] for k in ("id", "location_id", "name", "brand", "category", "unit", "threshold", "barcode", "photo_id", "created_at", "updated_at")},
                    "usual": bool(row["usual"]),
                    "provenance": provenance(conn, row["id"]),
                    "lots": [{k: lot[k] for k in ("quantity", "purchased_on", "use_by", "best_before", "created_at")} for lot in lots[row["id"]]],
                    "equivalences": [{k: eq[k] for k in ("unit", "quantity", "to_unit", "source", "recipe_title", "created_at")} for eq in equivalences[row["id"]]],
                }
                for row in rows
            ],
        })
    return result
