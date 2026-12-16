"""Cave : accès par type et par emplacement, fiches, bouteilles, cases, avis, dégustations,
fenêtres de dégustation, recherche, export. Données inventées."""

from datetime import date
from pathlib import Path

import pytest

from app import cellar, households
from app.cellar import CellarError
from app.db import connect, migrate
from tests.conftest import add_user

TODAY = date(2026, 12, 5)


@pytest.fixture
def conn(tmp_path):
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    return conn


@pytest.fixture
def home(conn):
    """Un foyer : Alix propriétaire, Basile en lecture, Capucine sans accès à la cave, Dorian dehors."""
    people = {name: add_user(conn, name.lower(), name) for name in ("Alix", "Basile", "Capucine", "Dorian")}
    hid = households.create(conn, people["Alix"], "Chez nous")
    for name, level in (("Basile", "read"), ("Capucine", "none")):
        households.request_join(conn, hid, people[name])
        households.accept(conn, hid, people["Alix"], people[name], {"stock": "read", "cellar": level})
    return hid, people


def code(action):
    with pytest.raises(CellarError) as error:
        action()
    return error.value.code


def grid(conn, hid, uid, name="Casier A", rows=4, cols=6, room="Cave"):
    return cellar.add_place(conn, hid, uid, {"room": room, "name": name, "kind": "grid", "rows": rows, "cols": cols})


def wine(conn, hid, uid, name="Clos des Essais", bottles=(), **fields):
    data = {"type": "wine", "name": name, **fields}
    return cellar.create_item(conn, uid, hid, data, list(bottles))


def test_access_by_level(conn, home):
    hid, p = home
    item = wine(conn, hid, p["Alix"])
    assert cellar.item(conn, item, p["Basile"], TODAY)["household"]["access"] == "read"
    assert code(lambda: wine(conn, hid, p["Basile"])) == "read_only"
    assert code(lambda: cellar.item(conn, item, p["Capucine"], TODAY)) == "not_found"
    assert code(lambda: cellar.item(conn, item, p["Dorian"], TODAY)) == "not_found"
    assert cellar.overview(conn, p["Capucine"], None, TODAY)["household"] is None
    # Un avis est personnel : la lecture suffit.
    cellar.set_review(conn, item, p["Basile"], 4.5, "Très bon")
    assert cellar.item(conn, item, p["Alix"], TODAY)["reviews"][0]["rating"] == 4.5


def test_item_details_by_type(conn, home):
    hid, p = home
    item = wine(conn, hid, p["Alix"], vintage=2019, producer="Domaine Inventé", details={
        "appellation": "Côtes Imaginaires", "color": "red", "grapes": "Syrah, Grenache, syrah",
        "drink_from": 2024, "drink_until": 2030,
    })
    found = cellar.item(conn, item, p["Alix"], TODAY)
    assert found["details"]["grapes"] == ["Syrah", "Grenache"]
    assert found["vintage"] == 2019 and found["color"] == "red"
    # Les détails d'un autre type sont refusés, comme une fenêtre à l'envers.
    assert code(lambda: wine(conn, hid, p["Alix"], details={"cask": "Sherry"})) == "details_invalid"
    assert code(lambda: wine(conn, hid, p["Alix"], details={"drink_from": 2030, "drink_until": 2025})) == "window_invalid"
    assert code(lambda: wine(conn, hid, p["Alix"], details={"color": "blue"})) == "color_invalid"
    assert code(lambda: wine(conn, hid, p["Alix"], vintage=1700)) == "vintage_invalid"
    assert code(lambda: wine(conn, hid, p["Alix"], name="  ")) == "name_invalid"
    whisky = cellar.create_item(conn, p["Alix"], hid, {"type": "whisky", "name": "Tourbe Fictive", "abv": 46, "details": {"age": 12, "cask": "Bourbon"}}, [])
    assert cellar.item(conn, whisky, p["Alix"], TODAY)["age"] == 12
    # Le sous-type ne sert qu'aux autres spiritueux.
    other = cellar.create_item(conn, p["Alix"], hid, {"type": "other_spirit", "subtype": "Calvados", "name": "Pomme d'Essai"}, [])
    assert cellar.item(conn, other, p["Alix"], TODAY)["subtype"] == "Calvados"


def test_bottles_and_slots(conn, home):
    hid, p = home
    place = grid(conn, hid, p["Alix"], rows=2, cols=3)
    item = wine(conn, hid, p["Alix"], bottles=[
        {"place_id": place, "slot_row": 1, "slot_col": 1, "volume_ml": 750, "price": 18.5},
        {"place_id": place, "slot_row": 1, "slot_col": 2},
    ])
    assert cellar.item(conn, item, p["Alix"], TODAY)["count"] == 2
    # Contenances des bouteilles en cave, la non précisée en dernier.
    sizes = wine(conn, hid, p["Alix"], bottles=[{"volume_ml": 1500}, {"volume_ml": 750}, {}, {"volume_ml": 750}])
    assert cellar.item(conn, sizes, p["Alix"], TODAY)["volumes"] == [
        {"volume_ml": 750, "count": 2}, {"volume_ml": 1500, "count": 1}, {"volume_ml": None, "count": 1}]
    # Case prise, hors de la grille, ou en double dans le même envoi.
    assert code(lambda: cellar.add_bottles(conn, item, p["Alix"], [{"place_id": place, "slot_row": 1, "slot_col": 1}])) == "slot_taken"
    assert code(lambda: cellar.add_bottles(conn, item, p["Alix"], [{"place_id": place, "slot_row": 3, "slot_col": 1}])) == "slot_invalid"
    two = [{"place_id": place, "slot_row": 2, "slot_col": 1}] * 2
    assert code(lambda: cellar.add_bottles(conn, item, p["Alix"], two)) == "slot_taken"
    shelf = cellar.add_place(conn, hid, p["Alix"], {"room": "Cuisine", "name": "Étagère", "kind": "shelf"})
    assert code(lambda: cellar.add_bottles(conn, item, p["Alix"], [{"place_id": shelf, "slot_row": 1, "slot_col": 1}])) == "slot_invalid"
    # Déplacer : choisir une autre case ; échanger deux bouteilles.
    first, second = [b["id"] for b in cellar.item(conn, item, p["Alix"], TODAY)["bottles"]]
    cellar.update_bottle(conn, first, p["Alix"], {"place_id": place, "slot_row": 2, "slot_col": 3})
    assert code(lambda: cellar.update_bottle(conn, first, p["Alix"], {"place_id": place, "slot_row": 1, "slot_col": 2})) == "slot_taken"
    cellar.swap_bottles(conn, first, second, p["Alix"])
    cells = {(b["slot_row"], b["slot_col"]): b["id"] for b in cellar.place(conn, place, p["Alix"])["bottles"]}
    assert cells == {(1, 2): first, (2, 3): second}


def test_place_lists_what_the_cellar_list_shows(conn, home):
    """La page d'un emplacement montre les mêmes lignes que la cave : région, photo, garde, entamée."""
    hid, p = home
    shelf = cellar.add_place(conn, hid, p["Alix"], {"room": "Salon", "name": "Vitrine", "kind": "shelf"})
    item = wine(conn, hid, p["Alix"], region="Loire", subtype="", details={"color": "white", "drink_from": 2024, "drink_until": 2030},
                bottles=[{"place_id": shelf}, {"place_id": shelf}])
    bottle = cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]["id"]
    cellar.open_bottle(conn, bottle, p["Alix"], TODAY)
    rows = cellar.place(conn, shelf, p["Alix"], TODAY)["bottles"]
    assert {(b["region"], b["window"], b["photo_id"]) for b in rows} == {("Loire", "ready", None)}
    assert sorted((b["status"], b["opened_on"]) for b in rows) == [("cellar", None), ("opened", TODAY.isoformat())]


def test_gift_bottles(conn, home):
    hid, p = home
    item = wine(conn, hid, p["Alix"], bottles=[
        # Offerte : le prix et le lieu d'achat envoyés sont ignorés, la date est celle de la réception.
        {"gift": True, "gift_from": "  Paul et Marie ", "price": 30, "purchased_at": "Cave Martin", "purchased_on": "2026-12-03"},
        {"price": 9, "purchased_at": "Cave Martin"},
    ])
    gift, bought = cellar.item(conn, item, p["Alix"], TODAY)["bottles"]
    assert (gift["gift"], gift["gift_from"], gift["price"], gift["purchased_at"], gift["purchased_on"]) == (True, "Paul et Marie", None, "", "2026-12-03")
    assert (bought["gift"], bought["gift_from"], bought["price"]) == (False, "", 9)
    # « Offerte par » seulement pour un cadeau ; 120 caractères au plus.
    assert code(lambda: cellar.add_bottles(conn, item, p["Alix"], [{"gift": True, "gift_from": "x" * 121}])) == "gift_from_invalid"
    cellar.add_bottles(conn, item, p["Alix"], [{"gift_from": "Paul"}])
    assert cellar.item(conn, item, p["Alix"], TODAY)["bottles"][-1]["gift_from"] == ""
    # Une bouteille déjà en cave change de provenance, dans les deux sens.
    cellar.update_bottle(conn, bought["id"], p["Alix"], {"gift": True, "gift_from": "Léa", "purchased_on": "2026-11-20"})
    cellar.update_bottle(conn, gift["id"], p["Alix"], {"price": 12.5, "purchased_at": "Salon des vins", "purchased_on": "2026-12-03"})
    after = {b["id"]: b for b in cellar.item(conn, item, p["Alix"], TODAY)["bottles"]}
    assert (after[bought["id"]]["gift"], after[bought["id"]]["gift_from"], after[bought["id"]]["price"]) == (True, "Léa", None)
    assert (after[gift["id"]]["gift"], after[gift["id"]]["price"], after[gift["id"]]["purchased_at"]) == (False, 12.5, "Salon des vins")
    # La lecture seule ne change rien.
    assert code(lambda: cellar.update_bottle(conn, gift["id"], p["Basile"], {"gift": True})) == "read_only"


def test_take_out_with_tasting(conn, home):
    hid, p = home
    place = grid(conn, hid, p["Alix"])
    item = wine(conn, hid, p["Alix"], bottles=[{"place_id": place, "slot_row": 1, "slot_col": 1}, {"place_id": place}])
    bottle = cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]["id"]
    cellar.take_out(conn, bottle, p["Alix"], "drunk", TODAY, {"rating": 4, "comment": "Avec le rôti", "guests": ["Élise", "Fanny"]})
    found = cellar.item(conn, item, p["Alix"], TODAY)
    assert found["count"] == 1 and found["out"] == 1
    assert found["tastings"][0]["guests"] == ["Élise", "Fanny"] and found["tastings"][0]["bottle_id"] == bottle
    # La case est libérée.
    cellar.add_bottles(conn, item, p["Alix"], [{"place_id": place, "slot_row": 1, "slot_col": 1}])
    assert code(lambda: cellar.take_out(conn, bottle, p["Alix"], "drunk", TODAY)) == "status_invalid"
    assert code(lambda: cellar.take_out(conn, found["bottles"][1]["id"], p["Alix"], "lost", TODAY)) == "status_invalid"
    assert code(lambda: cellar.take_out(conn, found["bottles"][1]["id"], p["Basile"], "drunk", TODAY)) == "read_only"
    # Annuler la sortie : la bouteille revient, sans case.
    cellar.restore(conn, bottle, p["Alix"])
    assert next(b for b in cellar.item(conn, item, p["Alix"], TODAY)["bottles"] if b["id"] == bottle)["slot_row"] is None
    # Une bouteille entamée reste en cave.
    cellar.open_bottle(conn, bottle, p["Alix"], TODAY)
    assert cellar.item(conn, item, p["Alix"], TODAY)["opened"] == 1


def test_spirit_details(conn, home):
    hid, p = home
    details = {
        "category": "single_malt", "bottler": "independent", "age": 12, "cask": "Xérès (finition)", "peat": "light",
        "non_chill_filtered": True, "natural_color": True, "limited_edition": False,
        "nose": "Fumée douce, pomme", "palate": "", "finish": "Longue", "description": "Un malt inventé.\n\nProfil : doux.",
    }
    whisky = cellar.create_item(conn, p["Alix"], hid, {"type": "whisky", "name": "Highland d'Essai", "abv": 46, "details": details}, [])
    found = cellar.item(conn, whisky, p["Alix"], TODAY)
    # Les cases non cochées et les textes vides ne sont pas gardés.
    assert found["details"] == {k: v for k, v in details.items() if v not in ("", False)}
    assert found["category"] == "single_malt"
    rum = cellar.create_item(conn, p["Alix"], hid, {"type": "rum", "name": "Canne d'Essai", "region": "Martinique", "details": {"category": "agricole", "sugar": "0"}}, [])
    assert cellar.item(conn, rum, p["Alix"], TODAY)["details"] == {"category": "agricole", "sugar": 0}
    # Une catégorie d'un autre type, un embouteilleur ou une tourbe inconnus sont refusés.
    spirit = lambda kind, d: cellar.create_item(conn, p["Alix"], hid, {"type": kind, "name": "X", "details": d}, [])
    assert code(lambda: spirit("rum", {"category": "single_malt"})) == "category_invalid"
    assert code(lambda: spirit("gin", {"category": "blend"})) == "category_invalid"
    assert code(lambda: spirit("whisky", {"bottler": "maison"})) == "details_invalid"
    assert code(lambda: spirit("whisky", {"peat": "very"})) == "details_invalid"
    assert code(lambda: spirit("whisky", {"natural_color": "oui"})) == "details_invalid"
    assert code(lambda: spirit("rum", {"sugar": 900})) == "sugar_invalid"
    assert code(lambda: spirit("whisky", {"nose": "x" * 1001})) == "details_invalid"
    # Le style d'un gin reste libre ; les botaniques sont une liste.
    gin = spirit("gin", {"style": "london_dry", "botanicals": "Genièvre, algue, citron"})
    assert cellar.item(conn, gin, p["Alix"], TODAY)["details"]["botanicals"] == ["Genièvre", "algue", "citron"]


def test_matches_ignore_common_words(conn, home):
    hid, p = home
    highland = cellar.create_item(conn, p["Alix"], hid, {"type": "whisky", "name": "Highland 12 ans", "producer": "Distillerie de Glenmorvan"}, [{}])
    # « ans » ou « distillerie » ne suffisent pas ; un mot du nom, si.
    assert cellar.matches(conn, hid, p["Alix"], "whisky", "Port Charlotte 10 ans", "Distillerie Bruichladdich", None) == []
    assert [m["id"] for m in cellar.matches(conn, hid, p["Alix"], "whisky", "Highland 15 ans", "", None)] == [highland]


def test_opened_level(conn, home):
    hid, p = home
    item = cellar.create_item(conn, p["Alix"], hid, {"type": "whisky", "name": "Niveau d'Essai"}, [{}, {}])
    first, second = [b["id"] for b in cellar.item(conn, item, p["Alix"], TODAY)["bottles"]]
    # Pleine par défaut : la liste montre la première bouteille, pleine.
    assert cellar.overview(conn, p["Alix"], hid, TODAY)["items"][0]["gauge"] == {"bottle_id": first, "level": 4, "opened": False}
    # Un niveau sous « pleine » entame la bouteille ce jour-là.
    cellar.set_level(conn, first, p["Alix"], 2, date(2026, 10, 3))
    found = cellar.item(conn, item, p["Alix"], TODAY)
    assert (found["bottles"][0]["status"], found["bottles"][0]["level"], found["bottles"][0]["opened_on"]) == ("opened", 2, "2026-10-03")
    summary = cellar.overview(conn, p["Alix"], hid, TODAY)["items"][0]
    assert summary["opened"] == 1 and summary["open_bottles"] == [{"opened_on": "2026-10-03", "level": 2}]
    assert summary["gauge"] == {"bottle_id": first, "level": 2, "opened": True}
    # Changer le niveau garde la date d'entame.
    cellar.set_level(conn, first, p["Alix"], 1, TODAY)
    assert cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]["opened_on"] == "2026-10-03"
    for bad in (5, True, None, 0):
        assert code(lambda: cellar.set_level(conn, first, p["Alix"], bad)) == "level_invalid"
    assert code(lambda: cellar.set_level(conn, first, p["Basile"], 3)) == "read_only"
    # « Pleine » referme la bouteille : l'entame est annulée.
    cellar.set_level(conn, first, p["Alix"], 4)
    back = cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]
    assert (back["status"], back["level"], back["opened_on"]) == ("cellar", None, None)
    # « Entamer » sans niveau : ¾ ; « Pas entamée finalement » efface aussi le niveau.
    cellar.open_bottle(conn, first, p["Alix"], TODAY)
    assert cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]["level"] == 3
    cellar.restore(conn, first, p["Alix"])
    assert cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]["level"] is None
    # Bouteille sortie : plus de niveau à régler ; « Bouteille terminée » la sort comme bue.
    cellar.open_bottle(conn, second, p["Alix"], TODAY)
    cellar.take_out(conn, second, p["Alix"], "drunk", TODAY)
    assert code(lambda: cellar.set_level(conn, second, p["Alix"], 2)) == "status_invalid"
    found = cellar.item(conn, item, p["Alix"], TODAY)
    assert found["count"] == 1 and found["opened"] == 0 and found["tastings"] == []
    assert cellar.export(conn, p["Alix"], False)[0]["items"][0]["bottles"][0]["level"] is None


def test_opened_without_level_becomes_three_quarters(tmp_path):
    """Migration 0037 : une bouteille déjà entamée sans niveau passe à ¾."""
    from app.db import connect, migrate
    conn = connect(tmp_path / "m.sqlite3")
    migrate(conn)
    user = add_user(conn, "alix", "Alix")
    hid = households.create(conn, user, "Chez nous")
    item = cellar.create_item(conn, user, hid, {"type": "rum", "name": "Rhum d'essai"}, [{}, {}])
    first, second = [b["id"] for b in cellar.item(conn, item, user, TODAY)["bottles"]]
    conn.execute("UPDATE cellar_bottles SET status = 'opened', opened_on = '2026-01-01', level = NULL WHERE id = ?", (first,))
    sql = (Path(__file__).resolve().parent.parent / "app" / "migrations" / "0037_opened_level.sql").read_text()
    conn.executescript(sql)
    levels = {b["id"]: b["level"] for b in cellar.item(conn, item, user, TODAY)["bottles"]}
    assert levels == {first: 3, second: None}


def test_tastings_are_personal(conn, home):
    hid, p = home
    item = wine(conn, hid, p["Alix"])
    tasting = cellar.add_tasting(conn, item, p["Basile"], {"tasted_on": "2026-11-20", "rating": 3.5}, TODAY)
    assert code(lambda: cellar.update_tasting(conn, tasting, p["Alix"], {"rating": 1}, TODAY)) == "read_only"
    cellar.update_tasting(conn, tasting, p["Basile"], {"tasted_on": "2026-11-21", "rating": 4, "comment": "Mieux"}, TODAY)
    assert cellar.item(conn, item, p["Alix"], TODAY)["tastings"][0]["comment"] == "Mieux"
    assert code(lambda: cellar.add_tasting(conn, item, p["Basile"], {"tasted_on": "2027-01-01"}, TODAY)) == "date_invalid"
    assert code(lambda: cellar.add_tasting(conn, item, p["Basile"], {"rating": 4.2}, TODAY)) == "rating_invalid"
    assert cellar.recent_tastings(conn, p["Alix"], 5)["items"][0]["item_name"] == "Clos des Essais"
    cellar.delete_tasting(conn, tasting, p["Basile"])
    assert cellar.item(conn, item, p["Alix"], TODAY)["tastings"] == []


def test_review_cleared(conn, home):
    hid, p = home
    item = wine(conn, hid, p["Alix"])
    cellar.set_review(conn, item, p["Alix"], 4, "")
    cellar.set_review(conn, item, p["Basile"], 3, "")
    out = cellar.item(conn, item, p["Alix"], TODAY)
    assert out["rating"] == 3.5 and out["rating_count"] == 2
    cellar.set_review(conn, item, p["Alix"], 0, "")
    assert cellar.item(conn, item, p["Alix"], TODAY)["rating_count"] == 1
    assert [r["name"] for r in cellar.item(conn, item, p["Alix"], TODAY)["reviews"]] == ["Basile"]


def test_window(conn, home):
    hid, p = home
    place = grid(conn, hid, p["Alix"])
    bottle = [{"place_id": place}]
    past = wine(conn, hid, p["Alix"], "Trop Tard", bottle, details={"drink_from": 2015, "drink_until": 2024})
    ending = wine(conn, hid, p["Alix"], "Fin Proche", bottle, details={"drink_until": 2027})
    ready = wine(conn, hid, p["Alix"], "À Point", bottle, details={"drink_from": 2025, "drink_until": 2032})
    early = wine(conn, hid, p["Alix"], "Patience", bottle, details={"drink_from": 2029})
    wine(conn, hid, p["Alix"], "Sans Fenêtre", bottle)
    windows = {i["name"]: i["window"] for i in cellar.overview(conn, p["Alix"], None, TODAY)["items"]}
    assert windows == {"Trop Tard": "past", "Fin Proche": "ending", "À Point": "ready", "Patience": "early", "Sans Fenêtre": None}
    assert [i["id"] for i in cellar.now(conn, p["Alix"], TODAY, 10)["items"]] == [past, ending, ready]
    # Alerte réglée à 0 mois : la fin proche redevient « à point » ; un type masqué disparaît de la tuile.
    cellar.update_settings(conn, p["Alix"], alert_months=0, hidden_types=["wine"])
    assert cellar.now(conn, p["Alix"], TODAY, 10)["items"] == []
    cellar.update_settings(conn, p["Alix"], hidden_types=[])
    assert {i["id"]: i["window"] for i in cellar.now(conn, p["Alix"], TODAY, 10)["items"]}[ending] == "ready"
    assert early not in [i["id"] for i in cellar.now(conn, p["Alix"], TODAY, 10)["items"]]
    # Plus aucune bouteille en cave : la fiche quitte la tuile.
    gone = cellar.item(conn, past, p["Alix"], TODAY)["bottles"][0]["id"]
    cellar.take_out(conn, gone, p["Alix"], "drunk", TODAY)
    assert past not in [i["id"] for i in cellar.now(conn, p["Alix"], TODAY, 10)["items"]]


def test_limited_access_by_type_and_place(conn, home):
    hid, p = home
    salon = grid(conn, hid, p["Alix"], "Bar", 2, 2, room="Salon")
    cave = grid(conn, hid, p["Alix"], "Casier A")
    whisky_salon = cellar.create_item(conn, p["Alix"], hid, {"type": "whisky", "name": "Malt d'Essai"}, [{"place_id": salon, "slot_row": 1, "slot_col": 1}])
    whisky_cave = cellar.create_item(conn, p["Alix"], hid, {"type": "whisky", "name": "Malt Caché"}, [{"place_id": cave}])
    wine_salon = wine(conn, hid, p["Alix"], bottles=[{"place_id": salon, "slot_row": 1, "slot_col": 2}])
    # Capucine : les whiskys du bar du salon, en écriture.
    households.update_member(conn, hid, p["Alix"], p["Capucine"], {"stock": "read", "cellar": "write", "cellar_types": ["whisky"], "cellar_places": [salon]})
    view = cellar.overview(conn, p["Capucine"], None, TODAY)
    assert [i["id"] for i in view["items"]] == [whisky_salon]
    assert [pl["id"] for pl in view["places"]] == [salon]
    assert code(lambda: cellar.item(conn, whisky_cave, p["Capucine"], TODAY)) == "not_found"
    assert code(lambda: cellar.item(conn, wine_salon, p["Capucine"], TODAY)) == "not_found"
    # La grille du salon montre la case du vin comme prise, sans rien en dire.
    cells = cellar.place(conn, salon, p["Capucine"])["bottles"]
    assert {(c["slot_row"], c["slot_col"]): c["hidden"] for c in cells} == {(1, 1): False, (1, 2): True}
    # Elle range dans le salon seulement, et ne gère pas les emplacements.
    assert code(lambda: cellar.add_bottles(conn, whisky_salon, p["Capucine"], [{"place_id": cave}])) == "place_invalid"
    cellar.add_bottles(conn, whisky_salon, p["Capucine"], [{"place_id": salon, "slot_row": 2, "slot_col": 2}])
    assert code(lambda: cellar.create_item(conn, p["Capucine"], hid, {"type": "whisky", "name": "Sans place"}, [])) == "place_required"
    assert code(lambda: cellar.create_item(conn, p["Capucine"], hid, {"type": "rum", "name": "Rhum"}, [{"place_id": salon}])) == "type_invalid"
    assert code(lambda: cellar.add_place(conn, hid, p["Capucine"], {"room": "Salon", "name": "Bis", "kind": "box"})) == "read_only"
    assert code(lambda: cellar.place(conn, cave, p["Capucine"])) == "not_found"
    assert cellar.places(conn, hid, p["Capucine"])["manage"] is False


def test_places(conn, home):
    hid, p = home
    place = grid(conn, hid, p["Alix"], rows=3, cols=3)
    assert code(lambda: grid(conn, hid, p["Alix"])) == "name_taken"
    assert code(lambda: cellar.add_place(conn, hid, p["Alix"], {"room": "Cave", "name": "B", "kind": "grid", "rows": 0, "cols": 3})) == "grid_invalid"
    assert code(lambda: cellar.add_place(conn, hid, p["Basile"], {"room": "Cave", "name": "B", "kind": "box"})) == "read_only"
    item = wine(conn, hid, p["Alix"], bottles=[{"place_id": place, "slot_row": 3, "slot_col": 3}])
    # Rétrécir la grille sous une bouteille est refusé ; l'agrandir, non.
    assert code(lambda: cellar.update_place(conn, place, p["Alix"], {"room": "Cave", "name": "Casier A", "kind": "grid", "rows": 2, "cols": 3})) == "slots_used"
    cellar.update_place(conn, place, p["Alix"], {"room": "Cave", "name": "Casier A", "kind": "grid", "rows": 5, "cols": 5})
    # Supprimer l'emplacement : la bouteille reste, sans emplacement.
    cellar.delete_place(conn, place, p["Alix"])
    bottle = cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]
    assert bottle["place_id"] is None and bottle["slot_row"] is None
    assert cellar.places(conn, hid, p["Alix"])["places"] == []


def test_provenance_dropped_on_edit(conn, home):
    hid, p = home
    origin = {
        "name": {"source": "label", "method": "read", "confidence": "high", "reader": "ollama"},
        "drink_until": {"source": "label", "method": "deduced", "confidence": "low", "reader": "ollama"},
    }
    item = cellar.create_item(conn, p["Alix"], hid, {"type": "wine", "name": "Lu Sur l'Étiquette", "details": {"drink_until": 2030}}, [], origin)
    assert set(cellar.provenance(conn, item)) == {"name", "drink_until"}
    cellar.update_item(conn, item, p["Alix"], {"name": "Lu Sur l'Étiquette", "details": {"drink_until": 2031}})
    assert set(cellar.provenance(conn, item)) == {"name"}
    assert code(lambda: cellar.create_item(conn, p["Alix"], hid, {"type": "wine", "name": "X"}, [], {"name": {"source": "web", "confidence": "high"}})) == "origin_invalid"


def test_search_and_barcode(conn, home):
    hid, p = home
    place = grid(conn, hid, p["Alix"])
    item = wine(conn, hid, p["Alix"], "Château Imaginaire", [{"place_id": place, "barcode": "3012345678901"}], vintage=2018, details={"appellation": "Pessac Fictif"})
    assert cellar.search(conn, p["Alix"], "imaginaire", TODAY, 5)["items"][0]["where"] == ["Cave › Casier A"]
    assert cellar.search(conn, p["Alix"], "pessac 2018", TODAY, 5)["total"] == 1
    assert cellar.search(conn, p["Alix"], "pessac 2019", TODAY, 5)["total"] == 0
    assert cellar.find_by_barcode(conn, hid, p["Alix"], "3012345678901") == item
    assert cellar.find_by_barcode(conn, hid, p["Alix"], "3012345678902") is None
    assert cellar.matches(conn, hid, p["Alix"], "wine", "Chateau Imaginaire", "", 2018)[0]["id"] == item
    cellar.update_settings(conn, p["Alix"], hidden_types=["wine"])
    assert cellar.search(conn, p["Alix"], "imaginaire", TODAY, 5)["total"] == 0


def test_delete_item_and_export(conn, home):
    hid, p = home
    item = wine(conn, hid, p["Alix"], bottles=[{"price": 12}])
    cellar.set_review(conn, item, p["Basile"], 5, "Superbe")
    exported = cellar.export(conn, p["Basile"], family=False)
    assert exported[0]["items"][0]["reviews"][0]["rating"] == 5
    assert cellar.export(conn, p["Capucine"], family=False) == []
    assert code(lambda: cellar.delete_item(conn, item, p["Basile"])) == "read_only"
    cellar.delete_item(conn, item, p["Alix"])
    assert cellar.export(conn, p["Alix"], family=True) == []


def test_settings(conn, home):
    _, p = home
    assert cellar.settings(conn, p["Alix"]) == {"hidden_types": [], "alert_months": 12, "table_columns": cellar.DEFAULT_COLUMNS}
    assert code(lambda: cellar.update_settings(conn, p["Alix"], hidden_types=["cider"])) == "type_invalid"
    assert code(lambda: cellar.update_settings(conn, p["Alix"], alert_months=99)) == "alert_months_invalid"
    result = cellar.update_settings(conn, p["Alix"], ["gin", "rum"], 6)
    assert (result["hidden_types"], result["alert_months"]) == (["rum", "gin"], 6)


def test_table_columns(conn, home):
    _, p = home
    defaults = cellar.settings(conn, p["Alix"])["table_columns"]
    assert defaults["wine"] == ["country", "region", "producer", "abv", "window"]
    assert defaults["whisky"] == ["country", "region", "producer", "abv"]
    # Ordre fixe, quel que soit l'ordre donné ; seuls les types donnés changent.
    chosen = cellar.update_settings(conn, p["Alix"], columns={"wine": ["window", "places", "vintage", "rating"]})["table_columns"]
    assert chosen["wine"] == ["vintage", "rating", "places", "window"]
    assert chosen["whisky"] == defaults["whisky"]
    chosen = cellar.update_settings(conn, p["Alix"], columns={"whisky": ["age", "category"], "gin": []})["table_columns"]
    assert chosen["wine"] == ["vintage", "rating", "places", "window"]
    assert (chosen["whisky"], chosen["gin"]) == (["category", "age"], [])
    # La garde et le millésime ne valent que pour les vins ; l'âge, pas pour le vin.
    assert code(lambda: cellar.update_settings(conn, p["Alix"], columns={"rum": ["window"]})) == "column_invalid"
    assert code(lambda: cellar.update_settings(conn, p["Alix"], columns={"wine": ["age"]})) == "column_invalid"
    assert code(lambda: cellar.update_settings(conn, p["Alix"], columns={"cider": ["country"]})) == "type_invalid"
    assert code(lambda: cellar.update_settings(conn, p["Alix"], columns={"wine": ["price"]})) == "column_invalid"
    # Chacun son choix ; la liste de la cave le donne aussi.
    assert cellar.settings(conn, p["Dorian"])["table_columns"] == cellar.DEFAULT_COLUMNS


def test_place_limit_must_be_in_the_household(conn, home):
    hid, p = home
    other = households.create(conn, p["Dorian"], "Ailleurs")
    elsewhere = grid(conn, other, p["Dorian"])
    mine = grid(conn, hid, p["Alix"])
    with pytest.raises(households.HouseholdError):
        households.update_member(conn, hid, p["Alix"], p["Basile"], {"stock": "read", "cellar": "read", "cellar_places": [elsewhere]})
    households.update_member(conn, hid, p["Alix"], p["Basile"], {"stock": "read", "cellar": "read", "cellar_places": [mine]})
    assert households.access(conn, hid, p["Basile"])["cellar_places"] == [mine]
    assert households.detail(conn, hid, p["Alix"])["cellar_places"] == [{"id": mine, "room": "Cave", "name": "Casier A"}]
    # L'emplacement supprimé disparaît de la limite, qui reste une limite (rien n'est visible).
    cellar.delete_place(conn, mine, p["Alix"])
    assert households.access(conn, hid, p["Basile"])["cellar_places"] == []


def test_rebuy(conn, home):
    """« À racheter » : marque commune au foyer, posée à la main ou à la sortie, enlevée à la
    main ou quand une bouteille revient en cave."""
    hid, p = home
    item = wine(conn, hid, p["Alix"], producer="Domaine Inventé", bottles=[
        {"purchased_at": "Cave des Essais", "purchased_on": "2025-03-01"},
        {"purchased_at": "Foire aux vins", "purchased_on": "2026-09-10"},
    ])
    found = cellar.item(conn, item, p["Alix"], TODAY)
    assert found["rebuy_at"] is None and found["bought_at"] == "Foire aux vins"
    first, second = (b["id"] for b in found["bottles"])
    # Lecture seule : pas de marque.
    assert code(lambda: cellar.set_rebuy(conn, item, p["Basile"], True)) == "read_only"
    # À la main, visible de tout le foyer.
    cellar.set_rebuy(conn, item, p["Alix"], True)
    assert cellar.item(conn, item, p["Basile"], TODAY)["rebuy_at"]
    tile = cellar.rebuy(conn, p["Basile"], TODAY, 3)
    assert tile["total"] == 1 and tile["items"][0]["bought_at"] == "Foire aux vins" and tile["items"][0]["count"] == 2
    cellar.set_rebuy(conn, item, p["Alix"], False)
    assert cellar.rebuy(conn, p["Alix"], TODAY, 3)["total"] == 0
    # Sortie : rien sans la case cochée, la marque avec.
    cellar.take_out(conn, first, p["Alix"], "drunk", TODAY)
    assert cellar.item(conn, item, p["Alix"], TODAY)["rebuy_at"] is None
    cellar.take_out(conn, second, p["Alix"], "drunk", TODAY, rebuy=True)
    gone = cellar.item(conn, item, p["Alix"], TODAY)
    assert gone["rebuy_at"] and gone["count"] == 0
    # Le lieu d'achat reste connu, même toutes les bouteilles sorties.
    assert gone["bought_at"] == "Foire aux vins"
    # Une bouteille remise en cave enlève la marque…
    cellar.restore(conn, second, p["Alix"])
    assert cellar.item(conn, item, p["Alix"], TODAY)["rebuy_at"] is None
    # … comme des bouteilles ajoutées.
    cellar.take_out(conn, second, p["Alix"], "drunk", TODAY, rebuy=True)
    cellar.add_bottles(conn, item, p["Alix"], [{}])
    assert cellar.item(conn, item, p["Alix"], TODAY)["rebuy_at"] is None
    # Un vin sans lieu d'achat : la tuile donne un lieu vide (le producteur s'affiche alors).
    other = wine(conn, hid, p["Alix"], name="Cuvée Sans Lieu", producer="Ferme d'Essai", bottles=[{}])
    cellar.set_rebuy(conn, other, p["Alix"], True)
    cellar.set_rebuy(conn, item, p["Alix"], True)
    tile = cellar.rebuy(conn, p["Alix"], TODAY, 1)
    assert tile["total"] == 2 and len(tile["items"]) == 1
    assert {i["bought_at"] for i in cellar.rebuy(conn, p["Alix"], TODAY, 6)["items"]} == {"", "Foire aux vins"}
    # Types masqués par la personne : hors de la tuile ; le foyer garde la marque.
    cellar.update_settings(conn, p["Alix"], hidden_types=["wine"])
    assert cellar.rebuy(conn, p["Alix"], TODAY, 6)["total"] == 0
    assert cellar.export(conn, p["Alix"], False)[0]["items"][0]["rebuy_at"]


def test_restore_puts_back_as_it_was(conn, home):
    """« Annuler » juste après une sortie : la bouteille reprend sa case si elle est libre,
    et revient entamée, avec son niveau, si elle l'était."""
    hid, p = home
    place = grid(conn, hid, p["Alix"], rows=2, cols=2)
    item = wine(conn, hid, p["Alix"], bottles=[{"place_id": place, "slot_row": 1, "slot_col": 2}, {"place_id": place, "slot_row": 2, "slot_col": 2}])
    first, second = (b["id"] for b in cellar.item(conn, item, p["Alix"], TODAY)["bottles"])
    cellar.take_out(conn, first, p["Alix"], "drunk", TODAY)
    cellar.restore(conn, first, p["Alix"], 1, 2)
    back = cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]
    assert (back["status"], back["slot_row"], back["slot_col"]) == ("cellar", 1, 2)
    # Entamée avec son niveau : elle revient entamée.
    cellar.set_level(conn, second, p["Alix"], 1, TODAY)
    cellar.take_out(conn, second, p["Alix"], "drunk", TODAY)
    # Sa case a été reprise entre-temps : elle revient sans case.
    cellar.add_bottles(conn, item, p["Alix"], [{"place_id": place, "slot_row": 2, "slot_col": 2}])
    cellar.restore(conn, second, p["Alix"], 2, 2)
    back = next(b for b in cellar.item(conn, item, p["Alix"], TODAY)["bottles"] if b["id"] == second)
    assert (back["status"], back["level"], back["slot_row"]) == ("opened", 1, None)
    # Une case hors de la grille est ignorée.
    cellar.take_out(conn, first, p["Alix"], "drunk", TODAY)
    cellar.restore(conn, first, p["Alix"], 9, 9)
    assert cellar.item(conn, item, p["Alix"], TODAY)["bottles"][0]["slot_row"] is None


def test_beer(conn, home):
    """Bière : style et IBU, pas de millésime ni de niveau, date limite par bouteille."""
    hid, p = home
    item = cellar.create_item(conn, p["Alix"], hid, {
        "type": "beer", "name": "Triple d'essai", "producer": "Brasserie Inventée", "vintage": 2025, "abv": 8.5,
        "details": {"style": "Tripel", "ibu": 32, "serving_temp": "6-8 °C"},
    }, [{"volume_ml": 330, "best_before": "2026-12-20"}, {"volume_ml": 330, "best_before": "2027-06-01"}])
    found = cellar.item(conn, item, p["Alix"], TODAY)
    assert (found["vintage"], found["style"], found["ibu"]) == (None, "Tripel", 32)
    assert [b["best_before"] for b in found["bottles"]] == ["2026-12-20", "2027-06-01"]
    # La date la plus proche, à moins de 30 jours : à boire bientôt.
    assert (found["best_before"], found["window"]) == ("2026-12-20", "ending")
    assert [i["id"] for i in cellar.now(conn, p["Alix"], TODAY, 10)["items"]] == [item]
    assert cellar.item(conn, item, p["Alix"], date(2026, 12, 21))["window"] == "past"
    first, second = (b["id"] for b in found["bottles"])
    # Une bière ne s'entame pas : elle sort, bue.
    assert code(lambda: cellar.open_bottle(conn, first, p["Alix"], TODAY)) == "status_invalid"
    assert code(lambda: cellar.set_level(conn, first, p["Alix"], 2)) == "status_invalid"
    cellar.take_out(conn, first, p["Alix"], "drunk", TODAY)
    left = cellar.item(conn, item, p["Alix"], TODAY)
    assert (left["count"], left["best_before"], left["window"]) == (1, "2027-06-01", None)
    cellar.update_bottle(conn, second, p["Alix"], {"volume_ml": 330, "best_before": "2026-12-01"})
    assert cellar.item(conn, item, p["Alix"], TODAY)["window"] == "past"
    # Détails d'un autre type refusés ; IBU et date contrôlés.
    assert code(lambda: cellar.create_item(conn, p["Alix"], hid, {"type": "beer", "name": "X", "details": {"age": 3}}, [])) == "details_invalid"
    assert code(lambda: cellar.create_item(conn, p["Alix"], hid, {"type": "beer", "name": "X", "details": {"ibu": 900}}, [])) == "ibu_invalid"
    assert code(lambda: cellar.add_bottles(conn, item, p["Alix"], [{"best_before": "bientôt"}])) == "best_before_invalid"
    # Colonnes propres à la bière.
    assert cellar.DEFAULT_COLUMNS["beer"] == ["country", "producer", "beer_color", "style", "abv", "best_before"]
    assert code(lambda: cellar.update_settings(conn, p["Alix"], columns={"wine": ["ibu"]})) == "column_invalid"
    # Export : la date limite suit la bouteille.
    exported = next(i for i in cellar.export(conn, p["Alix"], family=False)[0]["items"] if i["id"] == item)
    assert {b["best_before"] for b in exported["bottles"]} == {"2026-12-20", "2026-12-01"}


def test_beer_migration_keeps_everything(tmp_path):
    """Migration 0043 : les tables reconstruites gardent fiches, accès et types masqués."""
    from app import db

    conn = connect(tmp_path / "m.sqlite3")
    # Toutes les migrations jusqu'à 0042 (dossier à part), des données, puis 0043.
    older = tmp_path / "older"
    older.mkdir()
    for version, file in db.list_migrations():
        if version < 43:
            (older / file.name).write_text(file.read_text(encoding="utf-8"), encoding="utf-8")
    migrate(conn, older)
    user = add_user(conn, "alix", "Alix")
    guest = add_user(conn, "basile", "Basile")
    hid = households.create(conn, user, "Chez nous")
    households.request_join(conn, hid, guest)
    households.accept(conn, hid, user, guest, {"stock": "read", "cellar": "read", "cellar_types": ["rum"]})
    conn.execute("INSERT INTO cellar_hidden_types (user_id, type) VALUES (?, 'gin')", (user,))
    conn.execute("INSERT INTO cellar_items (household_id, type, name, rebuy_at) VALUES (?, 'rum', 'Rhum d''essai', '2026-01-01T00:00:00Z')", (hid,))
    item = conn.execute("SELECT id FROM cellar_items").fetchone()[0]
    conn.execute("INSERT INTO cellar_bottles (item_id) VALUES (?)", (item,))
    assert 43 in migrate(conn)
    assert conn.execute("SELECT type, name, rebuy_at FROM cellar_items").fetchone()[:] == ("rum", "Rhum d'essai", "2026-01-01T00:00:00Z")
    assert conn.execute("SELECT COUNT(*) FROM cellar_bottles WHERE item_id = ?", (item,)).fetchone()[0] == 1
    assert conn.execute("SELECT type FROM household_cellar_types").fetchall()[0][0] == "rum"
    assert conn.execute("SELECT type FROM cellar_hidden_types").fetchone()[0] == "gin"
    # La suppression d'une fiche emporte toujours ses bouteilles (clés étrangères intactes).
    conn.execute("DELETE FROM cellar_items WHERE id = ?", (item,))
    assert conn.execute("SELECT COUNT(*) FROM cellar_bottles").fetchone()[0] == 0
    conn.execute("INSERT INTO cellar_items (household_id, type, name) VALUES (?, 'beer', 'Bière')", (hid,))
