import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def make_settings(tmp_path, **env):
    base = {"DATA_DIR": str(tmp_path), "AUTH_DEV_USER": "Camille"}
    base.update(env)
    return Settings.from_env({k: v for k, v in base.items() if v is not None})


@pytest.fixture
def settings(tmp_path):
    return make_settings(tmp_path)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), base_url="http://testserver") as test_client:
        yield test_client


@pytest.fixture
def logged_client(client):
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code == 303
    return client
