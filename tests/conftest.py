import pytest
from fastapi.testclient import TestClient

from app import accounts
from app.config import Settings
from app.main import create_app


class BrowserClient(TestClient):
    """Client d'essai qui se présente comme la page de l'application : en-tête Origin du site."""

    def __init__(self, app, base_url="http://testserver", **kwargs):
        super().__init__(app, base_url=base_url, **kwargs)
        self.headers.setdefault("Origin", base_url)


# Clé de test inventée (32 octets en base64), jamais une vraie clé.
TEST_SECRET_KEY = "dGVzdC1jbGUtcG9wb3RlLWNlbGxpZXItMzItb2N0ZXQ="


def make_settings(tmp_path, **env):
    base = {"DATA_DIR": str(tmp_path), "POPOTE_DEV_USER": "Camille"}
    base.update(env)
    return Settings.from_env({k: v for k, v in base.items() if v is not None})


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def client(settings):
    with BrowserClient(create_app(settings)) as test_client:
        yield test_client


@pytest.fixture
def logged_client(client):
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code == 303
    return client


def add_user(conn, username, name="", admin=None, password=None):
    """Compte d'essai ; par défaut admin seulement s'il est le premier, comme au premier lancement."""
    is_admin = accounts.count(conn) == 0 if admin is None else admin
    return accounts.create(conn, username, name, is_admin=is_admin, password=password)
