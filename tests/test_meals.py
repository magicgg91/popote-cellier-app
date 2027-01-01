"""Repas partagés : le repas, les comptes invités, les réponses dans l'appli et sans compte
(lien d'invitation, lien personnel), l'archivage. Données inventées."""

import re
from datetime import date, timedelta

import pytest

from app import households, meals, public_links
from app.db import connect, migrate
from app.meals import MealError
from tests.conftest import add_user

SATURDAY = date(2026, 12, 19)
TODAY = date(2026, 12, 11)


@pytest.fixture
def party(tmp_path, monkeypatch):
    # Dates fixes : « aujourd'hui » est figé, sinon le repas passe en archive avec le calendrier.
    monkeypatch.setattr(meals, "today", lambda: TODAY)
    conn = connect(tmp_path / "t.sqlite3")
    migrate(conn)
    alix, basile, chloe, dora = (add_user(conn, n, n.title()) for n in ("alix", "basile", "chloe", "dora"))
    home = households.create(conn, alix, "Maison")
    households.request_join(conn, home, basile)
    households.accept(conn, home, alix, basile, {"stock": "none", "cellar": "none"})
    meal = meals.create(conn, alix, home, {"title": "Anniversaire d'essai", "day": SATURDAY.isoformat(), "time": "19:30", "place": "Chez nous"}, TODAY)
    return conn, home, alix, basile, chloe, dora, meal


def code(action):
    with pytest.raises(MealError) as error:
        action()
    return error.value.code


def test_create_and_household_access(party):
    conn, home, alix, basile, chloe, _, meal = party
    assert meal["role"] == "host" and meal["host_name"] == "Alix" and meal["time"] == "19:30" and meal["show_responses"]
    # Tout le foyer le voit et le modifie ; une autre personne ne le voit pas.
    changed = meals.update(conn, meal["id"], basile, {"note": "Venez déguisés", "host_name": "Alix et Basile"}, TODAY)
    assert changed["note"] == "Venez déguisés" and changed["moved_at"] is None
    assert [m["id"] for m in meals.listing(conn, basile, TODAY)["upcoming"]] == [meal["id"]]
    assert meals.listing(conn, chloe, TODAY)["upcoming"] == []
    assert code(lambda: meals.detail(conn, meal["id"], chloe, TODAY)) == "not_found"
    assert code(lambda: meals.update(conn, meal["id"], chloe, {"title": "x"}, TODAY)) == "not_found"
    assert code(lambda: meals.create(conn, chloe, home, {"title": "x", "day": "2026-12-20"}, TODAY)) == "not_found"


def test_delete_reserved_to_creator_and_managers(party):
    conn, home, alix, basile, _, _, meal = party
    # Supprimer efface invitations et réponses : un simple membre du foyer ne peut pas.
    assert meals.detail(conn, meal["id"], alix, TODAY)["can_delete"]
    assert not meals.detail(conn, meal["id"], basile, TODAY)["can_delete"]
    assert code(lambda: meals.remove(conn, meal["id"], basile)) == "delete_forbidden"
    # Son propre repas, oui ; celui d'un membre, la propriétaire du foyer aussi.
    mine = meals.create(conn, basile, home, {"title": "Brunch d'essai", "day": SATURDAY.isoformat()}, TODAY)
    assert meals.detail(conn, mine["id"], basile, TODAY)["can_delete"]
    other = meals.create(conn, basile, home, {"title": "Goûter d'essai", "day": SATURDAY.isoformat()}, TODAY)
    meals.remove(conn, other["id"], alix)
    meals.remove(conn, mine["id"], basile)
    meals.remove(conn, meal["id"], alix)
    assert meals.listing(conn, alix, TODAY)["upcoming"] == []


def test_field_rules(party):
    conn, home, alix, _, _, _, meal = party
    assert code(lambda: meals.create(conn, alix, home, {"title": " ", "day": "2026-12-20"}, TODAY)) == "title_invalid"
    assert code(lambda: meals.create(conn, alix, home, {"title": "x", "day": "2026-02-30"}, TODAY)) == "date_invalid"
    assert code(lambda: meals.create(conn, alix, home, {"title": "x", "day": "2026-12-20", "time": "25:00"}, TODAY)) == "time_invalid"
    assert code(lambda: meals.update(conn, meal["id"], alix, {"host_name": ""}, TODAY)) == "host_invalid"
    assert code(lambda: meals.update(conn, meal["id"], alix, {"note": "x" * 501}, TODAY)) == "note_invalid"


def test_moving_and_cancelling(party):
    conn, _, alix, _, _, _, meal = party
    moved = meals.update(conn, meal["id"], alix, {"time": "20:00"}, TODAY)
    assert moved["moved_at"] is not None
    cancelled = meals.update(conn, meal["id"], alix, {"cancelled": True}, TODAY)
    assert cancelled["cancelled"]
    assert not meals.update(conn, meal["id"], alix, {"cancelled": False}, TODAY)["cancelled"]


def test_accounts_of_other_households(party):
    conn, _, alix, basile, chloe, dora, meal = party
    # Le foyer organisateur n'est pas proposé ; les autres comptes oui.
    assert {a["id"] for a in meals.candidates(conn, meal["id"], alix)} == {chloe, dora}
    meals.add_guest(conn, meal["id"], alix, chloe, TODAY)
    assert code(lambda: meals.add_guest(conn, meal["id"], alix, chloe, TODAY)) == "guest_invalid"
    assert code(lambda: meals.add_guest(conn, meal["id"], alix, basile, TODAY)) == "guest_invalid"
    # Chloé voit le repas dans sa liste et répond dans l'appli.
    listed = meals.listing(conn, chloe, TODAY)["upcoming"][0]
    assert listed["role"] == "guest" and listed["my_response"] is None
    view = meals.respond(conn, meal["id"], chloe, {"name": "Chloé", "status": "yes", "people": 3, "note": "On apporte le gâteau"}, TODAY)
    assert view["my_response"]["people"] == 3 and view["counts"]["yes_people"] == 3
    # Elle ne voit pas les mots des autres ni la liste des comptes invités ; elle ne modifie pas le repas.
    assert "note" not in view["responses"][0] and "guests" not in view
    assert code(lambda: meals.update(conn, meal["id"], chloe, {"title": "x"}, TODAY)) == "not_found"
    # Un hôte ne répond pas comme un invité.
    assert code(lambda: meals.respond(conn, meal["id"], alix, {"name": "A", "status": "yes"}, TODAY)) == "not_guest"
    # Les hôtes voient le mot et le compte ; retirer l'invitée retire sa réponse.
    host = meals.detail(conn, meal["id"], alix, TODAY)
    assert host["responses"][0]["note"] == "On apporte le gâteau" and host["responses"][0]["account"]
    assert host["guests"] == [{"id": chloe, "name": "Chloe", "responded": True}]
    after = meals.remove_guest(conn, meal["id"], alix, chloe, TODAY)
    assert after["responses"] == [] and after["guests"] == []
    assert meals.listing(conn, chloe, TODAY)["upcoming"] == []


def test_hidden_responses(party):
    conn, _, alix, _, chloe, dora, meal = party
    for guest in (chloe, dora):
        meals.add_guest(conn, meal["id"], alix, guest, TODAY)
    meals.respond(conn, meal["id"], chloe, {"name": "Chloé", "status": "maybe"}, TODAY)
    meals.update(conn, meal["id"], alix, {"show_responses": False}, TODAY)
    view = meals.detail(conn, meal["id"], dora, TODAY)
    assert view["responses"] == [] and view["counts"]["maybe"] == 1
    assert meals.public_view(conn, meals.open_meal(conn, meal["id"]))["responses"] == []


def test_response_rules():
    assert meals.clean_response(" Inès ", "yes", "2", "") == {"name": "Inès", "status": "yes", "people": 2, "note": ""}
    for args, expected in (
        (("", "yes", 1, ""), "name_invalid"),
        (("x" * 41, "yes", 1, ""), "name_invalid"),
        (("Inès", "perhaps", 1, ""), "status_invalid"),
        (("Inès", "yes", 21, ""), "people_invalid"),
        (("Inès", "yes", "deux", ""), "people_invalid"),
        (("Inès", "yes", 1, "x" * 281), "word_invalid"),
    ):
        assert code(lambda: meals.clean_response(*args)) == expected


def test_archive_after_seven_days(party):
    conn, _, alix, _, _, _, meal = party
    link, _ = public_links.create(conn, alix, "meal", meal["id"])
    row = meals.open_meal(conn, meal["id"])
    token = meals.add_public_response(conn, row, {"name": "Inès", "status": "yes", "people": "2", "note": "À samedi"})
    assert meals.archive_due(conn, SATURDAY + timedelta(days=6)) == 0
    assert meals.archive_due(conn, SATURDAY + timedelta(days=7)) == 1
    # Lien fermé, prénom, mot et lien personnel effacés ; les nombres restent.
    assert public_links.resolve(conn, link["token"]) is None
    assert meals.response_by_token(conn, meal["id"], token) is None
    archived = meals.detail(conn, meal["id"], alix, SATURDAY + timedelta(days=7))
    assert archived["archived"] and archived["past"] and archived["counts"]["yes_people"] == 2
    assert archived["responses"][0]["name"] == "" and archived["responses"][0]["note"] == ""
    assert code(lambda: meals.update(conn, meal["id"], alix, {"title": "x"}, TODAY)) == "meal_archived"
    with pytest.raises(public_links.LinkError) as refused:
        public_links.create(conn, alix, "meal", meal["id"])
    assert refused.value.code == "meal_archived"


def test_responses_are_limited(party):
    conn, _, _, _, _, _, meal = party
    row = meals.open_meal(conn, meal["id"])
    for n in range(meals.RESPONSES_MAX):
        meals.add_public_response(conn, row, {"name": f"Invité {n}", "status": "no"})
    assert code(lambda: meals.add_public_response(conn, row, {"name": "Un de plus", "status": "yes"})) == "responses_full"


# --- API et page d'invitation


def soon(days: int = 10) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def new_meal(c, **changes) -> dict:
    home = c.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    body = {"household_id": home, "title": "Repas d'essai", "day": soon(), "time": "19:30", "place": "Chez nous", "note": "Venez déguisés", "host_name": "Camille et Dominique", **changes}
    response = c.post("/api/meals", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def invitation(c, meal_id: int) -> str:
    link = c.post("/api/links", json={"kind": "meal", "object_id": meal_id}).json()
    return link["url"].split("/p/")[1]


def test_api_meal_and_module(logged_client):
    c = logged_client
    meal = new_meal(c)
    assert c.get("/api/meals").json()["upcoming"][0]["title"] == "Repas d'essai"
    assert c.patch(f"/api/meals/{meal['id']}", json={"title": "Repas renommé"}).json()["title"] == "Repas renommé"
    assert c.patch(f"/api/meals/{meal['id']}", json={"time": "7h"}).json()["detail"]["code"] == "time_invalid"
    assert c.patch(f"/api/meals/{meal['id']}", json={"colour": "red"}).status_code == 422
    assert c.put("/api/me/modules/meals", json={"enabled": False}).status_code == 200
    assert c.put("/api/me/modules/meals", json={"enabled": True}).status_code == 200
    assert c.delete(f"/api/meals/{meal['id']}").status_code == 204
    assert c.get(f"/api/meals/{meal['id']}").status_code == 404


def test_invitation_without_account(logged_client):
    c = logged_client
    meal = new_meal(c)
    token = invitation(c, meal["id"])
    c.cookies.clear()
    page = c.get(f"/p/{token}")
    assert page.status_code == 200
    assert "Camille et Dominique" in page.text and "Repas d&#x27;essai" in page.text and "Venez déguisés" in page.text
    assert "form-action 'self'" in page.headers["content-security-policy"] and page.headers["x-robots-tag"] == "noindex, nofollow"
    assert 'name="status"' in page.text
    # « no-referrer » ferait poster le formulaire avec « Origin: null », refusé.
    assert page.headers["referrer-policy"] == "same-origin"
    assert '<meta name="referrer" content="same-origin">' in page.text
    assert c.post(f"/p/{token}", data={"status": "yes", "name": "X"}, headers={"Origin": "null"}).status_code == 403
    # Réponse : enregistrée, puis la page personnelle ; le téléphone s'en souvient.
    sent = c.post(f"/p/{token}", data={"status": "yes", "name": "Inès", "people": "2", "note": "À samedi"}, headers={"Origin": "http://testserver"}, follow_redirects=False)
    assert sent.status_code == 303
    personal = sent.headers["location"]
    assert re.fullmatch(rf"/p/{token}/r/[A-Za-z0-9_-]{{22}}", personal)
    cookie = sent.headers["set-cookie"]
    assert "popote_invite=" in cookie and f"Path=/p/{token}" in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
    again = c.get(f"/p/{token}")
    assert "Merci Inès, vous venez à 2." in again.text and 'name="status"' not in again.text
    # Les hôtes voient la réponse et son mot dans l'appli.
    c.get("/auth/login", follow_redirects=False)
    host = c.get(f"/api/meals/{meal['id']}").json()
    assert host["responses"] == [{"id": host["responses"][0]["id"], "name": "Inès", "status": "yes", "people": 2, "note": "À samedi", "account": False, "updated_at": host["responses"][0]["updated_at"]}]


def test_personal_link_changes_and_withdraws(logged_client):
    c = logged_client
    meal = new_meal(c)
    token = invitation(c, meal["id"])
    c.cookies.clear()
    personal = c.post(f"/p/{token}", data={"status": "maybe", "name": "Sophie", "people": "1"}, follow_redirects=False).headers["location"]
    # Depuis un autre appareil (sans cookie), le lien personnel suffit.
    c.cookies.clear()
    edit = c.get(f"{personal}?modifier=1")
    assert edit.status_code == 200 and 'value="Sophie"' in edit.text
    changed = c.post(personal, data={"action": "save", "status": "no", "name": "Sophie", "people": "1"}, follow_redirects=False)
    assert changed.status_code == 303
    assert "Sophie, vous ne venez pas" in c.get(personal).text
    # Erreur : la page revient avec un message, rien n'est changé.
    wrong = c.post(personal, data={"action": "save", "status": "yes", "name": "", "people": "1"})
    assert wrong.status_code == 422 and "prénom" in wrong.text
    # Retirer sa réponse : le lien personnel ne répond plus, le formulaire revient.
    withdrawn = c.post(personal, data={"action": "delete"}, follow_redirects=False)
    assert withdrawn.status_code == 303 and withdrawn.headers["location"] == f"/p/{token}"
    assert c.get(personal).status_code == 404
    assert 'name="status"' in c.get(f"/p/{token}").text


def test_public_page_never_shows_account_names_or_words(logged_client, settings):
    c = logged_client
    meal = new_meal(c)
    token = invitation(c, meal["id"])
    conn = connect(settings.db_path)
    try:
        guest = add_user(conn, "zelie", "Zélie Compte", admin=False)
        conn.execute("INSERT INTO shared_meal_guests (meal_id, user_id) VALUES (?, ?)", (meal["id"], guest))
        meals.respond(conn, meal["id"], guest, {"name": "Zaza", "status": "yes", "note": "Mot pour les hôtes"}, date.today())
    finally:
        conn.close()
    c.cookies.clear()
    page = c.get(f"/p/{token}").text
    assert "Zaza" in page and "Zélie Compte" not in page and "Mot pour les hôtes" not in page and "Camille" not in page.replace("Camille et Dominique", "")


def test_escaped_and_cancelled(logged_client):
    c = logged_client
    meal = new_meal(c, title="<b>Fête</b>", note="<script>x</script>")
    token = invitation(c, meal["id"])
    html = c.get(f"/p/{token}").text
    assert "<script>x" not in html and "&lt;b&gt;Fête" in html
    c.patch(f"/api/meals/{meal['id']}", json={"cancelled": True})
    c.cookies.clear()
    cancelled = c.get(f"/p/{token}")
    assert "annulé" in cancelled.text and 'name="status"' not in cancelled.text
    refused = c.post(f"/p/{token}", data={"status": "yes", "name": "Inès", "people": "1"})
    assert refused.status_code == 422


def test_invitation_closed_links(logged_client):
    c = logged_client
    meal = new_meal(c)
    token = invitation(c, meal["id"])
    assert c.get(f"/p/{token}/r/AAAAAAAAAAAAAAAAAAAAAA").status_code == 404
    assert c.post(f"/p/{token}/r/AAAAAAAAAAAAAAAAAAAAAA", data={"action": "delete"}).status_code == 404
    # Le module coupé par l'hôte, ou les liens coupés par l'admin : l'invitation ne répond plus.
    c.put("/api/me/modules/meals", json={"enabled": False})
    assert c.get(f"/p/{token}").status_code == 404
    assert c.post(f"/p/{token}", data={"status": "yes", "name": "Inès"}).status_code == 404
    c.put("/api/me/modules/meals", json={"enabled": True})
    c.put("/api/admin/public-links", json={"enabled": False})
    assert c.get(f"/p/{token}").status_code == 404
    c.put("/api/admin/public-links", json={"enabled": True})
    # Supprimer le repas emporte le lien.
    c.delete(f"/api/meals/{meal['id']}")
    assert c.get(f"/p/{token}").status_code == 404


def test_invitation_in_english(logged_client):
    c = logged_client
    c.patch("/api/me/settings", json={"language": "en"})
    meal = new_meal(c, day="2030-06-15", time="19:00")
    token = invitation(c, meal["id"])
    html = c.get(f"/p/{token}").text
    assert "Saturday 15 June, 19:00" in html and "Are you coming?" in html
