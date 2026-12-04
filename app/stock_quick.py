"""Saisie rapide du stock : « 6 œufs, 1 kg farine », un produit par ligne ou par virgule.

L'aperçu lit chaque morceau (quantité, unité, nom), le rapproche d'un produit
du foyer et calcule la quantité après ajout. Rien n'est écrit avant que la
personne valide : l'ajout reçoit la liste relue, éventuellement corrigée.
"""

from __future__ import annotations

import re
import sqlite3

from . import stock, units
from .stock import StockError

MAX_TEXT = 4000
MAX_ITEMS = 50
# Une virgule sépare deux produits, sauf entre deux chiffres (« 1,5 kg »).
_SEPARATOR = re.compile(r"[\n;]|(?<!\d),|,(?!\d)")


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith(("s", "x")) and not word.endswith(("ss", "us")):
        return word[:-1]
    return word


def _key(name: str) -> str:
    """Forme de comparaison d'un nom : sans accents ni majuscules, au singulier."""
    return " ".join(_singular(word) for word in re.findall(r"[a-z0-9]+", units.fold(name)))


def candidates(products: list[sqlite3.Row], name: str) -> list[sqlite3.Row]:
    """Produits du foyer qui peuvent correspondre : même nom, sinon nom qui commence
    par les mots tapés (« farine » pour « Farine de blé T55 »)."""
    key = _key(name)
    if not key:
        return []
    exact = [p for p in products if _key(p["name"]) == key]
    if exact:
        return exact
    return [p for p in products if _key(p["name"]).startswith(key + " ")]


def convert(quantity: float, typed: str, target: str) -> float | None:
    """Quantité tapée dans l'unité du produit, ou None si elles ne se convertissent pas."""
    if typed == target:
        return quantity
    known_typed, known_target = units.UNITS.get(typed), units.UNITS.get(target)
    if known_typed and known_target and known_typed[0] == known_target[0] and known_typed[0] in ("mass", "volume"):
        return round(quantity * known_typed[1] / known_target[1], 6)
    # « 2 bottes de radis » pour un produit compté à l'unité.
    if target == "" and known_typed and known_typed[0] == "count" and typed not in stock.UNITS:
        return quantity
    return None


def new_unit(quantity: float, typed: str) -> tuple[float, str] | None:
    """Unité d'un nouveau produit : celle tapée si le stock la connaît, sinon la plus proche."""
    if typed in stock.UNITS:
        return quantity, typed
    family = units.UNITS.get(typed)
    if family and family[0] in ("mass", "volume"):
        base = "g" if family[0] == "mass" else "ml"
        return round(quantity * family[1], 6), base
    if family and family[0] == "count":
        return quantity, ""
    return None


def split(text: str) -> list[str]:
    return [piece.strip(" \t-•*·") for piece in _SEPARATOR.split(text or "") if piece.strip(" \t-•*·")]


def preview(conn: sqlite3.Connection, user_id: int, household_id: int, text: str) -> dict:
    stock.require(conn, household_id, user_id, write=True)
    if len(text or "") > MAX_TEXT:
        raise StockError("text_too_long")
    pieces = split(text)
    if len(pieces) > MAX_ITEMS:
        raise StockError("too_many_items")
    products = conn.execute(
        "SELECT p.*, l.name AS location_name, (SELECT COALESCE(SUM(quantity), 0) FROM stock_lots WHERE product_id = p.id) AS total"
        " FROM stock_products p LEFT JOIN stock_locations l ON l.id = p.location_id WHERE p.household_id = ? ORDER BY p.name COLLATE NOCASE",
        (household_id,),
    ).fetchall()
    items = []
    for raw in pieces:
        parsed = units.parse_line(raw)
        name = " ".join(parsed["name"].split())[:120]
        quantity = parsed["quantity"] if parsed["quantity"] is not None else 1.0
        item = {"raw": raw, "name": name[:1].upper() + name[1:], "typed_quantity": quantity, "typed_unit": parsed["unit"], "problem": None}
        if not name:
            item["problem"] = "name_invalid"
        elif not 0 < quantity <= stock.MAX_QUANTITY:
            item["problem"] = "quantity_invalid"
        found = candidates(products, name) if name else []
        item["choices"] = [
            {
                "id": p["id"], "name": p["name"], "location": p["location_name"], "unit": p["unit"], "before": p["total"],
                "quantity": convert(quantity, parsed["unit"], p["unit"]),
            }
            for p in found
        ]
        # Un seul produit possible : il est choisi d'office ; plusieurs : la personne choisit.
        item["product_id"] = found[0]["id"] if len(found) == 1 else None
        fresh = new_unit(quantity, parsed["unit"])
        item["new"] = {"quantity": fresh[0], "unit": fresh[1]} if fresh else None
        items.append(item)
    return {"items": items, "locations": stock.locations(conn, household_id)}


def apply(conn: sqlite3.Connection, user_id: int, household_id: int, items: list[dict], today: str) -> dict:
    """Ajoute la liste relue : un lot sur chaque produit existant, un produit pour chaque nouveau."""
    stock.require(conn, household_id, user_id, write=True)
    if not items or len(items) > MAX_ITEMS:
        raise StockError("too_many_items" if items else "nothing_to_add")
    lots, created = [], []
    for item in items:
        lot = stock.clean_lot({"quantity": item.get("quantity"), "purchased_on": today})
        product_id = item.get("product_id")
        if product_id is not None:
            row = conn.execute("SELECT household_id FROM stock_products WHERE id = ?", (product_id,)).fetchone()
            if not row or row["household_id"] != household_id:
                raise StockError("not_found", 404)
            lots.append((product_id, lot))
        else:
            values = stock.clean_product(conn, household_id, {"name": item.get("name"), "unit": item.get("unit", ""), "location_id": item.get("location_id")})
            created.append((values, lot))
    with stock.transaction(conn):
        for product_id, lot in lots:
            stock.insert_lot(conn, product_id, lot)
            stock.touch(conn, product_id)
        for values, lot in created:
            product_id = conn.execute(
                "INSERT INTO stock_products (household_id, location_id, name, unit) VALUES (?, ?, ?, ?)",
                (household_id, values["location_id"], values["name"], values["unit"]),
            ).lastrowid
            stock.insert_lot(conn, product_id, lot)
    return {"added": len(lots), "created": len(created)}
