def test_change_settings(logged_client):
    response = logged_client.patch("/api/me/settings", json={"theme": "dark", "accent": "plum", "language": "en", "onboarded": True})
    assert response.status_code == 200
    assert response.json()["settings"] == {"theme": "dark", "accent": "plum", "language": "en", "onboarded": True, "show_nutrition": False}


def test_graphite_accent(logged_client):
    response = logged_client.patch("/api/me/settings", json={"accent": "graphite"})
    assert response.status_code == 200
    assert response.json()["settings"]["accent"] == "graphite"


def test_invalid_settings(logged_client):
    assert logged_client.patch("/api/me/settings", json={"accent": "fluo"}).status_code == 422
    assert logged_client.patch("/api/me/settings", json={"theme": "rose"}).status_code == 422
    assert logged_client.patch("/api/me/settings", json={"colour": "x"}).status_code == 422
    assert logged_client.patch("/api/me/settings", json={"language": "de"}).status_code == 422


def test_modules(logged_client, monkeypatch):
    from app import users

    monkeypatch.setitem(users.MODULES, "garden", False)
    response = logged_client.put("/api/me/modules/recipes", json={"enabled": False})
    assert response.status_code == 200
    assert response.json()["modules"][0] == {"id": "recipes", "available": True, "allowed": True, "enabled": False}
    assert logged_client.put("/api/me/modules/garden", json={"enabled": True}).status_code == 409
    assert logged_client.put("/api/me/modules/garage", json={"enabled": True}).status_code == 404


def test_about(logged_client):
    from app import __version__

    about = logged_client.get("/api/about").json()
    assert about["version"] == __version__ and about["license"] == "Apache-2.0" and about["build"]
    assert about["project_url"].startswith("https://github.com/")


def test_stock_locations_in_the_browser_language(logged_client):
    household = logged_client.post("/api/households", json={"name": "Our home"}).json()["id"]
    view = logged_client.get("/api/stock", params={"household": household}, headers={"Accept-Language": "en-GB,en;q=0.9"}).json()
    assert [loc["name"] for loc in view["locations"]][:2] == ["Fridge", "Freezer"]
