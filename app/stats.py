"""Statistiques de la cave et des recettes, en lecture seule.

Cave : ce que la personne voit de la cave du foyer affiché (types et emplacements
permis), sans les types qu'elle a masqués, éventuellement limité à un type. Les
chiffres « en cave » décrivent la cave du jour ; ceux d'une période (achats,
sorties, les plus bues) ne comptent que les 3 ou 12 derniers mois, ou tout.

Recettes : la bibliothèque est commune à la famille. « Moi » ne compte que les
cuissons, favoris et notes de la personne ; « Toute la famille » ceux de tous.
La composition de la bibliothèque (catégories, étiquettes, provenance, temps)
ne dépend pas de ce choix.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from datetime import date
from statistics import median
from urllib.parse import urlsplit

from . import cellar
from .units import fold

PERIODS = ("3m", "12m", "all")
SCOPES = ("me", "family")
# Groupes de « Ce que contient la cave », dans un ordre fixe (une couleur chacun).
GROUPS = ("red", "sparkling", "white", "rose", "beer", "spirits", "other")
WINDOWS = ("ending", "ready", "early", "past")
PRICE_BANDS = (10, 20, 40, 80)
TIME_BANDS = (30, 60, 120)
# Millésimes : au-delà de 15 colonnes, les plus anciens sont regroupés.
VINTAGE_COLUMNS = 15
TOP = 5
FORGOTTEN_MONTHS = 6


class StatsError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def _months_back(today: date, months: int) -> date:
    """Premier jour du mois, `months - 1` mois avant celui d'aujourd'hui."""
    index = today.year * 12 + today.month - 1 - (months - 1)
    return date(index // 12, index % 12 + 1, 1)


def _start(period: str, today: date) -> date | None:
    if period not in PERIODS:
        raise StatsError("period_invalid")
    return None if period == "all" else _months_back(today, 3 if period == "3m" else 12)


def _buckets(period: str, today: date, first: str | None) -> tuple[str, list[str]]:
    """Colonnes du graphique : les mois de la période, ou les années depuis la première date."""
    if period != "all":
        start = _start(period, today)
        months = 3 if period == "3m" else 12
        keys = []
        for shift in range(months):
            index = start.year * 12 + start.month - 1 + shift
            keys.append(f"{index // 12:04d}-{index % 12 + 1:02d}")
        return "month", keys
    first_year = int(first[:4]) if first else today.year
    # Au moins 5 années, au plus 31 : une seule colonne ne dirait rien.
    first_year = max(min(first_year, today.year - 4), today.year - 30)
    return "year", [str(year) for year in range(first_year, today.year + 1)]


def _key(day: str, unit: str) -> str:
    return day[:7] if unit == "month" else day[:4]


def _in_period(day: str | None, start: date | None, today: date) -> bool:
    return bool(day) and (start is None or day >= start.isoformat()) and day <= today.isoformat()


# --- Cave


def _group(item_type: str, color: str | None) -> str:
    if item_type == "beer":
        return "beer"
    if item_type != "wine":
        return "spirits"
    return color if color in ("red", "sparkling", "white", "rose") else "other"


def cellar_stats(
    conn: sqlite3.Connection, user_id: int, requested: int | None, period: str, item_type: str | None, today: date
) -> dict:
    start = _start(period, today)
    readable = cellar.readable_households(conn, user_id)
    household_id = cellar.current_household(conn, user_id, requested)
    base = {"households": readable, "period": period}
    if household_id is None:
        return {**base, "household": None}
    access = cellar.require(conn, household_id, user_id)
    mine = cellar.settings(conn, user_id)
    hidden = set(mine["hidden_types"])
    types = [t for t in cellar.TYPES if t not in hidden and cellar._type_allowed(access, t)]
    if item_type is not None and item_type not in types:
        raise StatsError("type_invalid")

    items = {
        row["id"]: row
        for row in conn.execute("SELECT * FROM cellar_items WHERE household_id = ?", (household_id,))
        if row["type"] in types
    }
    by_item = cellar._bottles_by_item(conn, list(items))
    bottles = [
        (items[item_id], b)
        for item_id, rows in by_item.items()
        for b in rows
        if cellar._place_allowed(access, b["place_id"])
    ]
    # Types qui ont au moins une bouteille visible : ce sont les choix proposés.
    present_types = [t for t in types if any(i["type"] == t for i, _ in bottles)]
    if item_type:
        bottles = [(i, b) for i, b in bottles if i["type"] == item_type]
    details = {item_id: json.loads(row["details"]) for item_id, row in items.items()}
    present = [(i, b) for i, b in bottles if b["status"] in cellar.IN_CELLAR]
    seen = {i["id"] for i, _ in bottles}

    # Chiffres du haut.
    prices = sorted(b["price"] for _, b in present if b["price"] is not None)
    outs = [(i, b) for i, b in bottles if b["status"] in cellar.OUT and _in_period(b["out_on"], start, today)]
    out_counts = Counter(b["status"] for _, b in outs)
    reviews = conn.execute(
        "SELECT r.item_id, r.rating FROM cellar_reviews r JOIN cellar_items i ON i.id = r.item_id"
        " WHERE i.household_id = ? AND r.rating IS NOT NULL",
        (household_id,),
    ).fetchall()
    ratings = [r["rating"] for r in reviews if r["item_id"] in seen]

    # Composition, garde.
    groups = Counter(_group(i["type"], details[i["id"]].get("color")) for i, _ in present)
    windows: Counter = Counter()
    unknown = 0
    for i, _ in present:
        status = cellar._now_status(details[i["id"]], today, mine["alert_months"])
        if status:
            windows[status] += 1
        elif i["type"] == "wine":
            unknown += 1

    # Entrées (achats et cadeaux : date d'achat ou de réception, sinon d'ajout) et sorties par mois ou par année.
    bought_on = {b["id"]: b["purchased_on"] or b["created_at"][:10] for _, b in bottles}
    first = min([bought_on[b["id"]] for _, b in bottles] + [b["out_on"] for _, b in bottles if b["out_on"]], default=None)
    unit, keys = _buckets(period, today, first)
    entered = [b for _, b in bottles if _in_period(bought_on[b["id"]], start, today)]
    buys = Counter(_key(bought_on[b["id"]], unit) for b in entered)
    outs_by = Counter(_key(b["out_on"], unit) for _, b in outs)

    # Pays de la fiche, sans tenir compte des majuscules ni des accents ; le nom affiché est
    # l'écriture la plus fréquente. Les fiches sans pays sont comptées à part.
    spellings: dict[str, Counter] = {}
    for i, _ in present:
        name = i["country"].strip()
        if name:
            spellings.setdefault(fold(name), Counter())[name] += 1
    countries = sorted(
        ((names.most_common(1)[0][0], sum(names.values())) for names in spellings.values()),
        key=lambda kv: (-kv[1], fold(kv[0])),
    )
    no_country = sum(not i["country"].strip() for i, _ in present)

    # Millésimes.
    years = Counter(i["vintage"] for i, _ in present if i["vintage"])
    vintages = []
    if years:
        low, high = min(years), max(years)
        cut = high - VINTAGE_COLUMNS + 1 if high - low + 1 > VINTAGE_COLUMNS else None
        if cut is not None:
            vintages.append({"year": cut - 1, "count": sum(n for y, n in years.items() if y < cut), "older": True})
        vintages += [{"year": y, "count": years.get(y, 0), "older": False} for y in range(cut or low, high + 1)]

    # Valeur de la cave : prix d'achat des bouteilles en cave (entamées comptées entières),
    # par groupe et par emplacement. Les cadeaux n'ont pas de prix.
    value_groups: dict[str, list] = {}
    value_places: dict[int | None, list] = {}
    for i, b in present:
        for table, key in ((value_groups, _group(i["type"], details[i["id"]].get("color"))), (value_places, b["place_id"])):
            row = table.setdefault(key, [0.0, 0, 0])
            row[1] += 1
            if b["price"] is not None:
                row[0] += b["price"]
                row[2] += 1
    place_names = {
        row["id"]: {"room": row["room"], "name": row["name"]}
        for row in conn.execute("SELECT id, room, name FROM cellar_places WHERE household_id = ?", (household_id,))
    }

    def value_rows(table: dict, describe) -> list[dict]:
        rows = [{**describe(key), "value": round(v, 2), "bottles": n, "priced": priced} for key, (v, n, priced) in table.items()]
        return sorted(rows, key=lambda r: (-r["value"], -r["bottles"]))

    # Dépenses : prix d'achat des bouteilles entrées sur la période, au mois (ou à l'année) de leur achat.
    spent = Counter()
    for b in entered:
        if b["price"] is not None:
            spent[_key(bought_on[b["id"]], unit)] += b["price"]

    # Prix d'achat.
    bands = [0] * (len(PRICE_BANDS) + 1)
    for price in prices:
        bands[sum(price >= bound for bound in PRICE_BANDS)] += 1
    dearest = max(((i, b) for i, b in present if b["price"] is not None), key=lambda ib: ib[1]["price"], default=None)

    def card(row) -> dict:
        d = details[row["id"]]
        return {
            "id": row["id"], "type": row["type"], "name": row["name"], "vintage": row["vintage"],
            "color": d.get("color"), "appellation": d.get("appellation", ""), "region": row["region"], "country": row["country"],
        }

    # Les mieux notées : moyenne des notes du foyer (fiches visibles).
    averages: dict[int, list[int]] = {}
    for r in reviews:
        if r["item_id"] in seen:
            averages.setdefault(r["item_id"], []).append(r["rating"])
    best = sorted(
        averages.items(), key=lambda kv: (-sum(kv[1]) / len(kv[1]), -len(kv[1]), fold(items[kv[0]]["name"]), kv[0])
    )[:TOP]
    drunk = Counter(i["id"] for i, b in outs if b["status"] == "drunk")
    most = sorted(drunk.items(), key=lambda kv: (-kv[1], fold(items[kv[0]]["name"]), kv[0]))[:TOP]

    household = next(h for h in readable if h["id"] == household_id)
    return {
        **base,
        "household": {"id": household["id"], "name": household["name"]},
        "types": present_types,
        "type": item_type,
        "bottles": len(present),
        "references": len({i["id"] for i, _ in present}),
        "opened": sum(b["status"] == "opened" for _, b in present),
        "paid": round(sum(prices), 2),
        "priced": len(prices),
        # Bouteilles reçues en cadeau, en cave : hors du total payé et des prix.
        "gifts": sum(bool(b["gift"]) for _, b in present),
        "out": {"total": len(outs), **{s: out_counts.get(s, 0) for s in cellar.OUT}},
        "rating": round(sum(ratings) / len(ratings) / 2, 1) if ratings else None,
        "ratings": len(ratings),
        "groups": [{"group": g, "count": groups[g]} for g in GROUPS if groups[g]],
        "windows": {w: windows.get(w, 0) for w in WINDOWS},
        "alert_months": mine["alert_months"],
        "window_unknown": unknown,
        "timeline": {
            "unit": unit,
            "columns": [{"key": k, "bought": buys.get(k, 0), "out": outs_by.get(k, 0), "spent": round(spent.get(k, 0), 2)} for k in keys],
            "bought": sum(buys.values()),
            "spent": round(sum(spent.values()), 2),
            "spent_bottles": sum(b["price"] is not None for b in entered),
            "gifts": sum(bool(b["gift"]) for b in entered),
            "out": len(outs),
        },
        "value": {
            "groups": value_rows(value_groups, lambda g: {"group": g}),
            "places": value_rows(value_places, lambda p: {"place_id": p, **place_names.get(p, {"room": None, "name": None})}),
        },
        "countries": [{"name": name, "count": n} for name, n in countries],
        "no_country": no_country,
        "vintages": vintages,
        "no_vintage": sum(1 for i, _ in present if not i["vintage"]),
        "prices": {
            "mean": round(sum(prices) / len(prices), 2) if prices else None,
            "median": round(median(prices), 2) if prices else None,
            "max": prices[-1] if prices else None,
            "dearest": card(dearest[0]) if dearest else None,
            "bands": bands,
        },
        "best": [{**card(items[k]), "rating": round(sum(v) / len(v)) / 2, "ratings": len(v)} for k, v in best],
        "most_drunk": [{**card(items[k]), "count": n} for k, n in most],
    }


# --- Recettes


def _site(source: str) -> str | None:
    source = (source or "").strip()
    if not source.lower().startswith(("http://", "https://")):
        return None
    host = (urlsplit(source).hostname or "").lower()
    return host.removeprefix("www.") or None


def recipe_stats(conn: sqlite3.Connection, user_id: int, scope: str, period: str, today: date) -> dict:
    if scope not in SCOPES:
        raise StatsError("scope_invalid")
    start = _start(period, today)
    mine = scope == "me"
    who, who_params = ("AND user_id = ?", (user_id,)) if mine else ("", ())

    recipes = {r["id"]: r for r in conn.execute("SELECT * FROM recipes")}
    added = sum(
        1 for r in recipes.values()
        if _in_period(r["created_at"][:10], start, today) and (not mine or r["created_by"] == user_id)
    )

    cooked = conn.execute(f"SELECT recipe_id, cooked_on FROM recipe_cooked WHERE 1 = 1 {who}", who_params).fetchall()
    last: dict[int, str] = {}
    for row in cooked:
        last[row["recipe_id"]] = max(last.get(row["recipe_id"], ""), row["cooked_on"])
    in_period = [row for row in cooked if _in_period(row["cooked_on"], start, today)]
    times = Counter(row["recipe_id"] for row in in_period)

    personal = conn.execute(f"SELECT recipe_id, favorite, rating FROM recipe_user WHERE 1 = 1 {who}", who_params).fetchall()
    favorites = {row["recipe_id"] for row in personal if row["favorite"]}
    rated = [row for row in personal if row["rating"]]

    first = min([row["cooked_on"] for row in cooked], default=None)
    unit, keys = _buckets(period, today, first)
    by_key = Counter(_key(row["cooked_on"], unit) for row in in_period)

    def card(recipe_id: int) -> dict:
        r = recipes[recipe_id]
        return {"id": r["id"], "title": r["title"], "category": r["category"], "last_cooked": last.get(recipe_id)}

    most = sorted(times.items(), key=lambda kv: (-kv[1], fold(recipes[kv[0]]["title"]), kv[0]))[:TOP]
    limit = _months_back(today, FORGOTTEN_MONTHS + 1).replace(day=min(today.day, 28)).isoformat()
    forgotten = [
        {**card(rid), "created_at": recipes[rid]["created_at"][:10]}
        for rid in favorites
        if last.get(rid, "") < limit
    ]
    # Les plus anciennes cuissons d'abord, puis celles jamais cuisinées (les plus anciennes d'abord).
    forgotten.sort(key=lambda r: (r["last_cooked"] is None, r["last_cooked"] or r["created_at"], fold(r["title"])))

    categories = Counter(r["category"] or "other" for r in recipes.values())
    tags = Counter()
    labels: dict[str, str] = {}
    for row in conn.execute("SELECT tag FROM recipe_tags"):
        key = fold(row["tag"])
        labels.setdefault(key, row["tag"])
        tags[key] += 1

    methods: dict[int, set[str]] = {}
    for row in conn.execute("SELECT recipe_id, method FROM recipe_provenance"):
        methods.setdefault(row["recipe_id"], set()).add(row["method"])
    origins = Counter()
    sites = Counter()
    for r in recipes.values():
        found = methods.get(r["id"], set())
        site = _site(r["source"])
        origin = "site" if "page" in found or (site and not found) else "scan" if "read" in found else "paste" if "text" in found else "hand"
        origins[origin] += 1
        if origin == "site" and site:
            sites[site] += 1

    durations = [sum(r[k] or 0 for k in ("prep_minutes", "cook_minutes", "rest_minutes")) for r in recipes.values()]
    time_bands = [0] * (len(TIME_BANDS) + 1)
    for minutes in durations:
        if minutes:
            time_bands[sum(minutes >= bound for bound in TIME_BANDS)] += 1

    return {
        "scope": scope,
        "period": period,
        "recipes": len(recipes),
        "added": added,
        "cooked": len(in_period),
        "cooked_recipes": len(times),
        "favorites": len(favorites),
        "favorites_never": sum(1 for rid in favorites if rid not in last),
        "rating": round(sum(r["rating"] for r in rated) / len(rated) / 2, 1) if rated else None,
        "rated": len({r["recipe_id"] for r in rated}),
        "timeline": {
            "unit": unit,
            "columns": [{"key": k, "cooked": by_key.get(k, 0)} for k in keys],
        },
        "most_cooked": [{**card(rid), "count": n} for rid, n in most],
        "forgotten": forgotten,
        "categories": [{"category": c, "count": categories[c]} for c in sorted(categories, key=lambda c: (-categories[c], c))],
        "tags": [{"tag": labels[k], "count": n} for k, n in sorted(tags.items(), key=lambda kv: (-kv[1], kv[0]))],
        "origins": {o: origins.get(o, 0) for o in ("site", "hand", "paste", "scan")},
        "sites": [{"site": s, "count": n} for s, n in sorted(sites.items(), key=lambda kv: (-kv[1], kv[0]))[:3]],
        "times": time_bands,
        "no_time": sum(1 for minutes in durations if not minutes),
    }
