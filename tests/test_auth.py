from fastapi.testclient import TestClient

from app import auth
from app.main import create_app
from tests.conftest import make_settings


def test_api_requires_login(client):
    assert client.get("/api/me").status_code == 401


def test_dev_login_and_logout(client):
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"
    me = client.get("/api/me").json()
    assert me["user"]["name"] == "Camille"
    assert me["user"]["is_admin"] is True
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/api/me").status_code == 401


def test_no_identity_provider(tmp_path):
    settings = make_settings(tmp_path, AUTH_DEV_USER="")
    with TestClient(create_app(settings)) as client:
        assert client.get("/auth/login").status_code == 503


def test_cross_site_writes_refused(logged_client):
    response = logged_client.patch("/api/me/settings", json={"theme": "dark"}, headers={"Origin": "https://ailleurs.example"})
    assert response.status_code == 403
    response = logged_client.patch("/api/me/settings", json={"theme": "dark"}, headers={"Origin": "http://testserver"})
    assert response.status_code == 200


def test_identity_from_claims():
    identity = auth.identity_from_claims(
        {"sub": "abc", "preferred_username": "cam", "name": "Camille", "email": "c@example.org", "groups": "famille"}
    )
    assert identity.subject == "abc" and identity.groups == ("famille",)


class FakeOIDC:
    def __init__(self, claims, userinfo):
        self.claims, self.extra = claims, userinfo

    async def authorize_redirect(self, request, redirect_uri):
        from fastapi.responses import RedirectResponse

        return RedirectResponse(f"https://auth.example/authorize?redirect_uri={redirect_uri}")

    async def authorize_access_token(self, request):
        return {"userinfo": self.claims}

    async def userinfo(self, token):
        return self.extra


class FakeOAuth:
    def __init__(self, oidc):
        self.oidc = oidc


def oidc_client(tmp_path, monkeypatch, claims, userinfo, **env):
    settings = make_settings(
        tmp_path,
        AUTH_DEV_USER="",
        OIDC_ISSUER="https://auth.example",
        OIDC_CLIENT_ID="popote",
        OIDC_CLIENT_SECRET="secret-de-test",
        APP_URL="https://popote.example",
        **env,
    )
    monkeypatch.setattr(auth, "build_oauth", lambda s: FakeOAuth(FakeOIDC(claims, userinfo)))
    return TestClient(create_app(settings), base_url="https://popote.example")


def test_oidc_login_uses_userinfo_groups(tmp_path, monkeypatch):
    client = oidc_client(
        tmp_path, monkeypatch, {"sub": "u1", "name": "Camille"}, {"groups": ["famille", "popote-admins"]},
        OIDC_ADMIN_GROUP="popote-admins",
    )
    with client:
        redirect = client.get("/auth/login", follow_redirects=False)
        assert "redirect_uri=https://popote.example/auth/callback" in redirect.headers["location"]
        assert client.get("/auth/callback", follow_redirects=False).status_code == 303
        me = client.get("/api/me").json()
        assert me["user"]["name"] == "Camille" and me["user"]["is_admin"] is True


def test_oidc_allowed_groups(tmp_path, monkeypatch):
    client = oidc_client(
        tmp_path, monkeypatch, {"sub": "u2"}, {"groups": ["invites"]}, OIDC_ALLOWED_GROUPS="famille, amis"
    )
    with client:
        assert client.get("/auth/callback").status_code == 403
        assert client.get("/api/me").status_code == 401


def test_oidc_requires_complete_configuration(tmp_path):
    import pytest

    settings = make_settings(tmp_path, AUTH_DEV_USER="", OIDC_ISSUER="https://auth.example")
    with pytest.raises(RuntimeError):
        create_app(settings)


def test_oidc_client_uses_pkce_and_basic_secret(tmp_path):
    from app.auth import build_oauth
    from tests.conftest import make_settings

    settings = make_settings(
        tmp_path, AUTH_DEV_USER=None, APP_URL="https://popote.exemple.fr",
        OIDC_ISSUER="https://oidc.exemple.fr", OIDC_CLIENT_ID="popote", OIDC_CLIENT_SECRET="secret",
    )
    kwargs = build_oauth(settings).oidc.client_kwargs
    assert kwargs["code_challenge_method"] == "S256"
    assert kwargs["token_endpoint_auth_method"] == "client_secret_basic"
