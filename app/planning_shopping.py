"""Courses de la semaine : les ingrédients des repas à venir face au stock du foyer.

Repas comptés : ceux de la semaine affichée avec une recette, à partir d'aujourd'hui
(les moments déjà passés aujourd'hui exclus, l'appareil connaît l'heure), pas encore
cuisinés, sauf ceux que la personne décoche. Les repas libres (« Resto ») ne comptent pas.

Avec le module Stock et un accès au stock du foyer, chaque ingrédient est rapproché
d'un produit comme pour « Que me manque-t-il ? », puis le stock est suivi repas par
repas, dans l'ordre : ce qu'un repas prend n'est plus là pour les suivants. Rien n'est
réservé ni retiré ; un lot dont la date limite tombe avant le repas reste compté.

- « buy » : le stock ne suffit pas (ou pas de produit) ; coché d'office à l'écran.
- « low » : il suffit, mais il restera moins que le seuil du produit, ou rien.
- « ok » : il suffit.
Les aliments de base (sel, poivre…) et les ingrédients « pas suivis » sont à part.

Sans le stock : la liste brute des ingrédients, additionnés quand l'unité le permet.

Avec la cave (module actif) : un vin ou un spiritueux trouvé dans la cave du foyer n'est
pas à acheter ; il est listé à part (« Dans la cave »), avec la bouteille proposée.

Repas partagés (module actif) : les recettes que le foyer apporte comptent comme des repas
de la semaine (au soir à partir de 17 h, sinon au midi) ; les courses d'un repas partagé
font le même calcul avec ses seules recettes.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from . import meals as shared_meals
from . import planning, recipe_cellar, stock, stock_equivalences, stock_recipe, units
from .stock_recipe import EPSILON

MAX_SKIP = 50


def _merge_unit(unit: str, other: str) -> float | None:
    """Facteur pour passer de `other` à `unit` : même unité, ou même famille pesée ou mesurée."""
    if unit == other:
        return 1.0
    a, b = units.UNITS.get(unit), units.UNITS.get(other)
    if a and b and a[0] == b[0] and a[0] in ("mass", "volume"):
        return b[1] / a[1]
    return None


def _counted_meals(conn: sqlite3.Connection, household_id: int, start: date, today: date, from_moment: str | None,
                   shared: bool = False) -> tuple[list[dict], int]:
    """Repas à venir de la semaine avec une recette (et les recettes apportées à des repas
    partagés si `shared`), et le nombre de repas libres à venir."""
    first = planning.monday(start)
    last = first + timedelta(days=6)
    if last < today:
        return [], 0
    order = {m: n for n, m in enumerate(planning.MOMENTS)}
    floor = order.get(from_moment, 0)
    later = lambda meal: not (meal["day"] == today.isoformat() and order[meal["moment"]] < floor)  # noqa: E731
    upcoming = [meal for meal in planning.meals(conn, household_id, max(first, today), last) if not meal["cooked_on"] and later(meal)]
    with_recipe = [meal for meal in upcoming if meal["recipe"] is not None]
    free = len(upcoming) - len(with_recipe)
    if shared:
        brought = [meal for meal in shared_meals.our_recipes(conn, household_id, max(first, today), last) if later(meal)]
        with_recipe = sorted(with_recipe + brought, key=lambda meal: (meal["day"], order[meal["moment"]]))
    return with_recipe, free


def _ingredients(conn: sqlite3.Connection, recipe_ids: list[int]) -> dict[int, list]:
    found: dict[int, list] = {rid: [] for rid in recipe_ids}
    if not recipe_ids:
        return found
    marks = ",".join("?" * len(recipe_ids))
    for row in conn.execute(
        f"SELECT recipe_id, position, quantity, quantity_max, unit, name, note FROM recipe_ingredients"
        f" WHERE recipe_id IN ({marks}) ORDER BY recipe_id, position",
        recipe_ids,
    ):
        found[row["recipe_id"]].append(row)
    return found


def _use(meal: dict, quantity: float | None, unit: str) -> dict:
    return {
        "meal_id": meal["id"], "day": meal["day"], "moment": meal["moment"], "title": meal["recipe"]["title"],
        "servings": meal["servings"] or meal["recipe"]["servings"], "quantity": quantity, "unit": unit,
    }


def _factor(meal: dict) -> float:
    base = meal["recipe"]["servings"]
    return (meal["servings"] or base) / base if base else 1


def _add_free(groups: dict, key: str, name: str, quantity: float | None, unit: str, use: dict) -> None:
    """Ingrédient sans produit : additionné à une ligne de même nom et d'unité compatible."""
    for entry in groups.setdefault(key, []):
        factor = _merge_unit(entry["unit"], unit) if quantity is not None and entry["quantity"] is not None else None
        if factor is not None:
            entry["quantity"] = round(entry["quantity"] + quantity * factor, 6)
            entry["uses"].append(use)
            return
        if quantity is None and entry["quantity"] is None:
            entry["uses"].append(use)
            return
    groups[key].append({"name": name, "quantity": quantity, "unit": unit, "uses": [use]})


def shopping(conn: sqlite3.Connection, user_id: int, requested: int | None, start: date, today: date,
             from_moment: str | None = None, skip: list[int] | None = None) -> dict:
    mine = planning.my_households(conn, user_id)
    household_id = planning.current_household(conn, user_id, requested)
    skip = set((skip or [])[:MAX_SKIP])
    result = {
        "households": mine,
        "household": next((h for h in mine if h["id"] == household_id), None),
        "start": planning.monday(start).isoformat(),
        "stock": False,
        "meals": [],
        "free": 0,
        "items": [],
        "untracked": [],
        "cellar": [],
    }
    if household_id is None or not planning.enabled(conn, user_id, "recipes"):
        return result
    meals, free = _counted_meals(conn, household_id, start, today, from_moment, planning.enabled(conn, user_id, "meals"))
    result["free"] = free
    result["meals"] = [_listed(m, m["id"] not in skip) for m in meals]
    return {**result, **_items(conn, user_id, household_id, [m for m in meals if m["id"] not in skip])}


def _listed(meal: dict, counted: bool) -> dict:
    return {
        "id": meal["id"], "day": meal["day"], "moment": meal["moment"], "recipe_id": meal["recipe"]["id"], "title": meal["recipe"]["title"],
        "servings": meal["servings"] or meal["recipe"]["servings"], "counted": counted, "shared": meal.get("shared"),
    }


def _items(conn: sqlite3.Connection, user_id: int, household_id: int, counted: list[dict]) -> dict:
    """Les ingrédients des repas comptés, face au stock du foyer si possible."""
    rows = _ingredients(conn, sorted({m["recipe"]["id"] for m in counted}))
    access = stock.level(conn, household_id, user_id) if planning.enabled(conn, user_id, "stock") else "none"
    cave = recipe_cellar.load_for(conn, user_id, household_id, date.today())
    if access == "none":
        return _raw(counted, rows, cave)
    return _with_stock(conn, household_id, access, counted, rows, cave)


def _in_cellar(found: dict, key: str, name: str, match: dict) -> None:
    found.setdefault(key, {"name": name, "bottle": match["item"]["name"], "item_id": match["item"]["id"]})


def _cellar_list(found: dict) -> list[dict]:
    return sorted(found.values(), key=lambda e: e["name"].casefold())


def for_shared_meal(conn: sqlite3.Connection, user_id: int, meal_id: int) -> dict:
    """Courses d'un repas partagé : les recettes que nous y apportons (hôtes : le foyer qui
    organise ; compte invité : son foyer affiché dans le planning), même calcul que la semaine."""
    who = shared_meals.role(conn, meal_id, user_id)
    row = conn.execute("SELECT id, title, day, time, household_id FROM shared_meals WHERE id = ?", (meal_id,)).fetchone()
    household_id = row["household_id"] if who == "host" else planning.current_household(conn, user_id)
    mine = planning.my_households(conn, user_id)
    result = {
        "meal": {"id": row["id"], "title": row["title"], "day": row["day"], "moment": shared_meals.moment_of(row["time"])},
        "household": next((h for h in mine if h["id"] == household_id), None),
        "stock": False, "meals": [], "free": 0, "items": [], "untracked": [], "cellar": [],
    }
    if household_id is None or not planning.enabled(conn, user_id, "recipes"):
        return result
    brought = shared_meals.our_recipes(conn, household_id, None, None, meal_id=meal_id)
    result["meals"] = [_listed(m, True) for m in brought]
    return {**result, **_items(conn, user_id, household_id, brought)}


def _raw(meals: list[dict], rows: dict[int, list], cave=None) -> dict:
    """Sans le stock : chaque ingrédient une fois, avec les recettes qui le demandent."""
    groups: dict[str, list] = {}
    untracked: dict[str, str] = {}
    cellar: dict[str, dict] = {}
    for meal in meals:
        factor = _factor(meal)
        for row in rows[meal["recipe"]["id"]]:
            key = stock_recipe.ingredient_key(row["name"])
            if not key:
                continue
            quantity = round(row["quantity"] * factor, 6) if row["quantity"] else None
            match = recipe_cellar.find(cave, key, quantity, row["unit"])
            if match and match["bottle"]:
                _in_cellar(cellar, key, row["name"], match)
                continue
            if stock_recipe.is_basic(row["name"], row["unit"]):
                untracked.setdefault(key, row["name"])
                continue
            _add_free(groups, key, row["name"], quantity, row["unit"], _use(meal, quantity, row["unit"]))
    items = []
    for key, entries in groups.items():
        for n, entry in enumerate(entries):
            items.append({
                "key": f"n:{key}:{n}", "name": entry["name"], "names": [entry["name"]], "product": None, "remembered": False,
                "status": "buy", "unit": entry["unit"], "quantity": entry["quantity"], "missing": entry["quantity"],
                "stock": None, "left": None, "first": _when(entry["uses"][0]), "uses": entry["uses"],
            })
    return {"items": _sorted(items), "untracked": sorted(untracked.values(), key=str.casefold), "cellar": _cellar_list(cellar)}


def _when(use: dict | None) -> dict | None:
    return {"day": use["day"], "moment": use["moment"]} if use else None


def _sorted(items: list[dict]) -> list[dict]:
    """Dans l'ordre où on en a besoin, puis par nom."""
    order = {m: n for n, m in enumerate(planning.MOMENTS)}
    return sorted(items, key=lambda i: (i["first"]["day"], order[i["first"]["moment"]], i["name"].casefold()) if i["first"] else ("9", 9, i["name"].casefold()))


def _with_stock(conn: sqlite3.Connection, household_id: int, access: str, meals: list[dict], rows: dict[int, list], cave=None) -> dict:
    products = stock_recipe._products(conn, household_id)
    by_id = {p["id"]: p for p in products}
    links = {
        row["ingredient_key"]: row["product_id"]
        for row in conn.execute("SELECT ingredient_key, product_id FROM stock_ingredient_links WHERE household_id = ?", (household_id,))
    }
    equivalences = stock_equivalences.for_products(conn, list(by_id))
    tracked: dict[int, dict] = {}
    free: dict[str, list] = {}
    untracked: dict[str, str] = {}
    cellar: dict[str, dict] = {}
    for meal in meals:
        factor = _factor(meal)
        for row in rows[meal["recipe"]["id"]]:
            item = stock_recipe._evaluate(row, factor, products, by_id, links, equivalences, cave)
            key = stock_recipe.ingredient_key(row["name"])
            if not key:
                continue
            if item["status"] == "cellar":
                _in_cellar(cellar, key, row["name"], item["cellar"])
                continue
            use = _use(meal, item["quantity"], row["unit"])
            product = item["product"]
            if item["basic"] or item["status"] == "untracked":
                untracked.setdefault(key, row["name"])
                continue
            if product is None:
                _add_free(free, key, row["name"], item["quantity"], row["unit"], use)
                continue
            group = tracked.setdefault(product["id"], {"product": product, "names": [], "remembered": False, "uses": []})
            if row["name"] not in group["names"]:
                group["names"].append(row["name"])
            group["remembered"] = group["remembered"] or item["remembered"]
            group["uses"].append({**use, "needed": item["needed"]})

    items = []
    for group in tracked.values():
        items.append(_project(group))
    for key, entries in free.items():
        for n, entry in enumerate(entries):
            items.append({
                "key": f"n:{key}:{n}", "name": entry["name"], "names": [entry["name"]], "product": None,
                "remembered": stock_recipe.ingredient_key(entry["name"]) in links,
                "status": "buy", "unit": entry["unit"], "quantity": entry["quantity"], "missing": entry["quantity"],
                "stock": None, "left": None, "first": _when(entry["uses"][0]), "uses": entry["uses"],
            })
    return {
        "stock": True,
        "access": access,
        "items": _sorted(items),
        "untracked": sorted(untracked.values(), key=str.casefold),
        "cellar": _cellar_list(cellar),
        "products": [{k: p[k] for k in ("id", "name", "unit", "stock", "location")} for p in products],
    }


def _project(group: dict) -> dict:
    """Le stock d'un produit suivi repas par repas.

    Besoin qui ne se convertit pas (« 1 tasse » pour un stock en grammes, sans équivalence) :
    compté comme couvert s'il y a du stock, comme dans « Que me manque-t-il ? »."""
    product = group["product"]
    left = product["stock"]
    needed = 0.0
    short = None
    unknown = False
    for use in group["uses"]:
        if use["needed"] is None:
            unknown = True
            use["left"] = round(left, 6)
            continue
        needed += use["needed"]
        left -= use["needed"]
        use["left"] = round(left, 6)
        if short is None and left < -EPSILON:
            short = use
    if product["stock"] <= EPSILON:
        status = "buy"
        missing = round(needed, 6) if needed > EPSILON else None
        short = group["uses"][0]
    elif short is not None:
        status = "buy"
        missing = round(-left, 6)
    else:
        status = "low" if left <= EPSILON or (product["threshold"] is not None and left < product["threshold"] - EPSILON) else "ok"
        missing = None
    name = group["names"][0]
    return {
        "key": f"p:{product['id']}",
        "name": name,
        "names": group["names"],
        "product": {k: product[k] for k in ("id", "name", "unit", "stock", "threshold", "location")},
        "remembered": group["remembered"],
        "status": status,
        "unit": product["unit"],
        "quantity": round(needed, 6) if needed > EPSILON or not unknown else None,
        "missing": missing,
        "stock": product["stock"],
        "left": round(max(left, 0), 6),
        "first": _when(short or group["uses"][0]),
        "uses": group["uses"],
    }
