"""En-têtes de sécurité, contrôle d'origine et compression."""

from fastapi.testclient import TestClient

from app.main import create_app
from tests.conftest import TEST_SECRET_KEY, BrowserClient, make_settings


def test_security_headers_on_pages_and_api(client):
    for path in ("/", "/js/app.js", "/api/health"):
        headers = client.get(path).headers
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"
        assert headers["x-frame-options"] == "DENY"
        assert headers["referrer-policy"] == "same-origin"
        assert "camera=(self)" in headers["permissions-policy"]
    # Sans HTTPS public, pas de HSTS : le navigateur s'en souviendrait pour un site en HTTP.
    assert "strict-transport-security" not in client.get("/").headers


def test_hsts_with_https_public_url(tmp_path):
    settings = make_settings(tmp_path, POPOTE_DEV_USER=None, POPOTE_PUBLIC_URL="https://popote.example", POPOTE_SECRET_KEY=TEST_SECRET_KEY)
    with BrowserClient(create_app(settings), base_url="https://popote.example") as client:
        assert client.get("/api/health").headers["strict-transport-security"] == "max-age=31536000"


def test_public_pages_keep_their_own_policy(client):
    # Une page /p/ inconnue répond avec ses propres en-têtes, plus stricts.
    response = client.get("/p/inconnu")
    assert "default-src 'none'" in response.headers["content-security-policy"]


def test_write_without_origin_is_refused(settings):
    with TestClient(create_app(settings)) as bare:
        bare.get("/auth/login", follow_redirects=False)
        refused = bare.patch("/api/me/settings", json={"theme": "dark"})
        assert refused.status_code == 403
        # Un navigateur qui n'envoie pas Origin dit tout de même d'où vient l'appel.
        same_site = bare.patch("/api/me/settings", json={"theme": "dark"}, headers={"Sec-Fetch-Site": "same-origin"})
        assert same_site.status_code == 200
        cross = bare.patch("/api/me/settings", json={"theme": "dark"}, headers={"Sec-Fetch-Site": "cross-site"})
        assert cross.status_code == 403
        # Les lectures ne sont pas concernées.
        assert bare.get("/api/me").status_code == 200


def test_text_is_compressed(client):
    response = client.get("/js/app.js", headers={"Accept-Encoding": "gzip"})
    assert response.headers["content-encoding"] == "gzip"


def test_robots_refuse_indexing(client):
    response = client.get("/robots.txt")
    assert response.status_code == 200
    assert "Disallow: /" in response.text
