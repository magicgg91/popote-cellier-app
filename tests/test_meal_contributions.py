"""Repas partagés, qui apporte quoi : ce qu'il faut, compteurs jamais bloquants, apports des
hôtes, des comptes invités et des invités sans compte (lien personnel), archivage. Données inventées."""

from datetime import date, timedelta

import pytest

from app import households, meals, public_links, recipes
from app.db import connect, migrate
from app.meals import MealError
from tests.conftest import add_user
from tests.test_meals import invitation, new_meal

SATURDAY = date(2026, 12, 19)
TODAY = date(2026, 12, 11)


@pytest.fixture
def party(tmp_path, monkeypatch):
    # Dates fixes : « aujourd'hui » est figé, sinon le repas passe en archive avec le calendrier.
    monkeypatch.setattr(meals, "today", lambda: TODAY)
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile, chloe = (add_user(conn, n, n.title()) for n in ("alix", "basile", "chloe"))
    home = households.create(conn, alix, "Maison")
    households.request_join(conn, home, basile)
    households.accept(conn, home, alix, basile, {"stock": "none", "cellar": "none"})
    meal = meals.create(conn, alix, home, {"title": "Anniversaire d'essai", "day": SATURDAY.isoformat(), "time": "19:30"}, TODAY)
    return conn, home, alix, basile, chloe, meal


def code(action):
    with pytest.raises(MealError) as error:
        action()
    return error.value.code


def need(view, kind):
    return next(n for n in view["needs"] if n["kind"] == kind)


def test_default_needs_and_changes(party):
    conn, _, alix, _, _, meal = party
    # Les types de départ, sans compteur.
    assert [(n["kind"], n["wanted"]) for n in meal["needs"]] == [(k, 0) for k in meals.NEED_KINDS]
    assert meal["missing"] == []
    needs = [{"id": n["id"], "kind": n["kind"], "wanted": 2 if n["kind"] == "dessert" else 0} for n in meal["needs"]]
    needs.append({"kind": "custom", "label": "Pain", "wanted": 1})
    view = meals.update(conn, meal["id"], alix, {"needs": needs}, TODAY)
    assert need(view, "dessert")["wanted"] == 2 and need(view, "dessert")["id"] == need(meal, "dessert")["id"]
    assert view["missing"] == [{"kind": "dessert", "label": "", "n": 2}, {"kind": "custom", "label": "Pain", "n": 1}]
    assert meals.listing(conn, alix, TODAY)["upcoming"][0]["missing"] == view["missing"]
    # Règles : type libre nommé, pas de doublon, 0 à 20.
    assert code(lambda: meals.update(conn, meal["id"], alix, {"needs": [{"kind": "custom", "label": " "}]}, TODAY)) == "need_invalid"
    assert code(lambda: meals.update(conn, meal["id"], alix, {"needs": [{"kind": "main"}, {"kind": "main"}]}, TODAY)) == "need_invalid"
    assert code(lambda: meals.update(conn, meal["id"], alix, {"needs": [{"kind": "main", "wanted": 21}]}, TODAY)) == "needs_invalid"
    assert code(lambda: meals.update(conn, meal["id"], alix, {"needs": [{"kind": "soup"}]}, TODAY)) == "needs_invalid"


def test_counters_never_block(party):
    conn, _, alix, _, _, meal = party
    drinks = need(meal, "drinks")
    meals.update(conn, meal["id"], alix, {"needs": [{"id": drinks["id"], "kind": "drinks", "wanted": 2}]}, TODAY)
    for text in ("Jus de pomme", "Cidre fermier", "Les Pierres Blanches"):
        view = meals.add_contribution(conn, meal["id"], alix, {"need_id": drinks["id"], "text": text}, TODAY)
    # Le dépassement n'est jamais refusé : seul le compteur le dit.
    assert need(view, "drinks") == {**need(view, "drinks"), "count": 3, "wanted": 2, "missing": 0, "extra": 1}
    assert view["missing"] == []
    # Les autres types ont disparu : leurs apports iraient dans « Autre ».
    assert [n["kind"] for n in view["needs"]] == ["drinks"]


def test_contribution_fields(party):
    conn, _, alix, _, _, meal = party
    dessert = need(meal, "dessert")["id"]
    view = meals.add_contribution(
        conn, meal["id"], alix,
        {"need_id": dessert, "text": "  Tiramisu  ", "people": 10, "origin": "made", "recipe_url": "https://exemple.org/tiramisu"}, TODAY,
    )
    item = view["contributions"][0]
    assert item["text"] == "Tiramisu" and item["people"] == 10 and item["origin"] == "made" and item["by_hosts"] and item["who"] is None
    add = lambda values: meals.add_contribution(conn, meal["id"], alix, {"text": "x", **values}, TODAY)  # noqa: E731
    assert code(lambda: add({"text": ""})) == "text_invalid"
    assert code(lambda: add({"text": "x" * 81})) == "text_invalid"
    assert code(lambda: add({"recipe_url": "javascript:alert(1)"})) == "url_invalid"
    assert code(lambda: add({"recipe_url": "ftp://exemple.org/x"})) == "url_invalid"
    assert code(lambda: add({"people": 0})) == "for_invalid"
    assert code(lambda: add({"origin": "stolen"})) == "origin_invalid"
    assert code(lambda: add({"need_id": 999})) == "need_invalid"
    # Sans type : « Autre ».
    assert add({})["contributions"][-1]["need_id"] is None


def test_who_may_change_what(party):
    conn, _, alix, basile, chloe, meal = party
    meals.add_guest(conn, meal["id"], alix, chloe, TODAY)
    # Un compte invité répond d'abord, puis apporte.
    assert code(lambda: meals.add_contribution(conn, meal["id"], chloe, {"text": "Gâteau"}, TODAY)) == "answer_first"
    meals.respond(conn, meal["id"], chloe, {"name": "Chloé", "status": "yes", "people": 2}, TODAY)
    view = meals.add_contribution(conn, meal["id"], chloe, {"text": "Gâteau", "origin": "bought"}, TODAY)
    mine = view["contributions"][0]
    assert mine["mine"] and mine["editable"] and mine["who"] == "Chloé" and not mine["by_hosts"]
    hosts = meals.add_contribution(conn, meal["id"], basile, {"text": "Tarte aux poireaux"}, TODAY)["contributions"][1]
    # Chloé ne change pas l'apport des hôtes ; les hôtes corrigent tout.
    assert code(lambda: meals.update_contribution(conn, meal["id"], chloe, hosts["id"], {"text": "x"}, TODAY)) == "not_found"
    assert code(lambda: meals.remove_contribution(conn, meal["id"], chloe, hosts["id"], TODAY)) == "not_found"
    fixed = meals.update_contribution(conn, meal["id"], alix, mine["id"], {"text": "Gâteau au chocolat", "origin": "bought"}, TODAY)
    assert fixed["contributions"][0]["text"] == "Gâteau au chocolat"
    chloe_view = meals.detail(conn, meal["id"], chloe, TODAY)
    assert [c["editable"] for c in chloe_view["contributions"]] == [True, False]
    # Retirer sa réponse retire ses apports.
    after = meals.withdraw(conn, meal["id"], chloe, TODAY)
    assert [c["text"] for c in after["contributions"]] == ["Tarte aux poireaux"]
    # Un repas annulé ne reçoit plus d'apport.
    meals.update(conn, meal["id"], alix, {"cancelled": True}, TODAY)
    assert code(lambda: meals.add_contribution(conn, meal["id"], alix, {"text": "x"}, TODAY)) == "meal_cancelled"


def test_names_follow_the_meal_setting(party):
    conn, _, alix, _, chloe, meal = party
    row = meals.open_meal(conn, meal["id"])
    token = meals.add_public_response(conn, row, {"name": "Inès", "status": "yes", "people": "2"})
    ines = meals.response_by_token(conn, meal["id"], token)
    meals.add_public_contribution(conn, row, ines, {"text": "Jus de pomme", "need_id": str(need(meal, "drinks")["id"])})
    meals.add_contribution(conn, meal["id"], alix, {"text": "Tarte"}, TODAY)
    shown = meals.public_view(conn, meals.open_meal(conn, meal["id"]))
    assert [(c["text"], c["who"], c["by_hosts"]) for c in shown["contributions"]] == [("Jus de pomme", "Inès", False), ("Tarte", None, True)]
    # Prénoms cachés : ce qui est apporté reste visible, pas qui l'apporte (sauf soi-même).
    meals.update(conn, meal["id"], alix, {"show_responses": False}, TODAY)
    hidden = meals.public_view(conn, meals.open_meal(conn, meal["id"]))
    assert hidden["contributions"][0]["who"] is None and hidden["contributions"][0]["text"] == "Jus de pomme"
    assert meals.public_view(conn, meals.open_meal(conn, meal["id"]), ines["id"])["contributions"][0]["who"] == "Inès"
    # Jamais le livre ni la cave sur la page publique.
    assert "recipe" not in shown["contributions"][0] and "bottle" not in shown["contributions"][0]


def test_public_contributions_and_archive(party):
    conn, _, alix, _, _, meal = party
    link, _ = public_links.create(conn, alix, "meal", meal["id"])
    row = meals.open_meal(conn, meal["id"])
    ines = meals.response_by_token(conn, meal["id"], meals.add_public_response(conn, row, {"name": "Inès", "status": "yes"}))
    other = meals.response_by_token(conn, meal["id"], meals.add_public_response(conn, row, {"name": "Paul", "status": "yes"}))
    meals.add_public_contribution(conn, row, ines, {"text": "Tiramisu", "origin": "made", "people": "10"})
    item = meals.public_view(conn, row, ines["id"])["contributions"][0]
    assert item["mine"] and item["people"] == 10
    # Le lien d'une autre personne ne change pas cet apport.
    assert code(lambda: meals.update_public_contribution(conn, row, other, item["id"], {"text": "x"})) == "not_found"
    meals.delete_public_contribution(conn, other, item["id"])
    meals.update_public_contribution(conn, row, ines, item["id"], {"text": "Tiramisu maison", "origin": "made"})
    assert meals.public_view(conn, row)["contributions"][0]["text"] == "Tiramisu maison"
    # Archivé : le texte reste, sans le prénom (« un invité »).
    meals.archive_due(conn, SATURDAY + timedelta(days=7))
    archived = meals.detail(conn, meal["id"], alix, SATURDAY + timedelta(days=7))
    assert [(c["text"], c["who"]) for c in archived["contributions"]] == [("Tiramisu maison", "")]
    assert public_links.resolve(conn, link["token"]) is None


def test_contributions_are_limited(party):
    conn, _, alix, _, _, meal = party
    for n in range(meals.CONTRIBUTIONS_MAX):
        meals.add_contribution(conn, meal["id"], alix, {"text": f"Plat {n}"}, TODAY)
    assert code(lambda: meals.add_contribution(conn, meal["id"], alix, {"text": "Un de plus"}, TODAY)) == "contributions_full"


def test_recipe_shortcut(party):
    conn, _, alix, _, chloe, meal = party
    tart = recipes.save_recipe(conn, alix, {"title": "Tarte aux poireaux", "servings": 6, "ingredients": [{"quantity": 3, "unit": "", "name": "poireaux"}]})
    view = meals.add_contribution(conn, meal["id"], alix, {"text": "Tarte aux poireaux", "recipe_id": tart, "servings": 12, "origin": "made"}, TODAY)
    assert view["contributions"][0]["recipe"] == {"id": tart, "title": "Tarte aux poireaux", "servings": 12}
    assert code(lambda: meals.add_contribution(conn, meal["id"], alix, {"text": "x", "recipe_id": 999}, TODAY)) == "recipe_not_found"
    # Un compte invité ne voit pas le livre des hôtes.
    meals.add_guest(conn, meal["id"], alix, chloe, TODAY)
    assert meals.detail(conn, meal["id"], chloe, TODAY)["contributions"][0]["recipe"] is None


# --- API et page d'invitation


def test_api_contributions(logged_client):
    c = logged_client
    meal = new_meal(c, needs=[{"kind": "dessert", "wanted": 2}, {"kind": "custom", "label": "Fromage", "wanted": 1}])
    assert [(n["kind"], n["label"], n["wanted"]) for n in meal["needs"]] == [("dessert", "", 2), ("custom", "Fromage", 1)]
    dessert = meal["needs"][0]["id"]
    created = c.post(f"/api/meals/{meal['id']}/contributions", json={"need_id": dessert, "text": "Tiramisu", "people": 8, "origin": "made"})
    assert created.status_code == 201, created.text
    item = created.json()["contributions"][0]
    assert c.post(f"/api/meals/{meal['id']}/contributions", json={"text": "x", "colour": "red"}).status_code == 422
    changed = c.patch(f"/api/meals/{meal['id']}/contributions/{item['id']}", json={"need_id": dessert, "text": "Tiramisu", "origin": "bought"})
    assert changed.json()["contributions"][0]["origin"] == "bought"
    needs = [{"id": dessert, "kind": "dessert", "wanted": 1}]
    assert c.patch(f"/api/meals/{meal['id']}", json={"needs": needs}).json()["needs"][0]["wanted"] == 1
    assert c.delete(f"/api/meals/{meal['id']}/contributions/{item['id']}").json()["contributions"] == []


def test_public_contribution_flow(logged_client):
    c = logged_client
    meal = new_meal(c, needs=[{"kind": "dessert", "wanted": 1}, {"kind": "drinks", "wanted": 2}])
    dessert = meal["needs"][0]["id"]
    c.post(f"/api/meals/{meal['id']}/contributions", json={"need_id": dessert, "text": "Gâteau <b>d'anniversaire</b>", "origin": "bought"})
    token = invitation(c, meal["id"])
    c.cookies.clear()
    page = c.get(f"/p/{token}").text
    # Ce qui est prévu, signé « Les hôtes », et ce qui manque ; le texte est échappé.
    assert "Qui apporte quoi" in page and "Les hôtes · acheté" in page and "Gâteau &lt;b&gt;d&#x27;anniversaire&lt;/b&gt;" in page
    assert "Il manque encore\u00a0: 2 boissons." in page and "1 / 1" in page
    # Sans réponse, pas de formulaire d'apport.
    assert 'name="text"' not in page
    personal = c.post(f"/p/{token}", data={"status": "yes", "name": "Sophie", "people": "2"}, follow_redirects=False).headers["location"]
    mine = c.get(personal).text
    assert 'name="need_id"' in mine and "Dessert · ✓ 1 / 1" in mine and "Boissons · il en manque 2" in mine
    sent = c.post(personal, data={"action": "contribution_add", "need_id": str(dessert), "text": "Tiramisu", "origin": "made", "people": "10",
                                  "recipe_url": "https://exemple.org/tiramisu"}, follow_redirects=False)
    assert sent.status_code == 303 and sent.headers["location"].endswith("#apport")
    page = c.get(personal).text
    # Un type complet reste choisissable : seul le compteur dit le dépassement.
    assert "Tiramisu" in page and "2 / 1 · 1 en plus" in page and "Sophie · fait maison · pour 10" in page
    assert 'href="https://exemple.org/tiramisu" rel="noopener noreferrer nofollow"' in page
    wrong = c.post(personal, data={"action": "contribution_add", "text": "x", "recipe_url": "javascript:alert(1)"})
    assert wrong.status_code == 422 and "http" in wrong.text
    # Modifier puis retirer son apport depuis le lien personnel.
    host = None
    c.get("/auth/login", follow_redirects=False)
    host = c.get(f"/api/meals/{meal['id']}").json()
    mine_id = next(x["id"] for x in host["contributions"] if x["text"] == "Tiramisu")
    c.cookies.clear()
    edit = c.get(f"{personal}?apport={mine_id}").text
    assert 'value="Tiramisu"' in edit and 'value="contribution_save"' in edit
    c.post(personal, data={"action": "contribution_save", "id": str(mine_id), "need_id": "other", "text": "Tiramisu aux fraises"})
    assert "Tiramisu aux fraises" in c.get(personal).text
    c.post(personal, data={"action": "contribution_delete", "id": str(mine_id)})
    assert "Tiramisu aux fraises" not in c.get(personal).text


# --- Courses, planning, notifications, cave


def test_recipes_we_bring_go_to_shopping_and_week(party):
    from app import planning, planning_shopping

    conn, home, alix, _, chloe, meal = party
    tart = recipes.save_recipe(conn, alix, {"title": "Tarte aux poireaux", "servings": 6, "ingredients": [{"quantity": 3, "unit": "", "name": "poireaux"}]})
    meals.add_contribution(conn, meal["id"], alix, {"text": "Tarte aux poireaux", "recipe_id": tart, "servings": 12}, TODAY)
    meals.add_contribution(conn, meal["id"], alix, {"text": "Pain"}, TODAY)
    # La semaine : le repas au soir (19 h 30), avec son titre.
    week = planning.week(conn, alix, home, SATURDAY, TODAY)
    assert week["shared"] == [{"id": meal["id"], "title": "Anniversaire d'essai", "day": "2026-12-19", "time": "19:30", "moment": "dinner", "role": "host"}]
    assert meals.moment_of("12:30") == "lunch" and meals.moment_of("") == "dinner" and meals.moment_of("17:00") == "dinner"
    # Les courses de la semaine comptent la recette apportée, à ses portions.
    shopping = planning_shopping.shopping(conn, alix, home, SATURDAY, TODAY)
    assert [(m["title"], m["servings"], m["shared"]["title"]) for m in shopping["meals"]] == [("Tarte aux poireaux", 12, "Anniversaire d'essai")]
    assert shopping["meals"][0]["id"] < 0
    assert [(i["name"], i["quantity"]) for i in shopping["items"]] == [("poireaux", 6)]
    # Décochée, elle ne compte plus.
    skipped = planning_shopping.shopping(conn, alix, home, SATURDAY, TODAY, skip=[shopping["meals"][0]["id"]])
    assert skipped["items"] == [] and not skipped["meals"][0]["counted"]
    # Les courses du repas : le même calcul, pour ce repas seulement.
    own = planning_shopping.for_shared_meal(conn, alix, meal["id"])
    assert own["meal"]["title"] == "Anniversaire d'essai" and [(i["name"], i["quantity"]) for i in own["items"]] == [("poireaux", 6)]
    # Un compte invité sans foyer : rien à calculer ; il n'est pas dans la semaine des hôtes.
    meals.add_guest(conn, meal["id"], alix, chloe, TODAY)
    assert planning_shopping.for_shared_meal(conn, chloe, meal["id"])["items"] == []
    # Annulé : plus dans la semaine ni dans les courses.
    meals.update(conn, meal["id"], alix, {"cancelled": True}, TODAY)
    assert planning.week(conn, alix, home, SATURDAY, TODAY)["shared"] == []
    assert planning_shopping.shopping(conn, alix, home, SATURDAY, TODAY)["meals"] == []


def test_guest_account_recipes_count_for_their_household(party):
    from app import planning_shopping

    conn, home, alix, _, chloe, meal = party
    theirs = households.create(conn, chloe, "Chez Chloé")
    cake = recipes.save_recipe(conn, chloe, {"title": "Gâteau", "servings": 8, "ingredients": [{"quantity": 4, "unit": "", "name": "œufs"}]})
    meals.add_guest(conn, meal["id"], alix, chloe, TODAY)
    meals.respond(conn, meal["id"], chloe, {"name": "Chloé", "status": "yes"}, TODAY)
    meals.add_contribution(conn, meal["id"], chloe, {"text": "Gâteau", "recipe_id": cake, "servings": 8}, TODAY)
    assert [i["name"] for i in planning_shopping.shopping(conn, chloe, theirs, SATURDAY, TODAY)["items"]] == ["œufs"]
    # Pas dans les courses des hôtes.
    assert planning_shopping.shopping(conn, alix, home, SATURDAY, TODAY)["items"] == []
    assert meals.detail(conn, meal["id"], chloe, TODAY)["contributions"][0]["recipe"]["title"] == "Gâteau"


def test_bottle_is_only_a_marker(party):
    from app import cellar

    conn, home, alix, basile, _, meal = party
    item = cellar.create_item(conn, alix, home, {"type": "wine", "name": "Cuvée d'essai", "vintage": 2019}, [])
    view = meals.add_contribution(conn, meal["id"], alix, {"text": "Cuvée d'essai 2019", "cellar_item": item, "bottles": 2}, TODAY)
    assert view["contributions"][0]["bottle"]["count"] == 2
    # Sur la fiche : le repère, rien de retiré.
    shown = cellar.item(conn, item, alix, TODAY)
    assert shown["meals"] == [{"id": meal["id"], "title": "Anniversaire d'essai", "day": "2026-12-19", "bottles": 2, "past": False}]
    # Basile n'a pas accès à la cave : pas de raccourci bouteille.
    assert code(lambda: meals.add_contribution(conn, meal["id"], basile, {"text": "x", "cellar_item": item}, TODAY)) == "bottle_not_found"
    assert code(lambda: meals.add_contribution(conn, meal["id"], alix, {"text": "x", "cellar_item": item, "recipe_id": 1}, TODAY)) in ("shortcut_invalid", "recipe_not_found")


def test_notifications_for_hosts_and_guests(party):
    from app import notifications

    conn, _, alix, basile, chloe, meal = party
    conn.execute("UPDATE shared_meals SET created_at = '2026-01-01T00:00:00Z' WHERE id = ?", (meal["id"],))
    conn.execute("DELETE FROM shared_meal_seen")
    news = lambda uid: [p for k, p in notifications.current(conn, uid, TODAY).values() if k == "meal_news"]  # noqa: E731
    assert news(alix) == []
    row = meals.open_meal(conn, meal["id"])
    ines = meals.response_by_token(conn, meal["id"], meals.add_public_response(conn, row, {"name": "Inès", "status": "yes"}))
    meals.add_public_response(conn, row, {"name": "Paul", "status": "maybe"})
    meals.add_public_contribution(conn, row, ines, {"text": "Tiramisu"})
    # Regroupées : une notification par repas, pour chaque hôte.
    assert news(alix) == [{"meal_id": meal["id"], "name": "Anniversaire d'essai", "responses": 2, "contributions": 1}]
    assert len(news(basile)) == 1
    assert notifications.text("fr", "meal_news", news(alix)[0], TODAY) == "2 nouvelles réponses et 1 nouvel apport pour Anniversaire d'essai"
    assert notifications.text("en", "meal_news", {**news(alix)[0], "contributions": 0}, TODAY) == "2 new responses for Anniversaire d'essai"
    # Alix ouvre le repas : plus rien pour elle ; Basile garde la sienne.
    meals.detail(conn, meal["id"], alix, TODAY)
    assert news(alix) == [] and len(news(basile)) == 1
    # Rappel la veille pour un compte invité, sauf s'il a répondu non.
    meals.add_guest(conn, meal["id"], alix, chloe, TODAY)
    eve = SATURDAY - timedelta(days=1)
    reminders = lambda uid, day: [k for k, _ in notifications.current(conn, uid, day).values() if k == "meal_reminder"]  # noqa: E731
    assert reminders(chloe, eve) == ["meal_reminder"] and reminders(chloe, TODAY) == [] and reminders(alix, eve) == []
    assert notifications.text("fr", "meal_reminder", {"name": "Anniversaire d'essai"}, eve) == "C'est demain : Anniversaire d'essai"
    meals.respond(conn, meal["id"], chloe, {"name": "Chloé", "status": "no"}, TODAY)
    assert reminders(chloe, eve) == []
