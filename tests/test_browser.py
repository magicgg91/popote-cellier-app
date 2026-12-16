"""Nom de navigateur envoyé aux sites de recettes : contrôle, en-têtes cohérents, réglage admin."""

import httpx
import pytest

from app import browser, importer
from app.db import connect, migrate
from app.main import create_app
from tests.conftest import BrowserClient
from tests.test_auth import login, prod_settings, setup_admin

CHROME_WIN = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
EDGE_MAC = CHROME_WIN.replace("Windows NT 10.0; Win64; x64", "Macintosh; Intel Mac OS X 10_15_7") + " Edg/130.0.0.0"
ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
FIREFOX = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:133.0) Gecko/20100101 Firefox/133.0"
SAFARI_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
CHROME_IOS = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/131.0.6778.73 Mobile/15E148 Safari/604.1"


@pytest.fixture(autouse=True)
def _default_name(monkeypatch):
    monkeypatch.setattr(browser, "_custom", None)


@pytest.mark.parametrize("value, ok", [
    (CHROME_WIN, True),
    ("Navigat", False),
    ("x" * 201, False),
    (" " + CHROME_WIN, False),
    (CHROME_WIN + " ", False),
    ("Chrome\r\nX-Injected: 1", False),
    ("Navigateur é", False),
    (None, False),
])
def test_valid(value, ok):
    assert browser.valid(value) is ok


def test_client_hints_follow_the_name():
    assert browser.client_hints(CHROME_WIN) == {
        "sec-ch-ua": '"Chromium";v="131", "Google Chrome";v="131", "Not_A Brand";v="24"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    }
    edge = browser.client_hints(EDGE_MAC)
    assert edge["sec-ch-ua"].startswith('"Microsoft Edge";v="130", "Chromium";v="131"') and edge["sec-ch-ua-platform"] == '"macOS"'
    android = browser.client_hints(ANDROID)
    assert android["sec-ch-ua-mobile"] == "?1" and android["sec-ch-ua-platform"] == '"Android"'
    for other in (FIREFOX, SAFARI_IOS, CHROME_IOS):
        assert browser.client_hints(other) == {}


def test_headers_of_a_page_and_an_image():
    page = browser.headers(CHROME_WIN, "text/html,*/*;q=0.8")
    assert list(page)[:4] == ["sec-ch-ua", "sec-ch-ua-mobile", "sec-ch-ua-platform", "upgrade-insecure-requests"]
    assert page["user-agent"] == CHROME_WIN and page["accept"].startswith("text/html,application/xhtml+xml")
    assert (page["sec-fetch-site"], page["sec-fetch-mode"], page["sec-fetch-user"], page["sec-fetch-dest"]) == ("none", "navigate", "?1", "document")
    image = browser.headers(FIREFOX, "image/avif,image/webp,image/*;q=0.8")
    assert "sec-ch-ua" not in image and "upgrade-insecure-requests" not in image and "sec-fetch-user" not in image
    assert (image["accept"], image["sec-fetch-mode"], image["sec-fetch-dest"]) == ("image/avif,image/webp,image/*;q=0.8", "no-cors", "image")


def test_setting_saved_cleared_and_damaged(tmp_path):
    conn = connect(tmp_path / "db.sqlite3")
    migrate(conn)
    assert browser.load(conn) is None
    assert browser.save(conn, f"  {FIREFOX}  ") == FIREFOX and browser.custom() == FIREFOX
    with pytest.raises(ValueError):
        browser.save(conn, "a\nb-c-d-e-f")
    assert browser.custom() == FIREFOX
    assert browser.save(conn, "") is None and browser.custom() is None
    conn.execute("INSERT INTO app_settings (key, value) VALUES (?, ?)", (browser.SETTING_KEY, "abîmé\x01"))
    assert browser.load(conn) is None


def _capture(monkeypatch) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, headers={"content-type": "text/html"}, content=b"<html></html>")

    monkeypatch.setattr(importer, "transport", httpx.MockTransport(handler))
    monkeypatch.setattr(importer, "_resolve", lambda host, port: ["93.184.215.14"])
    return seen


def test_fetch_uses_the_chosen_name_for_recipe_pages_only(monkeypatch):
    seen = _capture(monkeypatch)
    importer.fetch("https://recettes.example/tarte", 10_000)
    assert seen[-1].headers["user-agent"] == importer.USER_AGENT and "sec-fetch-mode" not in seen[-1].headers
    monkeypatch.setattr(browser, "_custom", CHROME_WIN)
    importer.fetch("https://recettes.example/tarte", 10_000)
    assert seen[-1].headers["user-agent"] == CHROME_WIN
    assert seen[-1].headers["sec-ch-ua-platform"] == '"Windows"' and seen[-1].headers["sec-fetch-mode"] == "navigate"
    # Un service qui se présente sous son propre nom (Open Food Facts, boutiques de la cave) le garde.
    importer.fetch("https://api.example/produit", 10_000, user_agent="PopoteCellier/test (+contact)")
    assert seen[-1].headers["user-agent"] == "PopoteCellier/test (+contact)" and "sec-ch-ua" not in seen[-1].headers


def test_admin_browser_name_api(logged_client):
    assert logged_client.get("/api/admin/browser-name").json() == {"user_agent": None, "default": importer.USER_AGENT}
    saved = logged_client.put("/api/admin/browser-name", json={"user_agent": SAFARI_IOS})
    assert saved.status_code == 200 and saved.json()["user_agent"] == SAFARI_IOS
    assert browser.custom() == SAFARI_IOS
    bad = logged_client.put("/api/admin/browser-name", json={"user_agent": "Safari\nX: 1"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "browser_name_invalid"
    assert logged_client.put("/api/admin/browser-name", json={"user_agent": ""}).json()["user_agent"] is None
    entries = logged_client.get("/api/admin/audit").json()["entries"]
    details = [entry["detail"] for entry in entries if entry["action"] == "browser_name"]
    assert details == ["default", "custom"]
    assert all(SAFARI_IOS not in (entry["detail"] or "") for entry in entries)


def test_browser_name_is_for_admins_only(tmp_path):
    with BrowserClient(create_app(prod_settings(tmp_path))) as client:
        setup_admin(client)
        temporary = client.post("/api/admin/accounts", json={"username": "dominique"}).json()["temporary_password"]
        client.post("/auth/logout")
        login(client, "dominique", temporary)
        client.post("/api/auth/new-password", json={"password": "mot-de-passe-neuf"})
        assert client.get("/api/admin/browser-name").status_code == 403
        assert client.put("/api/admin/browser-name", json={"user_agent": FIREFOX}).status_code == 403
