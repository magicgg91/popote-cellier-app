"""Recettes ↔ cave : vin et spiritueux des recettes cherchés dans la cave. Données inventées."""

from datetime import date

import pytest

from app import cellar, households, planning_shopping, recipe_cellar, recipes, stock, stock_recipe, users
from app.cellar import CellarError
from app.db import connect, migrate
from tests.conftest import add_user

TODAY = date(2026, 12, 11)


def item(type_, name, producer="", subtype="", color=None, drink_from=None):
    return {"type": type_, "name": name, "producer": producer, "subtype": subtype, "color": color, "drink_from": drink_from}


def test_wine_and_spirit_words():
    key = recipe_cellar.key_of
    assert recipe_cellar.wine_colors(key("vin blanc sec")) == ("white",)
    assert recipe_cellar.wine_colors(key("Vin rosé")) == ("rose",)
    assert recipe_cellar.wine_colors(key("crémant d'Alsace")) == ("sparkling",)
    assert recipe_cellar.wine_colors(key("vin")) == ("red", "white", "rose", None)
    # « Vinaigre de vin » n'est pas du vin ; « gingembre » n'est pas du gin.
    assert recipe_cellar.wine_colors(key("vinaigre de vin")) is None
    assert recipe_cellar.spirit_type(key("gingembre")) is None
    assert recipe_cellar.spirit_type(key("rhum ambré")) == "rum"
    assert recipe_cellar.spirit_type(key("Bourbon")) == "whisky"


def test_item_matches():
    key = recipe_cellar.key_of
    gin = item("gin", "Gin des Côtes")
    assert recipe_cellar.item_matches(gin, key("gin")) and not recipe_cellar.item_matches(gin, key("rhum"))
    calva = item("other_spirit", "Pays d'Auge", subtype="Calvados")
    assert recipe_cellar.item_matches(calva, key("calvados")) and not recipe_cellar.item_matches(calva, key("cognac"))
    triple = item("other_spirit", "Liqueur d'orange", producer="Cointreau", subtype="Triple sec")
    assert recipe_cellar.item_matches(triple, key("Cointreau")) and recipe_cellar.item_matches(triple, key("triple sec"))
    lillet = item("other_spirit", "Lillet", subtype="Apéritif")
    assert recipe_cellar.item_matches(lillet, key("Lillet blanc"))
    white = item("wine", "Clos des Ardoises", color="white")
    assert recipe_cellar.item_matches(white, key("vin blanc sec")) and not recipe_cellar.item_matches(white, key("vin rouge"))
    assert recipe_cellar.item_matches(white, key("vin")) and not recipe_cellar.item_matches(white, key("champagne"))


@pytest.fixture
def home(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    hid = households.create(conn, alix, "Chez nous")
    households.request_join(conn, hid, basile)
    households.accept(conn, hid, alix, basile, {"stock": "write", "cellar": "none"})
    bar = cellar.add_place(conn, hid, alix, {"room": "Salon", "name": "Bar", "kind": "shelf"})
    cave = cellar.add_place(conn, hid, alix, {"room": "Cave", "name": "Casier A", "kind": "shelf"})

    def bottle_item(data, bottles):
        return cellar.create_item(conn, alix, hid, data, bottles, {})

    def bottles_of(item_id):
        return [r["id"] for r in conn.execute("SELECT id FROM cellar_bottles WHERE item_id = ? ORDER BY id", (item_id,))]

    ids = {
        "gin": bottle_item({"type": "gin", "name": "Gin des Côtes"}, [{"place_id": bar, "price": 30}]),
        "whisky": bottle_item({"type": "whisky", "name": "Highland 12 ans"}, [{"place_id": bar}]),
        "moulin": bottle_item({"type": "wine", "name": "Cuvée du Moulin", "details": {"color": "red"}}, [{"place_id": cave, "price": 28}]),
        "larzac": bottle_item({"type": "wine", "name": "Terrasses du Larzac", "details": {"color": "red"}}, [{"place_id": cave, "price": 9}]),
        "garde": bottle_item({"type": "wine", "name": "Vieilles Vignes", "details": {"color": "red", "drink_from": 2030}}, [{"place_id": cave, "price": 5}]),
        "blanc": bottle_item({"type": "wine", "name": "Clos des Ardoises", "details": {"color": "white"}}, [{"place_id": cave, "price": 12}]),
        "bu": bottle_item({"type": "rum", "name": "Ambré bu"}, []),
    }
    whisky_bottle = bottles_of(ids["whisky"])[0]
    cellar.open_bottle(conn, whisky_bottle, alix, TODAY)
    cellar.set_level(conn, whisky_bottle, alix, 1)
    moulin_bottle = bottles_of(ids["moulin"])[0]
    cellar.open_bottle(conn, moulin_bottle, alix, TODAY)
    product = lambda name, unit="", lots=(): stock.create_product(conn, alix, hid, {"name": name, "unit": unit}, list(lots))
    ids["tonic"] = product("Tonic", "cl", [{"quantity": 100}])
    ids["sucre"] = product("Morceau de sucre", "", [{"quantity": 20}])

    def recipe(title, category, servings, ingredients):
        return recipes.save_recipe(conn, alix, {"title": title, "category": category, "servings": servings, "ingredients": ingredients})

    ids["gin_tonic"] = recipe("Gin tonic", "drink", 1, [
        {"quantity": 5, "unit": "cl", "name": "gin"}, {"quantity": 15, "unit": "cl", "name": "tonic"},
    ])
    ids["old"] = recipe("Old fashioned", "drink", 1, [
        {"quantity": 5, "unit": "cl", "name": "whisky"}, {"quantity": 1, "unit": "", "name": "morceau de sucre"},
        {"quantity": 2, "unit": "dash", "name": "angostura"},
    ])
    ids["boeuf"] = recipe("Bœuf au vin rouge", "main", 6, [
        {"quantity": 1.2, "unit": "kg", "name": "bœuf"}, {"quantity": 75, "unit": "cl", "name": "vin rouge"},
    ])
    ids["risotto"] = recipe("Risotto", "main", 4, [{"quantity": 15, "unit": "cl", "name": "vin blanc sec"}])
    ids["punch"] = recipe("Ti' punch", "drink", 1, [{"quantity": 4, "unit": "cl", "name": "rhum"}])
    return conn, hid, alix, basile, ids, {"bar": bar, "cave": cave, "whisky": whisky_bottle, "moulin": moulin_bottle}


def items_of(view):
    return {i["name"]: i for i in view["items"]}


def test_check_finds_bottles(home):
    conn, hid, alix, _, ids, places = home
    view = stock_recipe.check(conn, alix, ids["gin_tonic"], None, None, TODAY)
    assert view["cellar"] == {"access": "write"} and view["recipe"]["category"] == "drink"
    found = items_of(view)
    assert found["tonic"]["status"] == "ok"
    gin = found["gin"]
    assert gin["status"] == "cellar" and gin["cellar"]["item"]["id"] == ids["gin"]
    # Bouteille fermée, une part seulement : « Ouvrir » proposé.
    assert gin["cellar"]["action"] == "open" and gin["cellar"]["bottle"]["place"] == "Salon › Bar"
    old = items_of(stock_recipe.check(conn, alix, ids["old"], None, None, TODAY))
    # Déjà entamée, au quart : presque vide, « Niveau » proposé.
    assert old["whisky"]["cellar"]["low"] and old["whisky"]["cellar"]["action"] == "level"
    assert old["angostura"]["status"] == "missing" and old["morceau de sucre"]["status"] == "ok"


def test_bottle_order_and_whole_bottle(home):
    conn, _, alix, _, ids, places = home
    boeuf = items_of(stock_recipe.check(conn, alix, ids["boeuf"], None, None, TODAY))["vin rouge"]["cellar"]
    # L'entamée d'abord, même plus chère ; 75 cl : la bouteille entière, « Sortir » proposé.
    assert boeuf["item"]["id"] == ids["moulin"] and boeuf["whole"] and boeuf["action"] == "out"
    options = recipe_cellar.options(conn, alix, home[1], "vin rouge", 75, "cl", TODAY)
    groups = {k: [e["item"]["id"] for e in v] for k, v in options["groups"].items()}
    # En cave : la moins chère d'abord ; la bouteille de garde en dernier, à part.
    assert groups == {"opened": [ids["moulin"]], "cellar": [ids["larzac"]], "keep": [ids["garde"]]}
    assert options["link"] == "auto"
    everything = recipe_cellar.options(conn, alix, home[1], "vin rouge", None, "", TODAY, everything=True)
    assert ids["gin"] in [e["item"]["id"] for g in everything["groups"].values() for e in g]
    # Sans l'entamée, la moins chère qui n'est pas à garder.
    cellar.take_out(conn, places["moulin"], alix, "drunk", TODAY)
    boeuf = items_of(stock_recipe.check(conn, alix, ids["boeuf"], None, None, TODAY))["vin rouge"]["cellar"]
    assert boeuf["item"]["id"] == ids["larzac"]


def test_links(home):
    conn, hid, alix, _, ids, _ = home
    # Un produit du stock en stock l'emporte sur la cave.
    wine = stock.create_product(conn, alix, hid, {"name": "Vin blanc sec", "unit": "cl"}, [{"quantity": 50}])
    risotto = items_of(stock_recipe.check(conn, alix, ids["risotto"], None, None, TODAY))["vin blanc sec"]
    assert risotto["status"] == "ok" and risotto["product"]["id"] == wine
    # Bouteille retenue : elle l'emporte et remplace le produit retenu.
    stock_recipe.remember(conn, alix, hid, "vin blanc sec", wine)
    recipe_cellar.remember(conn, alix, hid, "Vin blanc sec", ids["blanc"])
    assert conn.execute("SELECT count(*) FROM stock_ingredient_links").fetchone()[0] == 0
    risotto = items_of(stock_recipe.check(conn, alix, ids["risotto"], None, None, TODAY))["vin blanc sec"]
    assert risotto["status"] == "cellar" and risotto["cellar"]["remembered"] and risotto["cellar"]["item"]["id"] == ids["blanc"]
    assert recipe_cellar.options(conn, alix, hid, "vin blanc sec", None, "", TODAY)["item_id"] == ids["blanc"]
    # Un produit retenu ensuite efface la bouteille retenue.
    stock_recipe.remember(conn, alix, hid, "vin blanc sec", wine)
    assert items_of(stock_recipe.check(conn, alix, ids["risotto"], None, None, TODAY))["vin blanc sec"]["product"]["id"] == wine
    # « Pas dans la cave » : le gin n'est plus cherché dans la cave.
    recipe_cellar.remember(conn, alix, hid, "gin", None)
    assert items_of(stock_recipe.check(conn, alix, ids["gin_tonic"], None, None, TODAY))["gin"]["status"] == "missing"
    assert recipe_cellar.options(conn, alix, hid, "gin", None, "", TODAY)["link"] == "none"
    recipe_cellar.forget(conn, alix, hid, "gin")
    assert items_of(stock_recipe.check(conn, alix, ids["gin_tonic"], None, None, TODAY))["gin"]["status"] == "cellar"
    # Fiche retenue sans bouteille : elle manque.
    recipe_cellar.remember(conn, alix, hid, "rhum", ids["bu"])
    punch = items_of(stock_recipe.check(conn, alix, ids["punch"], None, None, TODAY))["rhum"]
    assert punch["status"] == "missing" and punch["cellar"]["item"]["name"] == "Ambré bu" and punch["cellar"]["bottle"] is None
    # Fiche d'un autre foyer : refusée.
    other = households.create(conn, alix, "Ailleurs")
    with pytest.raises(CellarError):
        recipe_cellar.remember(conn, alix, other, "gin", ids["gin"])


def test_cellar_only_when_seen(home):
    conn, hid, alix, basile, ids, _ = home
    # Sans accès à la cave du foyer : rien n'est cherché dans la cave.
    view = stock_recipe.check(conn, basile, ids["gin_tonic"], hid, None, TODAY)
    assert view["cellar"] is None and items_of(view)["gin"]["status"] == "missing"
    with pytest.raises(CellarError):
        recipe_cellar.remember(conn, basile, hid, "gin", ids["gin"])
    # Module Cave désactivé par la personne : pareil.
    users.set_module(conn, alix, "cellar", False)
    assert stock_recipe.check(conn, alix, ids["gin_tonic"], hid, None, TODAY)["cellar"] is None
    # Demandé explicitement (porte MCP) : la cave compte.
    assert stock_recipe.check(conn, alix, ids["gin_tonic"], hid, None, TODAY, True)["cellar"] is not None


def test_cellar_limited_to_places(home):
    conn, hid, alix, basile, ids, places = home
    households.update_member(conn, hid, alix, basile, {"stock": "read", "cellar": "read", "cellar_places": [places["cave"]]})
    found = items_of(stock_recipe.check(conn, basile, ids["gin_tonic"], hid, None, TODAY))
    # Le gin est au bar, que Basile ne voit pas.
    assert found["gin"]["status"] == "missing"
    assert items_of(stock_recipe.check(conn, basile, ids["boeuf"], hid, None, TODAY))["vin rouge"]["status"] == "cellar"


def test_suggestions_count_the_cellar(home):
    conn, _, alix, _, ids, _ = home
    found = stock_recipe.suggest(conn, alix, None, TODAY)
    ready = {r["title"]: r for r in found["ready"]}
    assert ready["Gin tonic"]["bottles"] == ["Gin des Côtes"]
    almost = {r["title"]: r for r in found["almost"]}
    assert almost["Old fashioned"]["missing"] == ["angostura"]


def test_bottle_uses(home):
    conn, _, alix, _, ids, places = home
    gin = recipe_cellar.uses(conn, alix, ids["gin"], TODAY)
    # Spiritueux : les boissons seulement.
    assert gin["kind"] == "drinks" and [r["title"] for r in gin["recipes"]] == ["Gin tonic"]
    assert gin["recipes"][0]["missing"] == [] and gin["recipes"][0]["ingredient"]["name"] == "gin"
    # Vin : les plats seulement, avec la quantité.
    larzac = recipe_cellar.uses(conn, alix, ids["larzac"], TODAY)
    assert larzac["kind"] == "dishes" and [r["title"] for r in larzac["recipes"]] == ["Bœuf au vin rouge"]
    assert larzac["recipes"][0]["whole"] and larzac["recipes"][0]["missing"] == ["bœuf"]
    # Fiche sans bouteille : elle manque à la recette.
    assert recipe_cellar.uses(conn, alix, ids["bu"], TODAY)["recipes"][0]["missing"] == ["rhum"]
    # « Pas dans la cave » pour cet ingrédient : la recette n'apparaît plus.
    recipe_cellar.remember(conn, alix, home[1], "gin", None)
    assert recipe_cellar.uses(conn, alix, ids["gin"], TODAY)["recipes"] == []


def test_week_shopping_skips_the_cellar(home):
    conn, hid, alix, _, ids, _ = home
    monday = date(2026, 12, 14)
    from app import planning

    planning.add(conn, alix, hid, "2026-12-15", "dinner", ids["boeuf"])
    result = planning_shopping.shopping(conn, alix, hid, monday, TODAY)
    assert [c["name"] for c in result["cellar"]] == ["vin rouge"] and result["cellar"][0]["bottle"] == "Cuvée du Moulin"
    assert "vin rouge" not in [i["name"] for i in result["items"]]
    # Sans le module Stock : la liste brute, la cave toujours à part.
    users.set_module(conn, alix, "stock", False)
    raw = planning_shopping.shopping(conn, alix, hid, monday, TODAY)
    assert raw["stock"] is False and [c["name"] for c in raw["cellar"]] == ["vin rouge"]
    assert [i["name"] for i in raw["items"]] == ["bœuf"]


def test_api(logged_client):
    c = logged_client
    hid = c.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    place = c.post("/api/cellar/places", json={"household_id": hid, "room": "Salon", "name": "Bar", "kind": "shelf"}).json()["id"]
    gin = c.post("/api/cellar/items", json={"household_id": hid, "type": "gin", "name": "Gin d'essai", "bottles": [{"place_id": place}]}).json()
    recipe = c.post("/api/recipes", json={"title": "Gin tonic", "category": "drink", "servings": 1,
                                          "ingredients": [{"quantity": 5, "unit": "cl", "name": "gin"}]}).json()
    view = c.get(f"/api/stock/recipe/{recipe['id']}", params={"day": "2026-12-11"}).json()
    assert view["items"][0]["status"] == "cellar" and view["items"][0]["cellar"]["action"] == "open"
    options = c.get("/api/cellar/ingredient", params={"household": hid, "name": "gin", "quantity": 5, "unit": "cl"}).json()
    assert options["groups"]["cellar"][0]["item"]["id"] == gin["id"]
    assert c.put("/api/cellar/links", json={"household_id": hid, "ingredient": "gin"}).status_code == 204
    assert c.get(f"/api/stock/recipe/{recipe['id']}").json()["items"][0]["status"] == "missing"
    assert c.delete("/api/cellar/links", params={"household": hid, "ingredient": "gin"}).status_code == 204
    uses = c.get(f"/api/cellar/items/{gin['id']}/uses").json()
    assert uses["kind"] == "drinks" and uses["recipes"][0]["title"] == "Gin tonic"
    assert c.get("/api/cellar/items/999/uses").status_code == 404
