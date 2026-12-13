"""Liens publics : création, retrait, réglage de l'administrateur, pages publiques (liste blanche,
en-têtes, portions, photo), accès et débit. Données inventées."""

import io
import re

import pytest
from PIL import Image

from app import public_links
from app.db import connect
from app.limiter import Throttle
from app.public_page import Texts, scaled_quantity
from tests.conftest import add_user

RECIPE = {
    "title": "Tarte d'essai aux légumes",
    "category": "main",
    "servings": 6,
    "prep_minutes": 20,
    "cook_minutes": 45,
    "source": "https://cuisine.exemple.org/tarte",
    "ingredients": [
        {"group": "Pour la pâte", "quantity": 200, "unit": "g", "name": "farine"},
        {"group": "", "quantity": 2, "quantity_max": 3, "unit": "", "name": "courgettes", "note": "en rondelles"},
    ],
    "steps": [{"text": "Préparer la pâte."}, {"text": "Cuire 45 minutes."}],
}


def jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (120, 30, 50)).save(out, "JPEG")
    return out.getvalue()


def recipe(c, **changes) -> int:
    photo = c.post("/api/photos", content=jpeg(), headers={"Content-Type": "image/jpeg"}).json()["id"]
    response = c.post("/api/recipes", json={**RECIPE, "photo_id": photo, **changes})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def bottle(c) -> int:
    hid = c.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    place = c.post("/api/cellar/places", json={"household_id": hid, "room": "Cave", "name": "Casier secret", "kind": "grid", "rows": 2, "cols": 2}).json()["id"]
    item = c.post("/api/cellar/items", json={
        "household_id": hid, "type": "whisky", "name": "Highland d'essai", "producer": "Distillerie Inventée", "country": "Écosse", "abv": 46,
        "details": {"category": "single_malt", "age": 12, "nose": "Fruits secs", "description": "Texte d'un site marchand", "source_url": "https://boutique.exemple.org/fiche"},
        "bottles": [{"place_id": place, "slot_row": 1, "slot_col": 1, "price": 87}],
        "origin": {
            "description": {"source": "lmdw", "method": "read", "confidence": "high"},
            "source_url": {"source": "lmdw", "method": "read", "confidence": "high"},
        },
    }, params={"day": "2026-12-10"})
    assert item.status_code == 201, item.text
    return item.json()["id"]


def share(c, kind, object_id):
    response = c.post("/api/links", json={"kind": kind, "object_id": object_id})
    assert response.status_code in (200, 201), response.text
    return response


def token_of(link) -> str:
    return link["url"].rsplit("/", 1)[1]


def test_share_a_recipe(logged_client):
    c = logged_client
    rid = recipe(c)
    c.patch(f"/api/recipes/{rid}/me", json={"comment": "Mon secret de famille", "rating": 4})
    assert c.get("/api/links/find", params={"kind": "recipe", "object_id": rid}).json() == {"enabled": True, "link": None}
    first = share(c, "recipe", rid)
    assert first.status_code == 201
    link = first.json()
    assert re.fullmatch(r"http://testserver/p/[A-Za-z0-9_-]{22}", link["url"]) and link["title"] == RECIPE["title"]
    again = share(c, "recipe", rid)
    assert again.status_code == 200 and again.json()["url"] == link["url"]

    page = c.get(f"/p/{token_of(link)}")
    assert page.status_code == 200
    html = page.text
    assert "Tarte d&#x27;essai aux légumes" in html and "200 g" in html and "2 à 3" in html and "en rondelles" in html
    assert "Préparer la pâte." in html and "cuisine.exemple.org" in html
    assert "Mon secret de famille" not in html and "Camille" not in html
    assert 'property="og:title"' in html and f"/p/{token_of(link)}/photo" in html
    assert page.headers["x-robots-tag"] == "noindex, nofollow"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert "script-src" not in page.headers["content-security-policy"] and "default-src 'none'" in page.headers["content-security-policy"]
    assert page.headers["cache-control"] == "no-store" and "set-cookie" not in page.headers
    assert "<script" not in html

    # Portions : les quantités suivent, l'ouverture n'est comptée qu'une fois ; les robots d'aperçu ne comptent pas.
    assert "400 g" in c.get(f"/p/{token_of(link)}", params={"portions": 12}).text
    c.get(f"/p/{token_of(link)}", headers={"User-Agent": "WhatsApp/2.23"})
    assert c.get("/api/links").json()["links"][0]["opened"] == 1

    photo = c.get(f"/p/{token_of(link)}/photo")
    assert photo.status_code == 200 and photo.headers["content-type"] == "image/jpeg"


def test_public_page_needs_no_account(logged_client):
    c = logged_client
    link = share(c, "recipe", recipe(c)).json()
    c.cookies.clear()
    assert c.get("/api/links").status_code == 401
    assert c.get(f"/p/{token_of(link)}").status_code == 200


def test_text_is_escaped(logged_client):
    c = logged_client
    link = share(c, "recipe", recipe(c, title="<script>alert(1)</script> Tarte", steps=[{"text": '<img src=x onerror="x">'}])).json()
    html = c.get(f"/p/{token_of(link)}").text
    assert "<script>alert" not in html and "&lt;script&gt;" in html and "<img src=x" not in html


def test_remove_a_link(logged_client):
    c = logged_client
    link = share(c, "recipe", recipe(c)).json()
    assert c.delete(f"/api/links/{link['id']}").status_code == 204
    gone = c.get(f"/p/{token_of(link)}")
    assert gone.status_code == 404 and "plus actif" in gone.text and gone.headers["x-robots-tag"] == "noindex, nofollow"
    assert c.get(f"/p/{token_of(link)}/photo").status_code == 404
    assert c.delete(f"/api/links/{link['id']}").status_code == 404
    # Un nouveau partage donne un nouveau lien.
    assert share(c, "recipe", link["object_id"]).json()["url"] != link["url"]


def test_unknown_and_malformed_tokens(logged_client):
    assert logged_client.get("/p/AAAAAAAAAAAAAAAAAAAAAA").status_code == 404
    assert logged_client.get("/p/court").status_code == 404
    assert logged_client.post("/api/links", json={"kind": "dessert", "object_id": 1}).status_code == 422
    assert logged_client.post("/api/links", json={"kind": "meal", "object_id": 999}).status_code == 404
    assert logged_client.post("/api/links", json={"kind": "recipe", "object_id": 999}).status_code == 404


def test_deleted_recipe_takes_its_link(logged_client):
    c = logged_client
    rid = recipe(c)
    link = share(c, "recipe", rid).json()
    assert c.delete(f"/api/recipes/{rid}").status_code == 204
    assert c.get("/api/links").json()["links"] == []
    assert c.get(f"/p/{token_of(link)}").status_code == 404


def test_admin_switch(logged_client):
    c = logged_client
    link = share(c, "recipe", recipe(c)).json()
    assert c.get("/api/admin/public-links").json() == {"enabled": True, "count": 1}
    assert c.put("/api/admin/public-links", json={"enabled": False}).json()["enabled"] is False
    assert c.get(f"/p/{token_of(link)}").status_code == 404
    refused = c.post("/api/links", json={"kind": "recipe", "object_id": link["object_id"]})
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "links_disabled"
    assert c.get("/api/links").json()["enabled"] is False
    c.put("/api/admin/public-links", json={"enabled": True})
    assert c.get(f"/p/{token_of(link)}").status_code == 200


def test_admin_switch_is_for_admins(logged_client, settings):
    conn = connect(settings.db_path)
    try:
        conn.execute("UPDATE users SET is_admin = 0")
    finally:
        conn.close()
    assert logged_client.put("/api/admin/public-links", json={"enabled": False}).status_code == 403


def test_share_a_bottle(logged_client):
    c = logged_client
    item = bottle(c)
    link = share(c, "bottle", item).json()
    html = c.get(f"/p/{token_of(link)}").text
    assert "Highland d&#x27;essai" in html and "Distillerie Inventée" in html and "Fruits secs" in html and "Single malt" in html
    assert "12 ans" in html and "46 %" in html
    # Jamais : prix, emplacement, foyer ; ni les champs venus d'un site dont on ne peut pas republier le texte.
    # Le jeton du lien (au hasard) est ôté avant : il pourrait contenir « 87 ».
    html = html.replace(token_of(link), "")
    for hidden in ("87", "Casier secret", "Chez nous", "Texte d&#x27;un site marchand", "boutique.exemple.org"):
        assert hidden not in html, hidden


def test_module_and_access(logged_client, settings):
    c = logged_client
    item = bottle(c)
    link = share(c, "bottle", item).json()
    # Le créateur désactive la cave : le lien ne répond plus, puis revient.
    c.put("/api/me/modules/cellar", json={"enabled": False})
    assert c.get(f"/p/{token_of(link)}").status_code == 404
    assert c.post("/api/links", json={"kind": "bottle", "object_id": item}).status_code == 404
    c.put("/api/me/modules/cellar", json={"enabled": True})
    assert c.get(f"/p/{token_of(link)}").status_code == 200
    # Une personne qui ne voit pas la bouteille ne trouve ni ne retire le lien.
    conn = connect(settings.db_path)
    try:
        other = add_user(conn, "dominique", "Dominique", admin=False)
        with pytest.raises(public_links.LinkError) as error:
            public_links.find(conn, other, "bottle", item)
        assert error.value.status == 404
        with pytest.raises(public_links.LinkError):
            public_links.remove(conn, other, link["id"])
        assert public_links.mine(conn, other) == []
        # Un compte désactivé : ses liens ne répondent plus.
        conn.execute("UPDATE users SET active = 0 WHERE id = (SELECT created_by FROM public_links WHERE id = ?)", (link["id"],))
        assert public_links.resolve(conn, token_of(link)) is None
    finally:
        conn.close()


def test_page_in_english(logged_client):
    c = logged_client
    c.patch("/api/me/settings", json={"language": "en"})
    link = share(c, "recipe", recipe(c)).json()
    html = c.get(f"/p/{token_of(link)}").text
    assert "Shared with Popote" in html and "Ingredients" in html and "2 to 3" in html and '<html lang="en"' in html


def test_scaled_quantities():
    fr, en = Texts("fr"), Texts("en")
    assert scaled_quantity({"quantity": 200, "unit": "g"}, 2, fr) == "400 g"
    assert scaled_quantity({"quantity": 750, "unit": "g"}, 2, fr) == "1,5 kg"
    assert scaled_quantity({"quantity": 1, "unit": "pinch"}, 0.5, fr) == "1 pincée"
    assert scaled_quantity({"quantity": 1, "unit": "tbsp"}, 1.5, fr) == "1 1/2 c. à s."
    assert scaled_quantity({"quantity": 1, "unit": ""}, 0.5, fr) == "1/2"
    assert scaled_quantity({"quantity": 2, "quantity_max": 3, "unit": "clove"}, 1, fr) == "2 à 3 gousses"
    assert scaled_quantity({"quantity": 2, "quantity_max": 3, "unit": "clove"}, 1, en) == "2 to 3 cloves"
    assert scaled_quantity({"quantity": None, "unit": ""}, 2, fr) == ""
    assert fr.minutes(75) == "1 h 15" and en.minutes(45) == "45 min"


def test_portions_are_bounded():
    assert public_links.portions(None, 6) == 6
    assert public_links.portions("abc", 6) == 6
    assert public_links.portions("0", 6) == 1
    assert public_links.portions("5000", 6) == 100


def test_throttle():
    clock = [0.0]
    throttle = Throttle(limit=2, window=60, now=lambda: clock[0])
    assert throttle.allow("ip") and throttle.allow("ip") and not throttle.allow("ip")
    assert throttle.allow("autre")
    clock[0] = 61
    assert throttle.allow("ip")


def test_public_pages_are_throttled(logged_client):
    c = logged_client
    link = share(c, "recipe", recipe(c)).json()
    c.app.state.public_throttle = Throttle(limit=1)
    assert c.get(f"/p/{token_of(link)}").status_code == 200
    assert c.get(f"/p/{token_of(link)}").status_code == 429


def test_throttled_page_says_so(logged_client):
    """Trop de visites : une page à part (429, Retry-After), jamais « Ce lien n'est plus actif »."""
    c = logged_client
    link = share(c, "recipe", recipe(c)).json()
    c.app.state.public_throttle = Throttle(limit=1)
    c.get(f"/p/{token_of(link)}")
    page = c.get(f"/p/{token_of(link)}")
    assert page.status_code == 429 and page.headers["retry-after"] == "60"
    assert "Trop de visites" in page.text and "plus actif" not in page.text
    assert page.headers["cache-control"] == "no-store" and "<script" not in page.text
    photo = c.get(f"/p/{token_of(link)}/photo")
    assert photo.status_code == 429 and photo.headers["retry-after"] == "60"


def test_refusal_reasons_are_logged_without_token(logged_client, settings, caplog):
    c = logged_client
    link = share(c, "recipe", recipe(c)).json()
    token = token_of(link)
    conn = connect(settings.db_path)
    row, reason = public_links.refusal(conn, token)
    assert reason is None and row["id"] == link["id"]
    assert public_links.refusal(conn, "court")[1] == "malformed"
    assert public_links.refusal(conn, "A" * 22)[1] == "unknown"
    with caplog.at_level("INFO", logger="popote.links"):
        assert c.get("/p/" + "B" * 22).status_code == 404
    assert "lien public refusé : unknown" in caplog.text and "B" * 22 not in caplog.text
    c.put("/api/admin/public-links", json={"enabled": False})
    assert public_links.refusal(conn, token)[1] == "links_disabled"
    conn.close()


def test_link_url_uses_public_url(tmp_path, caplog):
    """Le lien est bâti sur POPOTE_PUBLIC_URL ; créé depuis une autre adresse, le journal le signale."""
    from app.main import create_app
    from tests.conftest import TEST_SECRET_KEY, BrowserClient, make_settings

    settings = make_settings(tmp_path, POPOTE_DEV_USER=None, POPOTE_PUBLIC_URL="https://popote.exemple.org", POPOTE_SECRET_KEY=TEST_SECRET_KEY)
    with BrowserClient(create_app(settings), base_url="https://popote.exemple.org") as c:
        assert c.post("/api/auth/setup", json={"username": "camille", "name": "Camille", "password": "Cuillere-Verte-2026"}).status_code == 200
        with caplog.at_level("WARNING", logger="popote.links"):
            link = share(c, "recipe", recipe(c)).json()
        assert link["url"].startswith("https://popote.exemple.org/p/")
        assert "POPOTE_PUBLIC_URL" not in caplog.text
        rid = recipe(c)
        with caplog.at_level("WARNING", logger="popote.links"):
            other = c.post("/api/links", json={"kind": "recipe", "object_id": rid}, headers={"Host": "192.168.1.20:8000"})
        assert other.status_code == 201 and other.json()["url"].startswith("https://popote.exemple.org/p/")
        assert "POPOTE_PUBLIC_URL désigne popote.exemple.org" in caplog.text


def test_past_meal_gets_no_link(logged_client, settings):
    """Un repas passé depuis 7 jours est archivé : pas de lien qui ne répondrait plus."""
    c = logged_client
    home = c.post("/api/households", json={"name": "Chez nous"}).json()["id"]
    meal = c.post("/api/meals", json={"household_id": home, "title": "Repas d'essai", "day": "2099-06-15", "host_name": "Camille"}).json()["id"]
    conn = connect(settings.db_path)
    conn.execute("UPDATE shared_meals SET day = '2020-01-01' WHERE id = ?", (meal,))
    response = c.post("/api/links", json={"kind": "meal", "object_id": meal})
    assert response.status_code == 409 and response.json()["detail"]["code"] == "meal_archived"
    assert conn.execute("SELECT archived_at FROM shared_meals WHERE id = ?", (meal,)).fetchone()[0]
    conn.close()
