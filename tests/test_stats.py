"""Statistiques de la cave et des recettes : chiffres, périodes, accès, modules.
Données inventées."""

from datetime import date

import pytest

from app import cellar, households, recipes, stats, users
from app.db import connect, migrate
from app.stats import StatsError
from tests.conftest import add_user

TODAY = date(2026, 12, 8)


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


@pytest.fixture
def home(conn):
    """Alix propriétaire ; Basile ne voit que les vins ; Capucine n'a pas accès à la cave."""
    people = {name: add_user(conn, name.lower(), name) for name in ("Alix", "Basile", "Capucine")}
    hid = households.create(conn, people["Alix"], "Chez nous")
    households.request_join(conn, hid, people["Basile"])
    households.accept(conn, hid, people["Alix"], people["Basile"], {"stock": "read", "cellar": "read", "cellar_types": ["wine"]})
    households.request_join(conn, hid, people["Capucine"])
    households.accept(conn, hid, people["Alix"], people["Capucine"], {"stock": "read", "cellar": "none"})
    return hid, people


def item(conn, hid, uid, name, bottles, item_type="wine", **fields):
    return cellar.create_item(conn, uid, hid, {"type": item_type, "name": name, **fields}, list(bottles))


def bottle_ids(conn, item_id):
    return [r["id"] for r in conn.execute("SELECT id FROM cellar_bottles WHERE item_id = ? ORDER BY id", (item_id,))]


@pytest.fixture
def stocked(conn, home):
    hid, p = home
    a = p["Alix"]
    red = item(conn, hid, a, "Clos des Essais", [
        {"price": 12, "purchased_on": "2026-09-14"}, {"price": 12, "purchased_on": "2026-09-14"}, {"price": 30, "purchased_on": "2026-03-02"},
    ], region="Cahors", country="France", vintage=2020, details={"color": "red", "drink_from": 2024, "drink_until": 2027})
    white = item(conn, hid, a, "Blanc d'Essai", [{"price": 8, "purchased_on": "2025-01-10"}, {"purchased_on": "2026-11-20"}],
                 region="", country="France", vintage=2001, details={"color": "white", "drink_from": 2030})
    bubbles = item(conn, hid, a, "Brut d'Essai", [{"price": 95, "purchased_on": "2026-10-01"}], region="Champagne",
                   details={"color": "sparkling"})
    whisky = item(conn, hid, a, "Tourbé d'Essai", [{"price": 45, "purchased_on": "2026-06-05"}], item_type="whisky", region="Islay")
    # Sorties : deux bouteilles du rouge bues, une du blanc cassée il y a longtemps.
    first, second, _ = bottle_ids(conn, red)
    cellar.take_out(conn, first, a, "drunk", date(2026, 10, 3))
    cellar.take_out(conn, second, a, "drunk", date(2026, 11, 28))
    cellar.take_out(conn, bottle_ids(conn, white)[0], a, "broken", date(2025, 2, 1))
    cellar.set_review(conn, red, a, 4.5, "")
    cellar.set_review(conn, red, p["Basile"], 3.5, "")
    cellar.set_review(conn, whisky, a, 5, "")
    return hid, p, {"red": red, "white": white, "bubbles": bubbles, "whisky": whisky}


def test_cellar_figures(conn, stocked):
    hid, p, ids = stocked
    data = stats.cellar_stats(conn, p["Alix"], None, "12m", None, TODAY)
    assert data["household"] == {"id": hid, "name": "Chez nous"}
    assert data["types"] == ["wine", "whisky"]
    # En cave : 1 rouge, 1 blanc, 1 effervescent, 1 whisky.
    assert (data["bottles"], data["references"], data["opened"]) == (4, 4, 0)
    assert (data["paid"], data["priced"]) == (170, 3)
    assert data["out"] == {"total": 2, "drunk": 2, "gifted": 0, "broken": 0}
    # Notes du foyer sur les fiches visibles : (9 + 7 + 10) / 3 / 2.
    assert (data["rating"], data["ratings"]) == (4.3, 3)
    assert data["groups"] == [{"group": "red", "count": 1}, {"group": "sparkling", "count": 1}, {"group": "white", "count": 1}, {"group": "spirits", "count": 1}]
    # Rouge : garde jusqu'en 2027, alerte à 12 mois → à boire vite ; blanc : trop jeune ; effervescent : inconnue.
    assert data["windows"] == {"ending": 1, "ready": 0, "early": 1, "past": 0}
    assert data["window_unknown"] == 1
    timeline = data["timeline"]
    assert timeline["unit"] == "month" and len(timeline["columns"]) == 12
    assert timeline["columns"][0]["key"] == "2026-01" and timeline["columns"][-1]["key"] == "2026-12"
    by_key = {c["key"]: c for c in timeline["columns"]}
    assert by_key["2026-09"]["bought"] == 2 and by_key["2026-10"] == {"key": "2026-10", "bought": 1, "out": 1, "spent": 95}
    # Dépenses : prix des bouteilles achetées dans la période (la bouteille sans prix ne compte pas).
    assert by_key["2026-09"]["spent"] == 24 and by_key["2026-11"]["spent"] == 0
    assert (timeline["bought"], timeline["out"], timeline["spent"], timeline["spent_bottles"]) == (6, 2, 194, 5)
    # Par pays : le rouge et le blanc sont français ; l'effervescent et le whisky n'ont pas de pays.
    assert data["countries"] == [{"name": "France", "count": 2}]
    assert data["no_country"] == 2
    assert data["no_vintage"] == 2
    # Millésimes 2001 et 2020 : 20 ans, les plus anciens regroupés en « ≤ 2005 ».
    assert data["vintages"][0] == {"year": 2005, "count": 1, "older": True}
    assert [v["year"] for v in data["vintages"][1:]] == list(range(2006, 2021))
    assert data["prices"]["mean"] == 56.67 and data["prices"]["median"] == 45 and data["prices"]["max"] == 95
    assert data["prices"]["dearest"]["id"] == ids["bubbles"]
    assert data["prices"]["bands"] == [0, 0, 1, 1, 1]
    assert [b["id"] for b in data["best"]] == [ids["whisky"], ids["red"]]
    assert data["best"][1]["rating"] == 4 and data["best"][1]["ratings"] == 2
    assert data["most_drunk"] == [{**data["most_drunk"][0], "id": ids["red"], "count": 2}]


def test_cellar_value(conn, stocked):
    """Valeur de la cave : prix d'achat des bouteilles en cave, par type et par emplacement."""
    hid, p, ids = stocked
    a = p["Alix"]
    cellar_room = cellar.add_place(conn, hid, a, {"room": "Cave", "name": "Casier", "kind": "shelf"})
    bar = cellar.add_place(conn, hid, a, {"room": "Cuisine", "name": "Bar", "kind": "shelf"})
    red, white = bottle_ids(conn, ids["red"])[2], bottle_ids(conn, ids["white"])[1]
    whisky = bottle_ids(conn, ids["whisky"])[0]
    for bottle, place in ((red, cellar_room), (white, cellar_room), (whisky, bar)):
        row = conn.execute("SELECT * FROM cellar_bottles WHERE id = ?", (bottle,)).fetchone()
        cellar.update_bottle(conn, bottle, a, {**dict(row), "place_id": place})
    # Un cadeau (sans prix) et une bouteille entamée (comptée entière).
    cellar.add_bottles(conn, ids["bubbles"], a, [{"gift": True, "gift_from": "Paul", "purchased_on": "2026-12-03"}])
    cellar.open_bottle(conn, whisky, a, date(2026, 12, 5))
    value = stats.cellar_stats(conn, a, None, "12m", None, TODAY)["value"]
    assert value["groups"] == [
        {"group": "sparkling", "value": 95, "bottles": 2, "priced": 1},
        {"group": "spirits", "value": 45, "bottles": 1, "priced": 1},
        {"group": "red", "value": 30, "bottles": 1, "priced": 1},
        {"group": "white", "value": 0, "bottles": 1, "priced": 0},
    ]
    assert value["places"] == [
        {"place_id": None, "room": None, "name": None, "value": 95, "bottles": 2, "priced": 1},
        {"place_id": bar, "room": "Cuisine", "name": "Bar", "value": 45, "bottles": 1, "priced": 1},
        {"place_id": cellar_room, "room": "Cave", "name": "Casier", "value": 30, "bottles": 2, "priced": 1},
    ]
    # Basile ne voit que les vins : ni le whisky ni le bar.
    seen = stats.cellar_stats(conn, p["Basile"], hid, "12m", None, TODAY)["value"]
    assert [g["group"] for g in seen["groups"]] == ["sparkling", "red", "white"]
    assert [pl["place_id"] for pl in seen["places"]] == [None, cellar_room]


def test_cellar_countries_grouped(conn, stocked):
    """Un même pays écrit avec ou sans majuscule ne fait qu'une ligne, sous son écriture la plus fréquente."""
    hid, p, _ = stocked
    a = p["Alix"]
    item(conn, hid, a, "Rouge d'Essai", [{}], country="france")
    item(conn, hid, a, "Rioja d'Essai", [{}, {}, {}], country="Espagne ")
    item(conn, hid, a, "Ribera d'Essai", [{}], country="espagne")
    data = stats.cellar_stats(conn, a, None, "12m", None, TODAY)
    assert data["countries"] == [{"name": "Espagne", "count": 4}, {"name": "France", "count": 3}]
    assert data["no_country"] == 2


def test_cellar_gifts(conn, stocked):
    hid, p, ids = stocked
    # Une bouteille offerte : comptée en cave et dans les entrées, pas dans le total payé ni les prix.
    cellar.add_bottles(conn, ids["bubbles"], p["Alix"], [{"gift": True, "gift_from": "Paul", "price": 50, "purchased_on": "2026-12-03"}])
    data = stats.cellar_stats(conn, p["Alix"], None, "12m", None, TODAY)
    assert (data["bottles"], data["paid"], data["priced"], data["gifts"]) == (5, 170, 3, 1)
    assert data["prices"]["max"] == 95 and data["prices"]["bands"] == [0, 0, 1, 1, 1]
    by_key = {c["key"]: c for c in data["timeline"]["columns"]}
    assert by_key["2026-12"]["bought"] == 1
    assert (data["timeline"]["bought"], data["timeline"]["gifts"]) == (7, 1)
    # Sur 3 mois, le cadeau reste une entrée ; sans cadeau dans la période, zéro.
    assert stats.cellar_stats(conn, p["Alix"], None, "3m", None, TODAY)["timeline"]["gifts"] == 1
    assert stats.cellar_stats(conn, p["Alix"], None, "3m", "whisky", TODAY)["timeline"]["gifts"] == 0


def test_cellar_periods_and_types(conn, stocked):
    hid, p, ids = stocked
    short = stats.cellar_stats(conn, p["Alix"], None, "3m", None, TODAY)
    assert [c["key"] for c in short["timeline"]["columns"]] == ["2026-10", "2026-11", "2026-12"]
    assert short["out"]["total"] == 2 and short["timeline"]["bought"] == 2
    everything = stats.cellar_stats(conn, p["Alix"], None, "all", None, TODAY)
    assert everything["timeline"]["unit"] == "year"
    assert [c["key"] for c in everything["timeline"]["columns"]] == ["2022", "2023", "2024", "2025", "2026"]
    assert everything["out"] == {"total": 3, "drunk": 2, "gifted": 0, "broken": 1}
    whisky = stats.cellar_stats(conn, p["Alix"], hid, "12m", "whisky", TODAY)
    assert whisky["type"] == "whisky" and whisky["bottles"] == 1 and whisky["groups"] == [{"group": "spirits", "count": 1}]
    assert whisky["windows"] == {"ending": 0, "ready": 0, "early": 0, "past": 0} and whisky["window_unknown"] == 0
    with pytest.raises(StatsError):
        stats.cellar_stats(conn, p["Alix"], None, "5y", None, TODAY)
    with pytest.raises(StatsError):
        stats.cellar_stats(conn, p["Alix"], None, "12m", "cider", TODAY)


def test_cellar_access_and_hidden_types(conn, stocked):
    hid, p, ids = stocked
    # Basile ne voit que les vins : ni le whisky, ni sa note.
    basile = stats.cellar_stats(conn, p["Basile"], None, "12m", None, TODAY)
    assert basile["types"] == ["wine"] and basile["bottles"] == 3 and basile["ratings"] == 2
    with pytest.raises(StatsError):
        stats.cellar_stats(conn, p["Basile"], None, "12m", "whisky", TODAY)
    # Capucine n'a accès à aucune cave.
    assert stats.cellar_stats(conn, p["Capucine"], None, "12m", None, TODAY)["household"] is None
    with pytest.raises(cellar.CellarError):
        stats.cellar_stats(conn, p["Capucine"], hid, "12m", None, TODAY)
    # Types masqués par la personne : retirés des statistiques.
    cellar.update_settings(conn, p["Alix"], hidden_types=["whisky"])
    alix = stats.cellar_stats(conn, p["Alix"], None, "12m", None, TODAY)
    assert alix["types"] == ["wine"] and alix["bottles"] == 3


def test_cellar_empty(conn, home):
    hid, p = home
    data = stats.cellar_stats(conn, p["Alix"], None, "all", None, TODAY)
    assert data["bottles"] == 0 and data["types"] == [] and data["rating"] is None
    assert data["prices"] == {"mean": None, "median": None, "max": None, "dearest": None, "bands": [0, 0, 0, 0, 0]}
    assert data["vintages"] == [] and len(data["timeline"]["columns"]) == 5


# --- Recettes


def recipe(conn, uid, title, created="2026-01-15", category="main", source="", minutes=None, tags=()):
    rid = conn.execute(
        "INSERT INTO recipes (title, category, source, prep_minutes, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (title, category, source, minutes, uid, f"{created}T10:00:00Z"),
    ).lastrowid
    for tag in tags:
        conn.execute("INSERT INTO recipe_tags (recipe_id, tag) VALUES (?, ?)", (rid, tag))
    return rid


@pytest.fixture
def library(conn):
    a, b = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    ids = {
        "crepes": recipe(conn, a, "Crêpes d'essai", "2025-03-01", "dessert", minutes=20, tags=("Rapide", "Enfants")),
        "tart": recipe(conn, a, "Tarte d'essai", "2026-10-01", "main", "https://www.site-essai.example/tarte", 70, ("Four",)),
        "soup": recipe(conn, b, "Soupe d'essai", "2026-11-01", "starter", "Carnet de mamie", 150, ("rapide",)),
        "stew": recipe(conn, a, "Daube d'essai", "2024-01-01", None, minutes=200),
        "cake": recipe(conn, b, "Gâteau d'essai", "2026-12-04", "dessert"),
    }
    conn.execute("INSERT INTO recipe_provenance (recipe_id, field, source, method, confidence) VALUES (?, 'title', 'x', 'page', 'high')", (ids["tart"],))
    conn.execute("INSERT INTO recipe_provenance (recipe_id, field, source, method, confidence) VALUES (?, 'title', 'x', 'text', 'medium')", (ids["soup"],))
    for day in ("2026-11-02", "2026-11-20", "2026-12-01"):
        recipes.add_cooked(conn, a, ids["crepes"], day)
    recipes.add_cooked(conn, a, ids["tart"], "2026-10-12")
    recipes.add_cooked(conn, a, ids["stew"], "2026-01-12")
    recipes.add_cooked(conn, b, ids["soup"], "2026-11-05")
    recipes.add_cooked(conn, b, ids["crepes"], "2025-06-01")
    recipes.update_personal(conn, a, ids["crepes"], {"favorite": True, "rating": 4.5})
    recipes.update_personal(conn, a, ids["stew"], {"favorite": True, "rating": 3})
    recipes.update_personal(conn, a, ids["cake"], {"favorite": True})
    recipes.update_personal(conn, b, ids["soup"], {"favorite": True, "rating": 5})
    return a, b, ids


def test_recipes_for_me(conn, library):
    a, b, ids = library
    data = stats.recipe_stats(conn, a, "me", "12m", TODAY)
    assert (data["recipes"], data["added"]) == (5, 1)
    assert (data["cooked"], data["cooked_recipes"]) == (5, 3)
    assert (data["favorites"], data["favorites_never"]) == (3, 1)
    assert (data["rating"], data["rated"]) == (3.8, 2)
    columns = {c["key"]: c["cooked"] for c in data["timeline"]["columns"]}
    assert columns["2026-11"] == 2 and columns["2026-01"] == 1 and len(columns) == 12
    assert [(r["id"], r["count"]) for r in data["most_cooked"]] == [(ids["crepes"], 3), (ids["stew"], 1), (ids["tart"], 1)]
    assert data["most_cooked"][0]["last_cooked"] == "2026-12-01"
    # Favorites pas cuisinées depuis plus de 6 mois : la daube (janvier), puis le gâteau (jamais).
    assert [r["id"] for r in data["forgotten"]] == [ids["stew"], ids["cake"]]
    assert data["forgotten"][1]["last_cooked"] is None and data["forgotten"][1]["created_at"] == "2026-12-04"


def test_recipes_for_family_and_library(conn, library):
    a, b, ids = library
    data = stats.recipe_stats(conn, b, "family", "all", TODAY)
    assert data["added"] == 5 and data["cooked"] == 7 and data["favorites"] == 4
    assert data["timeline"]["unit"] == "year" and [c["key"] for c in data["timeline"]["columns"]][-2:] == ["2025", "2026"]
    assert data["categories"][0] == {"category": "dessert", "count": 2}
    assert {c["category"] for c in data["categories"]} == {"dessert", "main", "starter", "other"}
    assert data["tags"][0] == {"tag": "Rapide", "count": 2}
    assert data["origins"] == {"site": 1, "hand": 3, "paste": 1, "scan": 0}
    assert data["sites"] == [{"site": "site-essai.example", "count": 1}]
    assert data["times"] == [1, 0, 1, 2] and data["no_time"] == 1
    short = stats.recipe_stats(conn, b, "me", "3m", TODAY)
    assert short["cooked"] == 1 and short["added"] == 2 and [c["key"] for c in short["timeline"]["columns"]] == ["2026-10", "2026-11", "2026-12"]
    with pytest.raises(StatsError):
        stats.recipe_stats(conn, a, "everyone", "12m", TODAY)


# --- API


def test_api_routes_and_modules(logged_client, settings):
    c = logged_client
    hid = c.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    c.post("/api/cellar/items", json={"household_id": hid, "type": "wine", "name": "Clos des Essais", "details": {"color": "red"}, "bottles": [{"price": 10}]})
    data = c.get("/api/stats/cellar", params={"period": "3m", "day": "2026-12-08"}).json()
    assert data["bottles"] == 1 and data["period"] == "3m" and data["household"]["id"] == hid
    assert c.get("/api/stats/cellar", params={"period": "2y"}).status_code == 422
    assert c.get("/api/stats/cellar", params={"type": "cider"}).json()["detail"]["code"] == "type_invalid"
    assert c.get("/api/stats/cellar", params={"household": 999}).status_code == 404
    assert c.get("/api/stats/recipes", params={"scope": "family"}).json()["recipes"] == 0
    assert c.get("/api/stats/recipes", params={"scope": "all"}).status_code == 422
    # Un module retiré par l'admin : sa route de statistiques est refusée, l'autre reste.
    db = connect(settings.db_path)
    user_id = db.execute("SELECT id FROM users").fetchone()["id"]
    db.execute("UPDATE users SET is_admin = 0 WHERE id = ?", (user_id,))
    users.set_allowed(db, user_id, "cellar", False)
    db.close()
    assert c.get("/api/stats/cellar").json()["detail"]["code"] == "module_forbidden"
    assert c.get("/api/stats/recipes").status_code == 200
