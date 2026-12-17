"""Nutrition d'une recette : calories et apports par personne, un ordre de grandeur.

Chaque ingrédient est relié à un aliment de la table Ciqual de l'ANSES (valeurs pour 100 g
de partie mangée), livrée avec l'application dans app/data/ciqual.csv : rien ne part vers
un service tiers. Le poids vient de la quantité (grammes, volumes, mesures comptées) ou du
poids d'une pièce ; le choix d'un aliment ou d'un poids vaut pour toute la maison.

Une recette importée peut aussi porter les valeurs données par son site (schema.org),
gardées avec leur provenance : elles s'affichent tant que la personne ne préfère pas le
calcul.
"""

from __future__ import annotations

import csv
import re
import sqlite3
from functools import cache, lru_cache
from pathlib import Path

from . import provenance, stock_quick, units

DATA = Path(__file__).parent / "data"
NUTRIENTS = ("kcal", "protein", "carbs", "sugars", "fat", "sat_fat", "fibre", "salt")
MAX_RESULTS = 30
# Mots ignorés pour comparer un nom d'ingrédient et un nom d'aliment.
_STOP = {"de", "d", "du", "des", "la", "le", "les", "l", "a", "au", "aux", "en", "et", "of", "the", "and", "an", "with", "avec"}
# Mots qui font d'un ingrédient courant un autre aliment (« lait » / « lait d'amande »).
_COMPLEMENT = {"de", "d", "du", "des", "au", "aux", "a", "of"}
# Adjectifs placés devant le nom, ignorés en dernier recours.
_LEADING = {
    "fresh", "dried", "large", "small", "medium", "big", "ripe", "whole", "chopped", "frozen", "unsalted", "salted", "organic",
    "gros", "grosse", "petit", "petite", "beau", "belle", "bon", "bonne", "jeune", "vieux",
}
# Aliments de base sans quantité (« sel, poivre ») : négligeables, jamais comptés comme manquants.
_BASIC = {"sel", "poivre", "eau", "salt", "pepper", "water", "sel et poivre", "salt and pepper", "sel poivre", "poivre du moulin"}
# Contenance en millilitres des mesures de volume qui ne sont pas métriques.
_ML = {"tsp": 5.0, "tbsp": 15.0, "cup": 240.0, "glass": 200.0}
# Poids par défaut d'une mesure comptée, en grammes (« 1 pincée », « 1 noix de beurre »).
_COUNT_GRAMS = {
    "pinch": 0.5, "dash": 5.0, "drop": 0.05, "knob": 10.0, "handful": 30.0, "clove": 5.0, "slice": 30.0,
    "bunch": 30.0, "sprig": 1.0, "leaf": 0.5, "can": 400.0, "jar": 250.0, "sachet": 10.0, "packet": 250.0,
    "cube": 10.0, "stick": 3.0,
}


class NutritionError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def _english_singular(word: str) -> str:
    """Pluriels anglais que la règle commune ne ramène pas : « cherries », « tomatoes »."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("oes"):
        return word[:-2]
    return word


def key(name: str) -> str:
    """Forme de comparaison d'un nom d'ingrédient (sans accents, au singulier)."""
    return stock_quick._key(" ".join(_english_singular(word) for word in units.fold(name).split()))[:120]


def _words(text: str) -> list[str]:
    return [word for word in key(text).split() if word not in _STOP]


def _number(text: str) -> float | None:
    """Valeur de la table : « 12,5 », « traces » (0), « < 0,5 » (la moitié), « - » (inconnue)."""
    text = (text or "").strip().replace(",", ".")
    if not text or text == "-":
        return None
    if text.lower() == "traces":
        return 0.0
    if text.startswith("<"):
        try:
            return float(text[1:].strip()) / 2
        except ValueError:
            return None
    try:
        return float(text)
    except ValueError:
        return None


@cache
def foods() -> dict[str, dict]:
    """Aliments de la table, par code : noms français et anglais, valeurs pour 100 g."""
    result = {}
    with (DATA / "ciqual.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter=";"):
            result[row["code"]] = {
                "code": row["code"],
                "name_fr": row["name_fr"],
                "name_en": row["name_en"] or row["name_fr"],
                **{n: _number(row[n]) for n in NUTRIENTS},
                "_fr": _words(row["name_fr"]),
                "_en": _words(row["name_en"] or row["name_fr"]),
                "_head_fr": key(row["name_fr"].split(",")[0]),
                "_head_en": key((row["name_en"] or row["name_fr"]).split(",")[0]),
            }
    return result


@cache
def common() -> dict[str, dict]:
    """Ingrédients courants : aliment retenu, poids d'une pièce, part mangée, densité.

    Clé : forme de comparaison du nom, en français ou en anglais. Ils passent avant la
    recherche dans la table, qui ne sait pas qu'« un citron » pèse 120 g."""
    result = {}
    table = foods()
    with (DATA / "nutrition_common.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter=";"):
            if row["code"] not in table:
                continue
            entry = {
                "code": row["code"],
                "piece_grams": _number(row["piece_grams"]),
                "edible": _number(row["edible"]) or 1.0,
                "density": _number(row["density"]) or 1.0,
            }
            for name in row["names"].split("|"):
                if key(name):
                    result[key(name)] = entry
    return result


def food_name(food: dict, lang: str) -> str:
    return food["name_en"] if lang == "en" else food["name_fr"]


def _public(food: dict, lang: str) -> dict:
    return {"code": food["code"], "name": food_name(food, lang), **{n: food[n] for n in NUTRIENTS}}


def search(text: str, lang: str, limit: int = MAX_RESULTS) -> list[dict]:
    """Aliments dont le nom contient tous les mots tapés (au début d'un mot), le plus proche d'abord."""
    wanted = _words(text)
    if not wanted:
        return []
    found = []
    for food in foods().values():
        for side in (("_fr", "_head_fr"), ("_en", "_head_en")) if lang != "en" else (("_en", "_head_en"), ("_fr", "_head_fr")):
            words = food[side[0]]
            if all(any(word.startswith(w) for word in words) for w in wanted):
                head = food[side[1]]
                found.append(((head != " ".join(wanted), not head.startswith(wanted[0]), len(words), food_name(food, lang)), food))
                break
    found.sort(key=lambda item: item[0])
    return [_public(food, lang) for _, food in found[:limit]]


@cache
def _leading() -> frozenset[str]:
    return frozenset(key(word) for word in _LEADING)


@cache
def _heads() -> dict[str, list[dict]]:
    """Aliments par nom court (avant la première virgule), en français et en anglais."""
    result: dict[str, list[dict]] = {}
    for food in foods().values():
        for head in {" ".join(_words(food["_head_fr"])), " ".join(_words(food["_head_en"]))}:
            result.setdefault(head, []).append(food)
    return result


@lru_cache(maxsize=4096)
def _guess(name_key: str) -> tuple[dict | None, dict | None]:
    """Aliment deviné pour un ingrédient sans choix retenu : (aliment, réglages courants)."""
    table, usual = foods(), common()
    if name_key in usual:
        return table[usual[name_key]["code"]], usual[name_key]
    words = name_key.split()
    wanted = [w for w in words if w not in _STOP]
    if not wanted:
        return None, None
    # Un aliment de la table qui porte exactement ce nom (« Farine de sarrasin »).
    exact = _heads().get(" ".join(wanted))
    if exact:
        return min(exact, key=lambda food: ("cru" not in food["_fr"], len(food["_fr"]))), None
    # « huile d'olive vierge extra » : l'ingrédient courant le plus long qui ouvre le nom,
    # sauf si la suite en fait un autre aliment (« farine de sarrasin », « lait d'amande »).
    for size in range(len(words) - 1, 0, -1):
        head = " ".join(words[:size])
        if head in usual and words[size] not in _COMPLEMENT:
            return table[usual[head]["code"]], usual[head]
    best = None
    for food in table.values():
        for side, head_side in (("_fr", "_head_fr"), ("_en", "_head_en")):
            # Le premier mot doit ouvrir le nom de l'aliment : « lait d'amande » n'est pas
            # « Chocolat au lait, amandes ».
            if food[head_side].split(" ", 1)[0] == wanted[0] and all(w in food[side] for w in wanted):
                # Le nom de l'aliment commence par l'ingrédient, puis le plus simple, cru de préférence.
                score = (food[head_side] != " ".join(wanted), "cru" not in food["_fr"], len(food[side]))
                if best is None or score < best[0]:
                    best = (score, food)
    if best:
        return best[1], None
    # « fresh thyme », « gros oignon » : sans l'adjectif qui précède le nom.
    if len(words) > 1 and words[0] in _leading():
        return _guess(" ".join(words[1:]))
    return None, None


def _grams(quantity: float, unit: str, piece: float | None, density: float) -> float | None:
    """Poids d'une quantité, ou None s'il manque le poids d'une pièce ou si l'unité est inconnue."""
    known = units.UNITS.get(unit)
    if known and known[0] == "mass":
        return quantity * known[1]
    if known and known[0] == "volume":
        return quantity * known[1] * density
    if unit in _ML:
        return quantity * _ML[unit] * density
    if unit in _COUNT_GRAMS:
        return quantity * (piece or _COUNT_GRAMS[unit])
    if unit == "":
        return quantity * piece if piece else None
    return None


def _links(conn: sqlite3.Connection, keys: list[str]) -> dict[str, sqlite3.Row]:
    if not keys:
        return {}
    marks = ", ".join("?" * len(keys))
    rows = conn.execute(f"SELECT ingredient_key, food_code, piece_grams FROM nutrition_links WHERE ingredient_key IN ({marks})", keys)
    return {row["ingredient_key"]: row for row in rows}


_MEASURE = re.compile(r"^([a-z]+)\s+(?:of|de|d')\s*(.+)$")


def _measure(name: str, unit: str) -> tuple[str, str]:
    """« sprigs of thyme » sans unité lue : la mesure comptée et le nom de l'aliment."""
    if unit:
        return name, unit
    match = _MEASURE.match(units.fold(name).replace("’", "'"))
    # « noix de coco », « noisette de … » : des aliments, pas des mesures.
    if match and match.group(1) not in ("noix", "noisette") and units.UNITS.get(units.ALIASES.get(match.group(1), ""), ("",))[0] == "count":
        return match.group(2), units.ALIASES[match.group(1)]
    return name, unit


def _item(row: sqlite3.Row, link: sqlite3.Row | None, lang: str) -> dict:
    food_name_text, unit = _measure(row["name"], row["unit"])
    name_key = key(row["name"])
    item = {
        "ingredient_id": row["id"],
        "name": row["name"],
        "quantity": row["quantity"],
        "quantity_max": row["quantity_max"],
        "unit": row["unit"],
        "food": None,
        "chosen": link is not None,
        "grams": None,
        "eaten_grams": None,
        "values": None,
        "status": "unknown",
        "piece_grams": link["piece_grams"] if link else None,
    }
    if link is not None and link["food_code"] is None:
        item["status"] = "ignored"
        return item
    if row["quantity"] is None and name_key in _BASIC:
        item["status"] = "ignored"
        return item
    guessed_key = key(food_name_text)
    if link is not None and link["food_code"] in foods():
        food, usual = foods()[link["food_code"]], common().get(guessed_key)
        if usual and usual["code"] != food["code"]:
            usual = None
    else:
        food, usual = _guess(guessed_key)
    if food is None:
        return item
    item["food"] = {"code": food["code"], "name": food_name(food, lang)}
    if row["quantity"] is None:
        item["status"] = "no_quantity"
        return item
    quantity = (row["quantity"] + row["quantity_max"]) / 2 if row["quantity_max"] else row["quantity"]
    chosen_piece = link["piece_grams"] if link else None
    # Une pièce entière (« 1 citron ») pèse le poids de l'aliment courant ; une mesure
    # comptée (« 2 tranches ») celui de la mesure, sauf poids retenu pour l'ingrédient.
    piece = chosen_piece or ((usual or {}).get("piece_grams") if unit == "" else None)
    grams = _grams(quantity, unit, piece, (usual or {}).get("density", 1.0))
    if grams is None:
        item["status"] = "no_weight"
        return item
    eaten = grams * (usual or {}).get("edible", 1.0)
    item.update(
        status="ok",
        grams=round(grams, 1),
        eaten_grams=round(eaten, 1),
        values={n: (food[n] or 0.0) * eaten / 100 for n in NUTRIENTS},
    )
    return item


def _site(conn: sqlite3.Connection, recipe_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM recipe_nutrition WHERE recipe_id = ?", (recipe_id,)).fetchone()
    if row is None:
        return None
    origin = provenance.of(conn, recipe_id).get("nutrition")
    return {
        "per_serving": {n: row[n] for n in NUTRIENTS},
        "use_computed": bool(row["use_computed"]),
        "source": origin["source"] if origin else None,
        "imported_at": origin["imported_at"] if origin else None,
    }


def of_recipe(conn: sqlite3.Connection, recipe_id: int, lang: str) -> dict:
    """Calcul de la recette pour son nombre de personnes, ingrédient par ingrédient."""
    recipe = conn.execute("SELECT servings FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    if recipe is None:
        raise NutritionError("not_found", 404)
    rows = conn.execute(
        "SELECT id, name, quantity, quantity_max, unit FROM recipe_ingredients WHERE recipe_id = ? ORDER BY position", (recipe_id,)
    ).fetchall()
    links = _links(conn, sorted({key(row["name"]) for row in rows} - {""}))
    items = [_item(row, links.get(key(row["name"])), lang) for row in rows]
    total = {n: 0.0 for n in NUTRIENTS}
    for item in items:
        if item["values"]:
            for n in NUTRIENTS:
                total[n] += item["values"][n]
    servings = recipe["servings"]
    counted = [item for item in items if item["status"] != "ignored"]
    site = _site(conn, recipe_id)
    return {
        "servings": servings,
        "total": total,
        "per_serving": {n: value / servings for n, value in total.items()},
        "counted": sum(1 for item in counted if item["status"] == "ok"),
        "countable": len(counted),
        "items": items,
        "site": site,
        "use": "site" if site and not site["use_computed"] else "computed",
    }


def recipe_kcal(conn: sqlite3.Connection, recipe_id: int) -> dict:
    """Calories par personne d'une recette, comme sa fiche les montre : les valeurs du
    site d'origine si elles sont retenues, sinon le calcul (partiel si des ingrédients
    ne sont pas comptés) ; rien si aucun ingrédient n'est compté."""
    data = of_recipe(conn, recipe_id, "fr")
    if data["use"] == "site" and data["site"]["per_serving"]["kcal"] is not None:
        return {"per_person": data["site"]["per_serving"]["kcal"], "partial": False}
    if data["counted"] == 0:
        return {"per_person": None, "partial": False}
    return {"per_person": data["per_serving"]["kcal"], "partial": data["counted"] < data["countable"]}


def add_list_kcal(conn: sqlite3.Connection, items: list[dict]) -> None:
    """Liste des recettes : ajoute à chacune ses calories par personne, au dixième
    (None : rien de compté)."""
    for item in items:
        found = recipe_kcal(conn, item["id"])
        per_person = found["per_person"]
        item["kcal"] = {"per_person": round(per_person, 1) if per_person is not None else None, "partial": found["partial"]}


def lightest_first(items: list[dict]) -> list[dict]:
    """Tri « plus léger d'abord » : calories par personne croissantes, les recettes
    sans calories comptées à la fin, dans l'ordre reçu (titre)."""
    return sorted(items, key=lambda item: (item["kcal"]["per_person"] is None, item["kcal"]["per_person"] or 0))


def link(conn: sqlite3.Connection, user_id: int, ingredient: str, food_code: str | None, piece_grams: float | None) -> None:
    """Retient l'aliment d'un ingrédient pour toute la maison ; sans aliment : « ne pas compter »."""
    name_key = key(ingredient)
    if not name_key:
        raise NutritionError("name_invalid")
    if food_code is not None and food_code not in foods():
        raise NutritionError("food_unknown")
    conn.execute(
        "INSERT INTO nutrition_links (ingredient_key, food_code, piece_grams, updated_by) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (ingredient_key) DO UPDATE SET food_code = excluded.food_code, piece_grams = excluded.piece_grams,"
        " updated_by = excluded.updated_by, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now')",
        (name_key, food_code, piece_grams, user_id),
    )


def unlink(conn: sqlite3.Connection, ingredient: str) -> None:
    """Oublie le choix : l'aliment est de nouveau deviné."""
    conn.execute("DELETE FROM nutrition_links WHERE ingredient_key = ?", (key(ingredient),))


def ingredient_name(conn: sqlite3.Connection, recipe_id: int, ingredient_id: int) -> str:
    row = conn.execute("SELECT name FROM recipe_ingredients WHERE id = ? AND recipe_id = ?", (ingredient_id, recipe_id)).fetchone()
    if row is None:
        raise NutritionError("not_found", 404)
    return row["name"]


def use_computed(conn: sqlite3.Connection, recipe_id: int, value: bool) -> None:
    if conn.execute("UPDATE recipe_nutrition SET use_computed = ? WHERE recipe_id = ?", (int(value), recipe_id)).rowcount == 0:
        raise NutritionError("not_found", 404)


# --- Valeurs données par une page importée (schema.org NutritionInformation).

_SCHEMA = {
    "kcal": "calories", "protein": "proteinContent", "carbs": "carbohydrateContent", "sugars": "sugarContent",
    "fat": "fatContent", "sat_fat": "saturatedFatContent", "fibre": "fiberContent",
}
_AMOUNT = re.compile(r"(\d+(?:[.,]\d+)?)\s*(kcal|cal|kj|mg|g)?", re.IGNORECASE)


def _amount(value, nutrient: str) -> float | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        number, unit = float(value), ""
    elif isinstance(value, str):
        match = _AMOUNT.search(value)
        if not match:
            return None
        number, unit = float(match.group(1).replace(",", ".")), (match.group(2) or "").lower()
    else:
        return None
    if nutrient == "kcal" and unit == "kj":
        number /= 4.184
    elif nutrient != "kcal" and unit == "mg":
        number /= 1000
    return round(number, 2) if 0 <= number < 100_000 else None


def from_schema(value, servings: int | None) -> dict | None:
    """Valeurs par personne lues dans une page ; None si elle n'en donne pas d'utilisable.

    schema.org les donne par portion ; une page qui dit « pour la recette » (servingSize)
    est ramenée à une personne avec le nombre de personnes lu."""
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, dict)), None)
    if not isinstance(value, dict):
        return None
    result = {n: _amount(value.get(field), n) for n, field in _SCHEMA.items()}
    sodium = _amount(value.get("sodiumContent"), "salt")
    # Sel = sodium × 2,5.
    result["salt"] = round(sodium * 2.5, 2) if sodium is not None else None
    if result["kcal"] is None:
        return None
    size = str(value.get("servingSize") or "").lower()
    if servings and servings > 1 and any(word in size for word in ("recette", "recipe", "total")):
        result = {n: round(v / servings, 2) if v is not None else None for n, v in result.items()}
    return result


def save_site(conn: sqlite3.Connection, recipe_id: int, values: dict) -> None:
    conn.execute(
        f"INSERT OR REPLACE INTO recipe_nutrition (recipe_id, {', '.join(NUTRIENTS)}) VALUES (?, {', '.join('?' * len(NUTRIENTS))})",
        (recipe_id, *(values.get(n) for n in NUTRIENTS)),
    )


# --- Export et restauration.


def export_links(conn: sqlite3.Connection) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute("SELECT ingredient_key, food_code, piece_grams, updated_at FROM nutrition_links ORDER BY ingredient_key")
    ]


def export_recipe(conn: sqlite3.Connection, recipe_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM recipe_nutrition WHERE recipe_id = ?", (recipe_id,)).fetchone()
    return {**{n: row[n] for n in NUTRIENTS}, "use_computed": bool(row["use_computed"])} if row else None


def restore_links(conn: sqlite3.Connection, entries) -> None:
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("ingredient_key"), str) or not entry["ingredient_key"]:
            continue
        code = entry.get("food_code")
        piece = entry.get("piece_grams")
        conn.execute(
            "INSERT OR REPLACE INTO nutrition_links (ingredient_key, food_code, piece_grams) VALUES (?, ?, ?)",
            (
                entry["ingredient_key"][:120],
                code if isinstance(code, str) and 0 < len(code) <= 12 else None,
                piece if isinstance(piece, (int, float)) and 0 < piece <= 100000 else None,
            ),
        )


def restore_recipe(conn: sqlite3.Connection, recipe_id: int, entry) -> None:
    if not isinstance(entry, dict):
        return
    values = {n: entry.get(n) if isinstance(entry.get(n), (int, float)) and entry.get(n) >= 0 else None for n in NUTRIENTS}
    save_site(conn, recipe_id, values)
    if entry.get("use_computed"):
        conn.execute("UPDATE recipe_nutrition SET use_computed = 1 WHERE recipe_id = ?", (recipe_id,))
