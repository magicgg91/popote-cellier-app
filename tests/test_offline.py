"""Données hors ligne : une requête rend ce que les routes de lecture renverraient. Données inventées."""

import io

from PIL import Image


def jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 60), (120, 30, 50)).save(out, "JPEG")
    return out.getvalue()


def household(client, name):
    return client.post("/api/households", json={"name": name}).json()["id"]


def test_offline_bundle(logged_client):
    c = logged_client
    first = household(c, "Chez nous")
    second = household(c, "Maison de campagne")
    place = c.post("/api/cellar/places", json={"household_id": first, "room": "Cave", "name": "Casier A", "kind": "grid", "rows": 2, "cols": 2}).json()["id"]
    wine = c.post("/api/cellar/items", json={
        "household_id": first, "type": "wine", "name": "Clos des Essais", "bottles": [{"place_id": place, "slot_row": 1, "slot_col": 1}],
    }).json()
    rice = c.post("/api/stock/products", json={"household_id": second, "name": "Riz", "unit": "kg", "lots": [{"quantity": 2}]}).json()
    soup = c.post("/api/recipes", json={
        "title": "Soupe d'essai", "tags": ["Hiver"], "ingredients": [{"name": "Poireau", "quantity": 2}],
    }).json()
    # Foyer affiché : la campagne pour le stock, chez nous pour la cave.
    c.get("/api/stock", params={"household": second})
    c.get("/api/cellar", params={"household": first})

    data = c.get("/api/offline", params={"day": "2026-12-06"}).json()
    entries = data["entries"]
    assert data["parts"] == ["cellar", "stock", "recipes"]
    assert data["counts"] == {"cellar": 1, "stock": 1, "recipes": 1}
    # Chaque entrée est la réponse de la route ; de quoi ouvrir l'appli, toujours.
    assert entries["/api/me"] == c.get("/api/me").json()
    assert entries["/api/me/tiles"] == c.get("/api/me/tiles").json()
    assert entries["/api/home"] == c.get("/api/home", params={"day": "2026-12-06"}).json()
    assert entries[f"/api/cellar/items/{wine['id']}"] == c.get(f"/api/cellar/items/{wine['id']}", params={"day": "2026-12-06"}).json()
    assert entries[f"/api/stock/products/{rice['id']}"]["quantity"] == 2
    assert entries[f"/api/cellar/places/{place}"] == c.get(f"/api/cellar/places/{place}").json()
    assert entries[f"/api/recipes/{soup['id']}"] == c.get(f"/api/recipes/{soup['id']}", params={"month": 12}).json()
    assert entries["/api/recipes/meta"] == c.get("/api/recipes/meta").json()
    # Une vue d'ensemble par foyer ; sans foyer, celui qui était affiché.
    assert {f"/api/cellar?household={first}", f"/api/cellar?household={second}", f"/api/stock?household={first}"} <= set(entries)
    assert entries["/api/stock"]["household"]["id"] == second
    assert entries["/api/cellar"]["household"]["id"] == first
    # Le foyer affiché n'a pas changé.
    assert c.get("/api/stock").json()["household"]["id"] == second
    assert c.get("/api/cellar").json()["household"]["id"] == first
    # Liste complète des recettes, avec de quoi filtrer sans réseau.
    listed = entries["/api/recipes#all"]["items"][0]
    assert listed["search"] == "soupe d'essai hiver poireau" and listed["created_at"]

    only = c.get("/api/offline", params={"parts": "recipes"}).json()
    assert only["parts"] == ["recipes"] and not any(key.startswith("/api/cellar") for key in only["entries"])
    assert c.get("/api/offline", params={"parts": "garage"}).status_code == 422
    assert c.get("/api/offline", params={"day": "demain"}).status_code == 422


def test_offline_follows_modules(logged_client):
    c = logged_client
    household(c, "Chez nous")
    c.put("/api/me/modules/cellar", json={"enabled": False})
    data = c.get("/api/offline").json()
    assert "cellar" not in data["parts"] and not any(key.startswith("/api/cellar") for key in data["entries"])


def test_offline_photos(logged_client):
    """Photos à garder si la personne le choisit : miniatures partout, grand format des recettes."""
    c = logged_client
    hid = household(c, "Chez nous")
    tea, soup = (c.post("/api/photos", content=jpeg(), headers={"content-type": "image/jpeg"}).json()["id"] for _ in range(2))
    c.post("/api/stock/products", json={"household_id": hid, "name": "Thé", "photo_id": tea})
    c.post("/api/recipes", json={"title": "Soupe d'essai", "photo_id": soup})
    data = c.get("/api/offline").json()
    assert data["photos"] == {"thumb": sorted([tea, soup]), "full": [soup]}
