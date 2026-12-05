"""Accords recette ↔ vin par familles de plat. Recettes et bouteilles inventées."""

from datetime import date

import pytest

from app import cellar, households, pairing, recipes
from app.db import connect, migrate
from tests.conftest import add_user

TODAY = date(2026, 12, 5)


def ing(*names):
    return [{"name": n} for n in names]


def test_families_in_text_french_and_english():
    assert pairing.families_in("Magret de canard, cassoulet, fromages affinés.") == ["poultry", "charcuterie", "cheese"]
    assert pairing.families_in("Pairs well with grilled lamb and aged cheeses") == ["red_meat", "cheese"]
    # « Fruits de mer » n'est pas un dessert ; « pâte brisée » n'est pas un pâté.
    assert pairing.families_in("Huîtres et fruits de mer") == ["seafood"]
    assert pairing.families_in("pâte brisée") == []


def test_deduce_recipe():
    tart = pairing.deduce_recipe("Tarte aux poireaux", "main", ["semaine"], ["poireaux", "pâte brisée", "gruyère râpé", "lardons", "crème"])
    assert tart == ["charcuterie", "cheese", "savory_tart", "vegetables"]
    # Dessert : seulement le sucré, même avec un fromage frais dans les ingrédients.
    assert pairing.deduce_recipe("Gâteau au chocolat", "dessert", [], ["chocolat noir", "mascarpone", "œufs"]) == ["dessert", "chocolate"]
    assert pairing.deduce_recipe("Tarte aux pommes", "dessert", [], ["pommes"]) == ["dessert"]
    assert pairing.deduce_recipe("Citronnade", "drink", [], ["citron"]) == []


def test_wine_families_from_text_then_color():
    assert pairing.wine_families({"color": "red", "pairing_note": "Gibier, fromages."}) == (["game", "cheese"], "text")
    assert pairing.wine_families({"color": "white", "pairings": ["Huîtres"]}) == (["seafood"], "text")
    families, by = pairing.wine_families({"color": "white"})
    assert by == "color" and set(families) == {"fish", "seafood", "poultry"}
    assert pairing.wine_families({}) == ([], None)


@pytest.fixture
def home(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile = add_user(conn, "alix", "Alix"), add_user(conn, "basile", "Basile")
    hid = households.create(conn, alix, "Chez nous")
    place = cellar.add_place(conn, hid, alix, {"room": "Cave", "name": "Casier A", "kind": "shelf"})

    def wine(name, details, bottles=1, **extra):
        return cellar.create_item(
            conn, alix, hid, {"type": "wine", "name": name, "details": details, **extra}, [{"place_id": place}] * bottles, {},
        )

    ids = {
        "chenin": wine("Clos des Ardoises", {"color": "white", "pairing_note": "Quiches, tartes salées, fromages de chèvre."}),
        "rose": wine("Rosé d'été", {"color": "rose", "drink_until": 2026}),
        "cahors": wine("Vieilles Vignes", {"color": "red", "pairing_note": "Magret de canard, cassoulet, fromages affinés."}),
        "empty": wine("Bouteille bue", {"color": "white", "pairing_note": "Quiche"}, bottles=0),
        "whisky": cellar.create_item(conn, alix, hid, {"type": "whisky", "name": "Highland", "details": {}}, [{"place_id": place}], {}),
    }
    tart = recipes.save_recipe(conn, alix, {"title": "Tarte aux poireaux", "category": "main", "servings": 6, "ingredients": ing("poireaux", "lardons", "gruyère râpé")})
    duck = recipes.save_recipe(conn, alix, {"title": "Magret au miel", "category": "main", "servings": 4, "ingredients": ing("magrets de canard", "miel")})
    cake = recipes.save_recipe(conn, alix, {"title": "Gâteau au yaourt", "category": "dessert", "servings": 6, "ingredients": ing("yaourt", "sucre")})
    return conn, hid, alix, basile, ids, {"tart": tart, "duck": duck, "cake": cake}


def test_wines_for_recipe(home):
    conn, _, alix, _, ids, r = home
    found = pairing.wines_for_recipe(conn, alix, r["tart"], TODAY, 3)
    assert found["source"] == "deduced" and "savory_tart" in found["families"]
    # Accords écrits d'abord, puis la couleur ; jamais une fiche sans bouteille ni un spiritueux.
    assert [i["id"] for i in found["items"]] == [ids["chenin"], ids["cahors"], ids["rose"]]
    first = found["items"][0]
    assert first["by"] == "text" and first["reasons"] == ["cheese", "savory_tart"] and first["where"] == ["Cave › Casier A"]
    assert found["items"][2]["by"] == "color" and found["items"][2]["window"] == "ending"
    assert pairing.wines_for_recipe(conn, alix, r["tart"], TODAY, 1)["total"] == 3
    # Un dessert ne trouve rien dans cette cave.
    assert pairing.wines_for_recipe(conn, alix, r["cake"], TODAY, 3)["items"] == []


def test_manual_families(home):
    conn, _, alix, _, ids, r = home
    chosen = pairing.set_recipe_families(conn, alix, r["tart"], ["vegetables"])
    assert chosen["families"] == ["vegetables"] and chosen["source"] == "manual" and "savory_tart" in chosen["deduced"]
    assert [i["id"] for i in pairing.wines_for_recipe(conn, alix, r["tart"], TODAY, 5)["items"]] == [ids["rose"]]
    with pytest.raises(pairing.PairingError):
        pairing.set_recipe_families(conn, alix, r["tart"], ["dragon"])
    assert pairing.set_recipe_families(conn, alix, r["tart"], None)["source"] == "deduced"
    assert pairing.set_recipe_families(conn, alix, r["tart"], [])["families"] == []


def test_recipes_for_wine(home):
    conn, _, alix, _, ids, r = home
    found = pairing.recipes_for_wine(conn, alix, ids["cahors"], TODAY, 5)
    assert found["by"] == "text" and [x["id"] for x in found["recipes"]] == [r["tart"], r["duck"]]
    # La tarte partage deux familles (charcuterie, fromage), le magret une seule.
    assert [x["reasons"] for x in found["recipes"]] == [["charcuterie", "cheese"], ["poultry"]]
    assert pairing.recipes_for_wine(conn, alix, ids["whisky"], TODAY, 5)["recipes"] == []


def test_no_cellar_access_sees_nothing(home):
    conn, hid, alix, basile, _, r = home
    # Basile n'est dans aucun foyer : pas de cave, pas de bouteille proposée.
    assert pairing.wines_for_recipe(conn, basile, r["tart"], TODAY, 3)["items"] == []


def test_api(logged_client):
    c = logged_client
    hid = c.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    c.post("/api/cellar/items", json={"household_id": hid, "type": "wine", "name": "Clos des Essais", "details": {"color": "white", "pairing_note": "Quiche"}, "bottles": [{}]})
    rid = c.post("/api/recipes", json={"title": "Quiche lorraine", "category": "main", "servings": 4, "ingredients": [{"name": "lardons"}]}).json()["id"]
    families = c.get(f"/api/recipes/{rid}/families").json()
    assert families["families"] == ["charcuterie", "savory_tart"] and families["all"] == list(pairing.FAMILIES)
    wines = c.get(f"/api/cellar/pairing/recipe/{rid}").json()
    assert [w["name"] for w in wines["items"]] == ["Clos des Essais"]
    item_id = wines["items"][0]["id"]
    assert [x["title"] for x in c.get(f"/api/cellar/items/{item_id}/recipes").json()["recipes"]] == ["Quiche lorraine"]
    assert c.put(f"/api/recipes/{rid}/families", json={"families": ["fish"]}).json()["source"] == "manual"
    assert c.get(f"/api/cellar/pairing/recipe/{rid}").json()["items"] == []
    assert c.put(f"/api/recipes/{rid}/families", json={"families": ["dragon"]}).status_code == 422
    assert c.put(f"/api/recipes/{rid}/families", json={}).json()["source"] == "deduced"
    assert c.get("/api/recipes/999/families").status_code == 404
