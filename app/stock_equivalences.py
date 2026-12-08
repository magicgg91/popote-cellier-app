"""Équivalences d'un produit du stock : « 1 tasse de farine = 120 g ».

Les unités d'une même famille se convertissent seules (g et kg, cl et l). Pour les autres
(une tasse de farine en grammes, un œuf en grammes), Popote demande la quantité au retrait
après cuisson et peut la retenir pour le produit ; elle se modifie ensuite sur sa fiche.

Une équivalence sert aussi aux unités de sa famille : « 1 tasse = 120 g » vaut pour
« ½ tasse » ; « 1 c. à soupe = 10 g » pour « 1 c. à café » (le tiers).
"""

from __future__ import annotations

import sqlite3

from . import stock, stock_quick, units
from .stock import StockError

MAX_PER_PRODUCT = 20
FIELDS = ("id", "unit", "quantity", "to_unit", "source", "recipe_title", "created_at", "updated_at")


def _ratio(unit: str, other: str) -> float | None:
    """Combien de `other` dans 1 `unit` quand elles sont de la même famille (hors comptes), sinon None."""
    if unit == other:
        return 1.0
    a, b = units.UNITS.get(unit), units.UNITS.get(other)
    if a and b and a[0] == b[0] and a[0] != "count":
        return a[1] / b[1]
    return None


def for_products(conn: sqlite3.Connection, product_ids: list[int]) -> dict[int, list[dict]]:
    found: dict[int, list[dict]] = {pid: [] for pid in product_ids}
    if not product_ids:
        return found
    marks = ",".join("?" * len(product_ids))
    for row in conn.execute(
        f"SELECT product_id, {', '.join(FIELDS)} FROM stock_equivalences WHERE product_id IN ({marks}) ORDER BY unit, id", product_ids
    ):
        found[row["product_id"]].append({k: row[k] for k in FIELDS})
    return found


def apply(quantity: float, unit: str, product_unit: str, equivalences: list[dict]) -> tuple[float, dict] | None:
    """Quantité dans l'unité du produit grâce à une équivalence (la même unité d'abord), sinon None."""
    for exact in (True, False):
        for eq in equivalences:
            if (eq["unit"] == unit) != exact:
                continue
            ratio = _ratio(unit, eq["unit"])
            value = stock_quick.convert(eq["quantity"], eq["to_unit"], product_unit)
            if ratio is not None and value is not None:
                return round(quantity * ratio * value, 6), eq
    return None


def back(quantity: float, product_unit: str, unit: str, equivalence: dict) -> float | None:
    """L'inverse : une quantité du produit dans l'unité de la recette."""
    ratio = _ratio(unit, equivalence["unit"])
    value = stock_quick.convert(equivalence["quantity"], equivalence["to_unit"], product_unit)
    if not ratio or not value:
        return None
    return round(quantity / (ratio * value), 6)


def _product(conn: sqlite3.Connection, product_id: int, user_id: int) -> sqlite3.Row:
    household_id = stock._product_household(conn, product_id)
    stock.require(conn, household_id, user_id, write=True)
    return conn.execute("SELECT id, unit FROM stock_products WHERE id = ?", (product_id,)).fetchone()


def _clean(product: sqlite3.Row, unit, quantity) -> tuple[str, float]:
    unit = unit if isinstance(unit, str) else None
    if unit is None or (unit and unit not in units.UNITS):
        raise StockError("unit_invalid")
    # Inutile (et trompeur) entre unités qui se convertissent déjà.
    if stock_quick.convert(1, unit, product["unit"]) is not None:
        raise StockError("equivalence_useless")
    return unit, stock._quantity(quantity)


def save(
    conn: sqlite3.Connection, user_id: int, product_id: int, unit, quantity, source: str = "manual", recipe_title: str | None = None,
) -> int:
    """Crée ou remplace l'équivalence d'une unité pour ce produit (dans l'unité actuelle du produit)."""
    product = _product(conn, product_id, user_id)
    unit, quantity = _clean(product, unit, quantity)
    if source not in ("manual", "deduct"):
        raise StockError("source_invalid")
    title = ((recipe_title or "").strip()[:200] or None) if source == "deduct" else None
    exists = conn.execute("SELECT id FROM stock_equivalences WHERE product_id = ? AND unit = ?", (product_id, unit)).fetchone()
    if exists is None:
        count = conn.execute("SELECT count(*) FROM stock_equivalences WHERE product_id = ?", (product_id,)).fetchone()[0]
        if count >= MAX_PER_PRODUCT:
            raise StockError("too_many_equivalences")
    conn.execute(
        "INSERT INTO stock_equivalences (product_id, unit, quantity, to_unit, source, recipe_title) VALUES (?, ?, ?, ?, ?, ?)"
        " ON CONFLICT (product_id, unit) DO UPDATE SET quantity = excluded.quantity, to_unit = excluded.to_unit,"
        " source = excluded.source, recipe_title = excluded.recipe_title, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (product_id, unit, quantity, product["unit"], source, title),
    )
    stock.touch(conn, product_id)
    return conn.execute("SELECT id FROM stock_equivalences WHERE product_id = ? AND unit = ?", (product_id, unit)).fetchone()["id"]


def update(conn: sqlite3.Connection, user_id: int, equivalence_id: int, unit, quantity) -> int:
    """Modifie une équivalence depuis la fiche : elle devient « saisie à la main »."""
    row = conn.execute("SELECT product_id, unit FROM stock_equivalences WHERE id = ?", (equivalence_id,)).fetchone()
    if row is None:
        raise StockError("not_found", 404)
    product = _product(conn, row["product_id"], user_id)
    unit, quantity = _clean(product, unit, quantity)
    if unit != row["unit"] and conn.execute(
        "SELECT 1 FROM stock_equivalences WHERE product_id = ? AND unit = ?", (row["product_id"], unit)
    ).fetchone():
        raise StockError("equivalence_exists", 409)
    conn.execute(
        "UPDATE stock_equivalences SET unit = ?, quantity = ?, to_unit = ?, source = 'manual', recipe_title = NULL,"
        " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
        (unit, quantity, product["unit"], equivalence_id),
    )
    stock.touch(conn, row["product_id"])
    return row["product_id"]


def delete(conn: sqlite3.Connection, user_id: int, equivalence_id: int) -> int:
    row = conn.execute("SELECT product_id FROM stock_equivalences WHERE id = ?", (equivalence_id,)).fetchone()
    if row is None:
        raise StockError("not_found", 404)
    _product(conn, row["product_id"], user_id)
    conn.execute("DELETE FROM stock_equivalences WHERE id = ?", (equivalence_id,))
    stock.touch(conn, row["product_id"])
    return row["product_id"]
