"""Connexion : premier admin, mot de passe, double authentification, OIDC, sessions. Données inventées."""

import base64
import json
import time

import pytest

from app import accounts, auth, keys, totp
from app.db import connect, migrate
from app.main import create_app
from app.sealing import Sealer
from tests.conftest import BrowserClient, TEST_SECRET_KEY, add_user, make_settings

PASSWORD = "cuillere-en-bois"
ORIGIN = {"Origin": "http://testserver"}


def prod_settings(tmp_path, **env):
    base = {"POPOTE_DEV_USER": None, "POPOTE_PUBLIC_URL": "http://testserver", "POPOTE_SECRET_KEY": TEST_SECRET_KEY}
    return make_settings(tmp_path, **{**base, **env})


@pytest.fixture
def prod(tmp_path):
    with BrowserClient(create_app(prod_settings(tmp_path))) as client:
        yield client


def db(client):
    return connect(client.app.state.settings.db_path)


def setup_admin(client, username="camille", password=PASSWORD):
    response = client.post("/api/auth/setup", json={"username": username, "name": "Camille", "password": password})
    assert response.status_code == 200, response.text
    return response


def login(client, username="camille", password=PASSWORD):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def code_now(secret_b32: str, offset: int = 0) -> str:
    secret = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8))
    return totp.code(secret, totp.step_at(time.time()) + offset)


# --- Développement.


def test_api_requires_login(client):
    assert client.get("/api/me").status_code == 401


def test_dev_login_and_logout(client):
    response = client.get("/auth/login", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/"
    me = client.get("/api/me").json()
    assert me["user"]["name"] == "Camille" and me["user"]["username"] == "camille"
    assert me["user"]["is_admin"] is True
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/api/me").status_code == 401


def test_dev_login_unavailable_in_production(prod):
    response = prod.get("/auth/login", follow_redirects=False)
    assert response.headers["location"] == "/#/connexion"


def test_cross_site_writes_refused(logged_client):
    response = logged_client.patch("/api/me/settings", json={"theme": "dark"}, headers={"Origin": "https://ailleurs.example"})
    assert response.status_code == 403
    response = logged_client.patch("/api/me/settings", json={"theme": "dark"}, headers=ORIGIN)
    assert response.status_code == 200


# --- Premier lancement et mot de passe.


def test_first_launch_creates_admin_once(prod):
    status = prod.get("/api/auth/status").json()
    assert status == {"setup": True, "local_login": True, "oidc": None, "dev": False, "step": None}
    setup_admin(prod)
    me = prod.get("/api/me").json()["user"]
    assert (me["username"], me["is_admin"]) == ("camille", True)
    assert prod.get("/api/auth/status").json()["setup"] is False
    again = prod.post("/api/auth/setup", json={"username": "intrus", "password": PASSWORD})
    assert again.status_code == 409 and again.json()["detail"]["code"] == "setup_done"


@pytest.mark.parametrize(
    ("username", "password", "code"),
    [("c", PASSWORD, "username_invalid"), ("élodie", PASSWORD, "username_invalid"), ("camille", "court", "password_short")],
)
def test_setup_validation(prod, username, password, code):
    response = prod.post("/api/auth/setup", json={"username": username, "password": password})
    assert response.status_code == 422 and response.json()["detail"]["code"] == code


def test_password_login(prod):
    setup_admin(prod)
    prod.post("/auth/logout")
    assert login(prod, "camille", "mauvais-mot").json()["detail"]["code"] == "credentials"
    assert login(prod, "inconnu").json()["detail"]["code"] == "credentials"
    response = login(prod, "CAMILLE")  # majuscules ignorées
    assert response.status_code == 200 and response.json() == {"next": None}
    assert prod.get("/api/me").status_code == 200


def test_repeated_failures_block_the_username(prod):
    setup_admin(prod)
    prod.post("/auth/logout")
    for _ in range(5):
        assert login(prod, "camille", "mauvais-mot").status_code == 400
    response = login(prod, "camille")
    assert response.status_code == 429 and response.json()["detail"]["code"] == "blocked"


def test_temporary_password_must_be_changed(prod):
    setup_admin(prod)
    created = prod.post("/api/admin/accounts", json={"username": "dominique", "name": "Dominique"}, headers=ORIGIN).json()
    temporary = created["temporary_password"]
    prod.post("/auth/logout")
    assert login(prod, "dominique", temporary).json() == {"next": "password"}
    assert prod.get("/api/me").status_code == 401  # pas encore connecté
    assert prod.post("/api/auth/new-password", json={"password": "court"}).status_code == 422
    assert prod.post("/api/auth/new-password", json={"password": "nouveau-mot-de-passe"}).json() == {"next": None}
    assert prod.get("/api/me").json()["user"]["username"] == "dominique"
    prod.post("/auth/logout")
    assert login(prod, "dominique", temporary).status_code == 400
    assert login(prod, "dominique", "nouveau-mot-de-passe").json() == {"next": None}


def test_new_password_without_pending_login(prod):
    assert prod.post("/api/auth/new-password", json={"password": "nouveau-mot-de-passe"}).status_code == 401


def test_change_own_password_closes_other_sessions(tmp_path):
    app = create_app(prod_settings(tmp_path))
    with BrowserClient(app) as first, BrowserClient(app) as second:
        setup_admin(first)
        assert login(second, "camille").status_code == 200
        wrong = first.post("/api/me/password", json={"current": "faux-mot-de-passe", "password": "autre-mot-de-passe"})
        assert wrong.json()["detail"]["code"] == "current_invalid"
        ok = first.post("/api/me/password", json={"current": PASSWORD, "password": "autre-mot-de-passe"})
        assert ok.status_code == 200
        assert first.get("/api/me").status_code == 200  # la session en cours reste ouverte
        assert second.get("/api/me").status_code == 401


def test_disabled_account(prod):
    setup_admin(prod)
    conn = db(prod)
    uid = add_user(conn, "dominique", "Dominique", password=PASSWORD)
    prod.patch(f"/api/admin/accounts/{uid}", json={"active": False}, headers=ORIGIN)
    prod.post("/auth/logout")
    assert login(prod, "dominique").json()["detail"]["code"] == "disabled"


# --- Double authentification.


def test_totp_enable_login_and_recovery_code(prod):
    setup_admin(prod)
    start = prod.post("/api/me/totp/setup", json={"password": PASSWORD}).json()
    assert start["uri"].startswith("otpauth://totp/") and start["qr_svg"].startswith("<svg")
    assert prod.post("/api/me/totp/enable", json={"code": "000000"}).status_code in (400, 422)
    enabled = prod.post("/api/me/totp/enable", json={"code": code_now(start["secret"])}).json()
    codes = enabled["recovery_codes"]
    assert len(codes) == 10 and enabled["account"]["totp"] is True and enabled["account"]["recovery_left"] == 10

    prod.post("/auth/logout")
    assert login(prod).json() == {"next": "code"}
    assert prod.get("/api/me").status_code == 401
    assert prod.post("/api/auth/code", json={"code": "123456"}).json()["detail"]["code"] == "code_invalid"
    assert prod.post("/api/auth/code", json={"code": code_now(start["secret"], 1)}).json() == {"next": None}
    assert prod.get("/api/me").status_code == 200

    prod.post("/auth/logout")
    login(prod)
    assert prod.post("/api/auth/code", json={"code": codes[0].upper()}).json() == {"next": None}
    assert prod.get("/api/me/account").json()["recovery_left"] == 9
    prod.post("/auth/logout")
    login(prod)
    assert prod.post("/api/auth/code", json={"code": codes[0]}).status_code == 400  # usage unique


def test_totp_secret_is_sealed_in_database(prod):
    setup_admin(prod)
    start = prod.post("/api/me/totp/setup", json={"password": PASSWORD}).json()
    stored = db(prod).execute("SELECT totp_secret FROM users").fetchone()[0]
    assert start["secret"] not in stored


def test_totp_disable_needs_a_code(prod):
    setup_admin(prod)
    start = prod.post("/api/me/totp/setup", json={"password": PASSWORD}).json()
    codes = prod.post("/api/me/totp/enable", json={"code": code_now(start["secret"])}).json()["recovery_codes"]
    assert prod.post("/api/me/totp/disable", json={"code": "abcde-fghij"}).status_code == 400
    assert prod.post("/api/me/totp/disable", json={"code": codes[1]}).json()["totp"] is False
    prod.post("/auth/logout")
    assert login(prod).json() == {"next": None}


# --- Fournisseur OIDC.


class FakeOIDC:
    def __init__(self):
        self.claims = {}

    async def authorize_redirect(self, request, redirect_uri):
        from fastapi.responses import RedirectResponse

        return RedirectResponse(f"https://oidc.example/authorize?redirect_uri={redirect_uri}")

    async def authorize_access_token(self, request):
        return {"userinfo": dict(self.claims)}

    async def userinfo(self, token):
        return {"sub": self.claims["sub"], "name": self.claims.get("name", "")}


class FakeOAuth:
    def __init__(self, oidc):
        self.oidc = oidc


def save_oidc_secret(settings, value="secret-de-test"):
    conn = connect(settings.db_path)
    try:
        migrate(conn)
        keys.set_oidc_secret(conn, Sealer(settings.master_key()), value)
    finally:
        conn.close()


@pytest.fixture
def oidc(tmp_path, monkeypatch):
    fake = FakeOIDC()
    monkeypatch.setattr(auth.OidcClient, "get", lambda self, conn, sealer: FakeOAuth(fake))
    settings = prod_settings(tmp_path, POPOTE_OIDC="on", POPOTE_OIDC_ISSUER="https://oidc.example", POPOTE_OIDC_NAME="Maison")
    with BrowserClient(create_app(settings)) as client:
        client.fake = fake
        yield client


def oidc_login(client, **claims):
    client.post("/auth/logout")
    client.fake.claims = claims
    response = client.get("/auth/callback", follow_redirects=False)
    assert response.status_code == 303
    return response.headers["location"]


def test_oidc_client_uses_pkce_and_basic_secret_from_database(tmp_path):
    settings = prod_settings(tmp_path, POPOTE_OIDC="on", POPOTE_OIDC_ISSUER="https://oidc.exemple.fr")
    conn = connect(settings.db_path)
    migrate(conn)
    sealer = Sealer(settings.master_key())
    builder = auth.OidcClient(settings)
    assert builder.get(conn, sealer) is None  # pas encore de secret
    keys.set_oidc_secret(conn, sealer, "secret-un")
    client = builder.get(conn, sealer).oidc
    assert client.client_kwargs["code_challenge_method"] == "S256"
    assert client.client_kwargs["token_endpoint_auth_method"] == "client_secret_basic"
    assert client.client_secret == "secret-un"
    keys.set_oidc_secret(conn, sealer, "secret-deux")
    assert builder.get(conn, sealer).oidc.client_secret == "secret-deux"
    conn.close()


def test_oidc_button_hidden_until_secret_saved(tmp_path):
    env = {"POPOTE_OIDC": "on", "POPOTE_OIDC_ISSUER": "https://oidc.example", "POPOTE_OIDC_NAME": "Maison"}
    with BrowserClient(create_app(prod_settings(tmp_path, **env))) as client:
        assert client.get("/api/auth/status").json()["oidc"] is None
        assert client.get("/auth/oidc").status_code == 404
        setup_admin(client)
        status = client.get("/api/admin/secrets").json()
        assert status["master_key"] == "env"
        assert status["oidc"] == {
            "enabled": True, "name": "Maison", "issuer": "https://oidc.example", "client_id": "popote-cellier",
            "secret_set": False, "secret_hint": "",
        }
        saved = client.put("/api/admin/secrets/oidc", json={"secret": "un-secret-de-client-1234"}, headers=ORIGIN).json()
        assert saved["oidc"]["secret_set"] and saved["oidc"]["secret_hint"] == "1234"
        assert "un-secret-de-client" not in json.dumps(saved)
        assert client.get("/api/auth/status").json()["oidc"] == {"name": "Maison"}
        bad = client.put("/api/admin/secrets/oidc", json={"secret": "avec espace"}, headers=ORIGIN)
        assert bad.status_code == 422 and bad.json()["detail"]["code"] == "oidc_secret_invalid"
        removed = client.put("/api/admin/secrets/oidc", json={"secret": ""}, headers=ORIGIN).json()
        assert removed["oidc"]["secret_set"] is False


def test_oidc_secret_is_admin_only(tmp_path):
    with BrowserClient(create_app(prod_settings(tmp_path))) as client:
        setup_admin(client)
        add_user(db(client), "dominique", "Dominique", password=PASSWORD)
        client.post("/auth/logout")
        login(client, "dominique")
        assert client.get("/api/admin/secrets").status_code == 403
        assert client.put("/api/admin/secrets/oidc", json={"secret": "x" * 20}, headers=ORIGIN).status_code == 403


def test_oidc_only_needs_secret_in_database(tmp_path):
    env = {"POPOTE_OIDC": "on", "POPOTE_OIDC_ISSUER": "https://oidc.example", "POPOTE_LOCAL_LOGIN": "off"}
    with pytest.raises(SystemExit) as stop:
        create_app(prod_settings(tmp_path, **env))
    assert "POPOTE_LOCAL_LOGIN=on" in str(stop.value.code)
    save_oidc_secret(prod_settings(tmp_path, **env))
    with BrowserClient(create_app(prod_settings(tmp_path, **env))) as client:
        assert client.get("/api/auth/status").json()["oidc"] == {"name": "SSO"}


def test_oidc_off_by_default(prod):
    assert prod.get("/auth/oidc").status_code == 404
    assert prod.get("/auth/callback").status_code == 404


def link_oidc(client, sub, password=PASSWORD):
    """Mon compte › Relier au fournisseur : mot de passe redonné, puis retour du fournisseur."""
    response = client.post("/api/me/oidc/link", json={"password": password})
    assert response.json() == {"url": "/auth/oidc"}, response.text
    client.fake.claims = {"sub": sub, "preferred_username": "peu-importe"}
    return client.get("/auth/callback", follow_redirects=False).headers["location"]


def test_oidc_never_links_a_local_account_by_username(oidc):
    assert oidc.get("/api/auth/status").json()["oidc"] == {"name": "Maison"}
    start = oidc.get("/auth/oidc", follow_redirects=False)
    assert "redirect_uri=http://testserver/auth/callback" in start.headers["location"]
    setup_admin(oidc)
    # Une identité au même nom que l'admin ne prend pas son compte : elle devient une demande.
    assert oidc_login(oidc, sub="s-1", preferred_username="Camille", name="Camille") == "/#/connexion?oidc=request"
    assert oidc.get("/api/me").status_code == 401
    assert accounts.by_username(db(oidc), "camille")["oidc_sub"] is None


def test_oidc_link_from_my_account(oidc):
    setup_admin(oidc)
    assert oidc.post("/api/me/oidc/link", json={"password": "faux-mot-de-passe"}).json()["detail"]["code"] == "current_invalid"
    assert link_oidc(oidc, "s-1") == "/#/reglages/compte?oidc=linked"
    me = oidc.get("/api/me/account").json()
    assert me["oidc_linked"] is True and me["method"] == "password"  # la session en cours reste ouverte
    assert oidc.post("/api/me/oidc/link", json={"password": PASSWORD}).json()["detail"]["code"] == "oidc_linked"
    # Le compte relié entre même si son identifiant change chez le fournisseur.
    assert oidc_login(oidc, sub="s-1", preferred_username="camille.m") == "/"
    assert oidc.get("/api/me/account").json()["method"] == "oidc"
    # Une identité déjà reliée ne se relie pas à un second compte.
    conn = db(oidc)
    add_user(conn, "dominique", "Dominique", password=PASSWORD)
    oidc.post("/auth/logout")
    login(oidc, "dominique")
    assert link_oidc(oidc, "s-1") == "/#/reglages/compte?oidc=oidc_taken"
    actions = [row["action"] for row in conn.execute("SELECT action FROM audit_log ORDER BY id")]
    assert actions.count("oidc_linked") == 1


def test_oidc_link_needs_an_open_session_and_expires(oidc, monkeypatch):
    setup_admin(oidc)
    assert oidc.post("/api/me/oidc/link", json={"password": PASSWORD}).status_code == 200
    oidc.post("/auth/logout")
    oidc.fake.claims = {"sub": "s-1"}
    # Sans session (déconnecté entre-temps), la liaison ne se fait pas.
    assert oidc.get("/auth/callback", follow_redirects=False).headers["location"] == "/#/connexion?oidc=request"
    login(oidc, "camille")
    assert oidc.post("/api/me/oidc/link", json={"password": PASSWORD}).status_code == 200
    real = time.time
    monkeypatch.setattr(auth.time, "time", lambda: real() + auth.LINK_SECONDS + 1)
    assert oidc.get("/auth/callback", follow_redirects=False).headers["location"] == "/#/reglages/compte?oidc=expired"


def test_oidc_unknown_person_becomes_account_request(oidc):
    setup_admin(oidc)
    assert oidc_login(oidc, sub="s-9", preferred_username="Dominique", name="Dominique") == "/#/connexion?oidc=request"
    assert oidc_login(oidc, sub="s-9", preferred_username="Dominique") == "/#/connexion?oidc=pending"
    login(oidc, "camille")
    requests = oidc.get("/api/admin/accounts").json()["requests"]
    assert [(r["username"], r["name"]) for r in requests] == [("dominique", "Dominique")]
    accepted = oidc.post(f"/api/admin/requests/{requests[0]['id']}/accept", json={"username": "dominique", "name": "Dominique"})
    assert accepted.status_code == 201
    created = next(a for a in accepted.json()["accounts"] if a["username"] == "dominique")
    assert created["oidc_only"] and created["oidc_linked"] and not created["has_password"]
    assert oidc_login(oidc, sub="s-9", preferred_username="Dominique") == "/"
    assert oidc.get("/api/me").json()["user"]["username"] == "dominique"


def test_oidc_refused_request_is_remembered(oidc):
    setup_admin(oidc)
    oidc_login(oidc, sub="s-8", preferred_username="intrus")
    login(oidc, "camille")
    request_id = oidc.get("/api/admin/accounts").json()["requests"][0]["id"]
    assert oidc.post(f"/api/admin/requests/{request_id}/refuse").json()["requests"] == []
    assert oidc_login(oidc, sub="s-8", preferred_username="intrus") == "/#/connexion?oidc=request_refused"


def test_oidc_only_account_refuses_password(oidc):
    setup_admin(oidc)
    conn = db(oidc)
    uid = add_user(conn, "dominique", "Dominique", password=PASSWORD)
    oidc.patch(f"/api/admin/accounts/{uid}", json={"oidc_only": True}, headers=ORIGIN)
    oidc.post("/auth/logout")
    response = login(oidc, "dominique")
    assert response.status_code == 403 and response.json()["detail"]["code"] == "oidc_only"


def test_oidc_always_asks_popote_code(oidc):
    setup_admin(oidc)
    start = oidc.post("/api/me/totp/setup", json={"password": PASSWORD}).json()
    oidc.post("/api/me/totp/enable", json={"code": code_now(start["secret"])})
    link_oidc(oidc, "s-1")
    assert oidc_login(oidc, sub="s-1", preferred_username="camille") == "/#/connexion?step=code"
    assert oidc.get("/api/auth/status").json()["step"] == "code"
    assert oidc.post("/api/auth/code", json={"code": code_now(start["secret"], 1)}).json() == {"next": None}
    # Même si le fournisseur dit avoir fait une double authentification.
    assert oidc_login(oidc, sub="s-1", preferred_username="camille", amr=["pwd", "mfa"]) == "/#/connexion?step=code"


def test_local_login_off_closes_password_sessions(tmp_path, monkeypatch):
    env = {"POPOTE_OIDC": "on", "POPOTE_OIDC_ISSUER": "https://oidc.example"}
    with BrowserClient(create_app(prod_settings(tmp_path, **env))) as client:
        setup_admin(client)
        cookie = client.cookies.get("popote_session")
    save_oidc_secret(prod_settings(tmp_path, **env))
    with BrowserClient(create_app(prod_settings(tmp_path, POPOTE_LOCAL_LOGIN="off", **env))) as client:
        client.cookies.set("popote_session", cookie)
        assert client.get("/api/me").status_code == 401
        assert login(client, "camille").json()["detail"]["code"] == "local_login_off"


def test_unlink_oidc(oidc):
    setup_admin(oidc)
    link_oidc(oidc, "s-1")
    oidc_login(oidc, sub="s-1", preferred_username="camille")
    uid = oidc.get("/api/me").json()["user"]["id"]
    oidc.post("/auth/logout")
    login(oidc, "camille")
    assert oidc.delete(f"/api/admin/accounts/{uid}/oidc").status_code == 200
    assert accounts.get(db(oidc), uid)["oidc_sub"] is None
