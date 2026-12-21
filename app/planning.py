"""Planning des repas de la semaine, commun au foyer.

Chaque membre du foyer, quels que soient ses accès au stock ou à la cave, lit et
modifie le planning. Une case par jour et par moment (petit-déjeuner, midi, goûter,
soir) : une recette, ou un repas libre (« Resto », « Restes »…). Les moments montrés
sont un réglage de chaque personne ; ceux qu'elle cache restent enregistrés.

Un repas cuisiné l'est à une date locale. Pour une recette, marquer le repas ajoute
l'entrée « cuisinée le » de la personne (si elle a les recettes), et inversement : une
recette notée cuisinée (fin du mode cuisine, fiche) marque le repas prévu ce jour-là.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta

from . import households, nutrition, recipes, seasons, stock_recipe, users
from . import meals as shared_meals

MOMENTS = ("breakfast", "lunch", "snack", "dinner")
DEFAULT_MOMENTS = ("lunch", "dinner")
LABEL_MAX = 100
# Idées : favorites pas cuisinées depuis au moins ce nombre de jours.
FORGOTTEN_DAYS = 21
IDEAS = 6


class PlanningError(Exception):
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
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def enabled(conn: sqlite3.Connection, user_id: int, module: str) -> bool:
    """Module autorisé par l'admin et activé par la personne."""
    return any(m["id"] == module and m["enabled"] for m in users.modules(conn, user_id))


def recipes_allowed(conn: sqlite3.Connection, user_id: int) -> bool:
    return users.module_allowed(conn, user_id, "recipes")


# --- Foyers et réglages


def my_households(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    return [{"id": h["id"], "name": h["name"]} for h in households.overview(conn, user_id)["mine"]]


def _member(conn: sqlite3.Connection, household_id: int, user_id: int) -> None:
    if not conn.execute(
        "SELECT 1 FROM household_members WHERE household_id = ? AND user_id = ?", (household_id, user_id)
    ).fetchone():
        raise PlanningError("not_found", 404)


def current_household(conn: sqlite3.Connection, user_id: int, requested: int | None = None) -> int | None:
    """Foyer affiché : celui demandé (retenu pour la suite), sinon le dernier choisi, sinon le premier."""
    mine = [h["id"] for h in my_households(conn, user_id)]
    if requested is not None:
        if requested not in mine:
            raise PlanningError("not_found", 404)
        conn.execute(
            "INSERT INTO planning_user (user_id, household_id) VALUES (?, ?)"
            " ON CONFLICT (user_id) DO UPDATE SET household_id = excluded.household_id",
            (user_id, requested),
        )
        return requested
    row = conn.execute("SELECT household_id FROM planning_user WHERE user_id = ?", (user_id,)).fetchone()
    if row and row["household_id"] in mine:
        return row["household_id"]
    return mine[0] if mine else None


def moments(conn: sqlite3.Connection, user_id: int) -> list[str]:
    row = conn.execute("SELECT moments FROM planning_user WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return list(DEFAULT_MOMENTS)
    chosen = set(row["moments"].split(","))
    return [m for m in MOMENTS if m in chosen] or list(DEFAULT_MOMENTS)


def settings(conn: sqlite3.Connection, user_id: int) -> dict:
    return {"moments": moments(conn, user_id)}


def update_settings(conn: sqlite3.Connection, user_id: int, chosen: list[str]) -> dict:
    if not chosen or any(m not in MOMENTS for m in chosen):
        raise PlanningError("moments_invalid")
    value = ",".join(m for m in MOMENTS if m in set(chosen))
    conn.execute(
        "INSERT INTO planning_user (user_id, moments) VALUES (?, ?)"
        " ON CONFLICT (user_id) DO UPDATE SET moments = excluded.moments",
        (user_id, value),
    )
    return settings(conn, user_id)


# --- Lecture


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


_MEAL_COLUMNS = (
    "m.id, m.household_id, m.day, m.moment, m.recipe_id, m.label, m.servings, m.cooked_on, m.created_by,"
    " r.title AS recipe_title, r.photo_id AS recipe_photo, r.servings AS recipe_servings, u.display_name AS author"
)
_MEAL_FROM = "FROM meal_plan m LEFT JOIN recipes r ON r.id = m.recipe_id LEFT JOIN users u ON u.id = m.created_by"


def _meal(row: sqlite3.Row) -> dict:
    recipe = None
    if row["recipe_id"] is not None:
        recipe = {"id": row["recipe_id"], "title": row["recipe_title"], "photo_id": row["recipe_photo"], "servings": row["recipe_servings"]}
    return {
        "id": row["id"],
        "household_id": row["household_id"],
        "day": row["day"],
        "moment": row["moment"],
        "recipe": recipe,
        "label": row["label"],
        "servings": row["servings"],
        "cooked_on": row["cooked_on"],
        "author": {"id": row["created_by"], "name": row["author"]} if row["created_by"] is not None else None,
    }


def meal(conn: sqlite3.Connection, meal_id: int, user_id: int) -> dict:
    row = conn.execute(f"SELECT {_MEAL_COLUMNS} {_MEAL_FROM} WHERE m.id = ?", (meal_id,)).fetchone()
    if row is None:
        raise PlanningError("not_found", 404)
    _member(conn, row["household_id"], user_id)
    return _meal(row)


def meals(conn: sqlite3.Connection, household_id: int, first: date, last: date) -> list[dict]:
    rows = conn.execute(
        f"SELECT {_MEAL_COLUMNS} {_MEAL_FROM} WHERE m.household_id = ? AND m.day BETWEEN ? AND ? ORDER BY m.day, m.moment",
        (household_id, first.isoformat(), last.isoformat()),
    ).fetchall()
    order = {m: n for n, m in enumerate(MOMENTS)}
    return sorted((_meal(r) for r in rows), key=lambda m: (m["day"], order[m["moment"]]))


def show_nutrition(conn: sqlite3.Connection, user_id: int) -> bool:
    """Calories prévues : la personne affiche la nutrition et a les recettes."""
    row = conn.execute("SELECT show_nutrition FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    return bool(row and row["show_nutrition"]) and enabled(conn, user_id, "recipes")


def add_kcal(conn: sqlite3.Connection, meals_list: list[dict]) -> None:
    """Ajoute à chaque repas ses calories prévues : par personne et en tout (selon le
    nombre de personnes du repas, à défaut celui de la recette). Repas libre : aucune."""
    known: dict[int, dict] = {}
    for item in meals_list:
        recipe = item["recipe"]
        if recipe is None:
            item["kcal"] = None
            continue
        if recipe["id"] not in known:
            known[recipe["id"]] = nutrition.recipe_kcal(conn, recipe["id"])
        found = known[recipe["id"]]
        per_person = found["per_person"]
        people = item["servings"] or recipe["servings"]
        item["kcal"] = {
            # Au dixième : l'écran arrondit après avoir fait les totaux du jour.
            "per_person": round(per_person, 1) if per_person is not None else None,
            "total": round(per_person * people, 1) if per_person is not None else None,
            "partial": found["partial"],
        }


def week(conn: sqlite3.Connection, user_id: int, requested: int | None, start: date, today: date) -> dict:
    """La semaine (lundi à dimanche) qui contient `start`, dans le foyer affiché."""
    mine = my_households(conn, user_id)
    household_id = current_household(conn, user_id, requested)
    first = monday(start)
    last = first + timedelta(days=6)
    found = meals(conn, household_id, first, last) if household_id else []
    kcal = show_nutrition(conn, user_id)
    if kcal:
        add_kcal(conn, found)
    return {
        "households": mine,
        "household": next((h for h in mine if h["id"] == household_id), None),
        "start": first.isoformat(),
        "today": today.isoformat(),
        "days": [(first + timedelta(days=n)).isoformat() for n in range(7)],
        "moments": moments(conn, user_id),
        "recipes": recipes_allowed(conn, user_id),
        "meals": found,
        # Calories prévues (réglage « Afficher la nutrition ») : chaque repas porte `kcal`.
        "nutrition": kcal,
        # Repas partagés de la semaine (module actif) : au soir à partir de 17 h, sinon au midi.
        "shared": shared_meals.in_week(conn, user_id, household_id, first, last) if household_id and enabled(conn, user_id, "meals") else [],
    }


def upcoming(conn: sqlite3.Connection, user_id: int, today: date) -> dict:
    """Tuile « Au menu » : aujourd'hui et demain, pour les moments de la personne.
    L'appareil, qui connaît l'heure, retire les moments passés."""
    mine = my_households(conn, user_id)
    household_id = current_household(conn, user_id)
    shown = moments(conn, user_id)
    days = [today, today + timedelta(days=1)]
    found = {(m["day"], m["moment"]): m for m in meals(conn, household_id, days[0], days[1])} if household_id else {}
    return {
        "household": next((h for h in mine if h["id"] == household_id), None),
        "several": len(mine) > 1,
        "slots": [
            {"day": d.isoformat(), "moment": m, "meal": found.get((d.isoformat(), m))}
            for d in days
            for m in shown
        ],
    }


def ideas(conn: sqlite3.Connection, user_id: int, today: date) -> dict:
    """Idées pour une case : recettes faisables avec le stock, favorites oubliées.

    Chaque section n'existe que si les modules qu'elle demande sont actifs."""
    result: dict = {"stock": None, "season": None, "favorites": None}
    if not enabled(conn, user_id, "recipes"):
        return result
    if enabled(conn, user_id, "stock"):
        found = stock_recipe.suggest(conn, user_id, None, today)
        if found["household"] is not None:
            result["stock"] = [
                {k: r[k] for k in ("id", "title", "photo_id", "servings", "missing")}
                for r in [*found["ready"], *found["almost"]][:IDEAS]
            ]
    limit = (today - timedelta(days=FORGOTTEN_DAYS)).isoformat()
    result["season"] = _season_ideas(conn, user_id, today, limit)
    rows = conn.execute(
        "SELECT r.id, r.title, r.photo_id, r.servings,"
        " (SELECT max(c.cooked_on) FROM recipe_cooked c WHERE c.recipe_id = r.id AND c.user_id = ?) AS last_cooked"
        " FROM recipes r JOIN recipe_user ru ON ru.recipe_id = r.id AND ru.user_id = ? AND ru.favorite = 1",
        (user_id, user_id),
    ).fetchall()
    forgotten = [dict(r) for r in rows if r["last_cooked"] is None or r["last_cooked"] <= limit]
    forgotten.sort(key=lambda r: (r["last_cooked"] or "", r["title"].casefold()))
    result["favorites"] = forgotten[:IDEAS]
    return result


def _season_ideas(conn: sqlite3.Connection, user_id: int, today: date, limit: str) -> list[dict]:
    """Recettes de saison pas cuisinées depuis trois semaines : favorites d'abord, avec leurs
    fruits et légumes de saison."""
    fresh = seasons.in_season_ids(conn, today.month)
    if not fresh:
        return []
    marks = ",".join("?" * len(fresh))
    rows = conn.execute(
        "SELECT r.id, r.title, r.photo_id, r.servings, coalesce(ru.favorite, 0) AS favorite,"
        " (SELECT max(c.cooked_on) FROM recipe_cooked c WHERE c.recipe_id = r.id AND c.user_id = ?) AS last_cooked"
        f" FROM recipes r LEFT JOIN recipe_user ru ON ru.recipe_id = r.id AND ru.user_id = ? WHERE r.id IN ({marks})",  # noqa: S608 — marques « ? »
        (user_id, user_id, *fresh),
    ).fetchall()
    lang = users.language(conn, user_id)
    found = [r for r in rows if r["last_cooked"] is None or r["last_cooked"] <= limit]
    found.sort(key=lambda r: (not r["favorite"], r["title"].casefold()))
    return [
        {"id": r["id"], "title": r["title"], "photo_id": r["photo_id"], "servings": r["servings"],
         "fresh": [seasons.label(slug, lang) for slug in fresh[r["id"]]]}
        for r in found[:IDEAS]
    ]


# --- Validation


def _day(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except (TypeError, ValueError):
        raise PlanningError("date_invalid") from None


def _moment(value: str) -> str:
    if value not in MOMENTS:
        raise PlanningError("moment_invalid")
    return value


def _label(value) -> str:
    text = " ".join(str(value or "").split())
    if len(text) > LABEL_MAX:
        raise PlanningError("label_invalid")
    return text


def _servings(value) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 100:
        raise PlanningError("servings_invalid")
    return value


def _recipe(conn: sqlite3.Connection, user_id: int, recipe_id: int) -> None:
    if not recipes_allowed(conn, user_id):
        raise PlanningError("module_forbidden", 403)
    if not conn.execute("SELECT 1 FROM recipes WHERE id = ?", (recipe_id,)).fetchone():
        raise PlanningError("recipe_not_found", 404)


def _taken(conn: sqlite3.Connection, household_id: int, day: str, moment: str):
    return conn.execute(
        "SELECT id FROM meal_plan WHERE household_id = ? AND day = ? AND moment = ?", (household_id, day, moment)
    ).fetchone()


# --- Écriture


def add(conn: sqlite3.Connection, user_id: int, household_id: int, day: str, moment: str,
        recipe_id: int | None = None, label: str = "", servings: int | None = None) -> dict:
    """Prévoit un repas dans une case libre ; « slot_taken » si elle est prise."""
    _member(conn, household_id, user_id)
    day, moment, label, servings = _day(day), _moment(moment), _label(label), _servings(servings)
    if recipe_id is not None:
        _recipe(conn, user_id, recipe_id)
        label = ""
    elif not label:
        raise PlanningError("label_invalid")
    with transaction(conn):
        if _taken(conn, household_id, day, moment):
            raise PlanningError("slot_taken", 409)
        meal_id = conn.execute(
            "INSERT INTO meal_plan (household_id, day, moment, recipe_id, label, servings, created_by) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (household_id, day, moment, recipe_id, label, servings, user_id),
        ).lastrowid
    return meal(conn, meal_id, user_id)


def update(conn: sqlite3.Connection, meal_id: int, user_id: int, changes: dict) -> dict:
    """Change le nombre de personnes, ou le texte d'un repas libre."""
    current = meal(conn, meal_id, user_id)
    values = {}
    if "servings" in changes:
        values["servings"] = _servings(changes["servings"])
    if "label" in changes:
        if current["recipe"] is not None:
            raise PlanningError("label_invalid")
        values["label"] = _label(changes["label"])
        if not values["label"]:
            raise PlanningError("label_invalid")
    if values:
        assignments = ", ".join(f"{k} = ?" for k in values)  # noms : liste blanche ci-dessus
        conn.execute(
            f"UPDATE meal_plan SET {assignments}, updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (*values.values(), meal_id),
        )
    return meal(conn, meal_id, user_id)


def move(conn: sqlite3.Connection, meal_id: int, user_id: int, day: str, moment: str) -> dict:
    """Déplace un repas ; si la case est prise, les deux repas échangent leur place."""
    current = meal(conn, meal_id, user_id)
    day, moment = _day(day), _moment(moment)
    if (day, moment) == (current["day"], current["moment"]):
        return {"meal": current, "swapped": None}
    household_id = current["household_id"]
    with transaction(conn):
        other = _taken(conn, household_id, day, moment)
        stamp = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"
        if other:
            # La contrainte d'unicité interdit l'échange direct : on libère d'abord la case.
            conn.execute(f"UPDATE meal_plan SET day = '0000-00-00', updated_at = {stamp} WHERE id = ?", (other["id"],))
        conn.execute(f"UPDATE meal_plan SET day = ?, moment = ?, updated_at = {stamp} WHERE id = ?", (day, moment, meal_id))
        if other:
            conn.execute(
                f"UPDATE meal_plan SET day = ?, moment = ?, updated_at = {stamp} WHERE id = ?",
                (current["day"], current["moment"], other["id"]),
            )
    return {"meal": meal(conn, meal_id, user_id), "swapped": meal(conn, other["id"], user_id) if other else None}


def remove(conn: sqlite3.Connection, meal_id: int, user_id: int) -> None:
    meal(conn, meal_id, user_id)
    conn.execute("DELETE FROM meal_plan WHERE id = ?", (meal_id,))


def mark_cooked(conn: sqlite3.Connection, meal_id: int, user_id: int, day: str) -> dict:
    """Marque le repas cuisiné ; pour une recette, l'ajoute aussi à l'historique de la personne."""
    current = meal(conn, meal_id, user_id)
    day = _day(day)
    if current["cooked_on"]:
        return current
    with transaction(conn):
        entry = None
        if current["recipe"] is not None and recipes_allowed(conn, user_id):
            entry = recipes.add_cooked(conn, user_id, current["recipe"]["id"], day)
        conn.execute("UPDATE meal_plan SET cooked_on = ?, cooked_entry = ? WHERE id = ?", (day, entry, meal_id))
    return meal(conn, meal_id, user_id)


def unmark_cooked(conn: sqlite3.Connection, meal_id: int, user_id: int) -> dict:
    """Le repas redevient prévu ; l'entrée « cuisinée le » ajoutée avec est retirée de
    l'historique, seulement si c'est celle de la personne (celle d'un autre reste à lui)."""
    meal(conn, meal_id, user_id)
    with transaction(conn):
        row = conn.execute("SELECT cooked_entry FROM meal_plan WHERE id = ?", (meal_id,)).fetchone()
        if row["cooked_entry"] is not None:
            conn.execute("DELETE FROM recipe_cooked WHERE id = ? AND user_id = ?", (row["cooked_entry"], user_id))
        conn.execute("UPDATE meal_plan SET cooked_on = NULL, cooked_entry = NULL WHERE id = ?", (meal_id,))
    return meal(conn, meal_id, user_id)


def recipe_cooked(conn: sqlite3.Connection, user_id: int, recipe_id: int, day: str, entry_id: int) -> list[int]:
    """Une recette notée cuisinée (fin du mode cuisine, fiche) marque le repas prévu ce
    jour-là avec elle, un par foyer de la personne. Rien si le planning est désactivé."""
    if not enabled(conn, user_id, "planning"):
        return []
    order = " ".join(f"WHEN '{m}' THEN {n}" for n, m in enumerate(MOMENTS))
    marked = []
    for household in my_households(conn, user_id):
        row = conn.execute(
            "SELECT id FROM meal_plan WHERE household_id = ? AND recipe_id = ? AND day = ? AND cooked_on IS NULL"
            f" ORDER BY CASE moment {order} END LIMIT 1",
            (household["id"], recipe_id, day),
        ).fetchone()
        if row:
            conn.execute("UPDATE meal_plan SET cooked_on = ?, cooked_entry = ? WHERE id = ?", (day, entry_id, row["id"]))
            marked.append(row["id"])
    return marked


# --- Export


def export(conn: sqlite3.Connection, user_id: int, family: bool) -> list[dict]:
    """Planning de mes foyers, ou de tous pour la famille."""
    if family:
        ids = [r["id"] for r in conn.execute("SELECT id FROM households ORDER BY id")]
    else:
        ids = [h["id"] for h in my_households(conn, user_id)]
    result = []
    for household_id in ids:
        rows = conn.execute(
            "SELECT day, moment, recipe_id, label, servings, cooked_on, created_by, created_at FROM meal_plan"
            " WHERE household_id = ? ORDER BY day, moment",
            (household_id,),
        ).fetchall()
        if rows:
            result.append({"household_id": household_id, "meals": [dict(r) for r in rows]})
    return result
