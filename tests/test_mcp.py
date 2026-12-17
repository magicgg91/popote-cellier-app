"""Porte MCP : OAuth 2.1 (inscription, CIMD, PKCE, jetons), écran « Autoriser », outils et journal.
Comptes, recettes, produits et bouteilles inventés."""

import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlsplit

import pytest

from app import accounts, cellar, households, mcp_auth, recipe_cellar, recipes, stock
from app.db import connect
from app.main import create_app
from tests.conftest import TEST_SECRET_KEY, BrowserClient, add_user, make_settings

REDIRECT = "https://claude.ai/api/mcp/auth_callback"


@pytest.fixture
def mcp_settings(tmp_path):
    return make_settings(tmp_path, POPOTE_MCP="on")


@pytest.fixture
def client(mcp_settings):
    with BrowserClient(create_app(mcp_settings), base_url="http://testserver") as test_client:
        test_client.get("/auth/login", follow_redirects=False)
        yield test_client


def db(client):
    return connect(client.app.state.settings.db_path)


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def register(client, uris=(REDIRECT,), name="Claude"):
    return client.post("/oauth/register", json={"client_name": name, "redirect_uris": list(uris), "token_endpoint_auth_method": "none"})


def authorize(client, client_id, challenge, state="xyz", redirect=REDIRECT):
    response = client.get("/oauth/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "resource": "http://testserver/mcp",
    }, follow_redirects=False)
    return response


def connect_assistant(client, access="read", modules=("recipes", "planning", "cellar", "stock")):
    """Parcours complet : inscription, accord, échange du code. Renvoie les jetons."""
    client_id = register(client).json()["client_id"]
    verifier, challenge = pkce()
    response = authorize(client, client_id, challenge)
    assert response.status_code == 303 and response.headers["location"].startswith("/#/autoriser/")
    request_id = response.headers["location"].rsplit("/", 1)[1]
    approved = client.post(f"/api/mcp/requests/{request_id}/approve", json={"access": access, "modules": list(modules)})
    assert approved.status_code == 200, approved.text
    back = urlsplit(approved.json()["redirect"])
    query = parse_qs(back.query)
    assert f"{back.scheme}://{back.netloc}{back.path}" == REDIRECT and query["state"] == ["xyz"] and query["iss"] == ["http://testserver"]
    tokens = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": query["code"][0], "code_verifier": verifier,
        "redirect_uri": REDIRECT, "client_id": client_id,
    })
    assert tokens.status_code == 200, tokens.text
    return {**tokens.json(), "client_id": client_id}


def rpc(client, token, method, params=None, id_=1):
    body = {"jsonrpc": "2.0", "id": id_, "method": method}
    if params is not None:
        body["params"] = params
    return client.post("/mcp", json=body, headers={"Authorization": f"Bearer {token}"})


def call(client, token, tool, **arguments):
    response = rpc(client, token, "tools/call", {"name": tool, "arguments": arguments})
    assert response.status_code == 200, response.text
    return response.json()["result"]


# --- Porte fermée, découverte.


@pytest.fixture
def closed(tmp_path):
    """Application sans POPOTE_MCP (le client de ce fichier a la porte ouverte)."""
    with BrowserClient(create_app(make_settings(tmp_path / "closed")), base_url="http://testserver") as test_client:
        test_client.get("/auth/login", follow_redirects=False)
        yield test_client


def test_closed_without_setting(closed):
    logged_client = closed
    for path in ("/.well-known/oauth-authorization-server", "/.well-known/oauth-protected-resource", "/oauth/authorize"):
        assert logged_client.get(path).status_code == 404
    assert logged_client.post("/mcp", json={}).status_code == 404
    assert logged_client.get("/api/mcp/connections").json() == {"enabled": False, "address": None, "connections": [], "modules": []}


def test_discovery(client):
    server = client.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == "http://testserver" and server["code_challenge_methods_supported"] == ["S256"]
    assert server["client_id_metadata_document_supported"] is True
    resource = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resource["resource"] == "http://testserver/mcp" and resource["authorization_servers"] == ["http://testserver"]
    unauthorized = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert unauthorized.status_code == 401
    assert 'resource_metadata="http://testserver/.well-known/oauth-protected-resource/mcp"' in unauthorized.headers["www-authenticate"]


# --- Inscription et adresses de retour.


def test_redirect_rules():
    sites = ("claude.ai", "claude.com")
    assert mcp_auth.redirect_allowed(sites, "https://claude.ai/api/mcp/auth_callback")
    assert mcp_auth.redirect_allowed(sites, "https://app.claude.com/cb")
    assert mcp_auth.redirect_allowed(sites, "http://localhost:6274/oauth/callback")
    assert mcp_auth.redirect_allowed(sites, "http://127.0.0.1:33418/cb")
    for bad in ("http://claude.ai/cb", "https://evilclaude.ai/cb", "https://claude.ai.evil.fr/cb", "https://claude.ai/cb#x",
                "https://user@claude.ai/cb", "javascript:alert(1)", "https://exemple.fr/cb"):
        assert not mcp_auth.redirect_allowed(sites, bad), bad


def test_register_refuses_other_sites_and_secrets(client):
    assert register(client).status_code == 201
    assert register(client, uris=("https://exemple.fr/cb",)).json()["error"] == "invalid_redirect_uri"
    assert client.post("/oauth/register", json={"redirect_uris": [REDIRECT], "token_endpoint_auth_method": "client_secret_basic"}).status_code == 400
    # Cross-origin : appelé par l'assistant, pas refusé par le contrôle d'origine des pages.
    assert client.post("/oauth/register", json={"redirect_uris": [REDIRECT]}, headers={"Origin": "https://claude.ai"}).status_code == 201


def test_cimd_client(client, monkeypatch):
    url = "https://claude.ai/oauth/mcp-oauth-client-metadata"
    monkeypatch.setattr(mcp_auth, "fetch_document", lambda u: {"client_id": u, "client_name": "Claude", "redirect_uris": [REDIRECT]})
    _, challenge = pkce()
    response = authorize(client, url, challenge)
    assert response.status_code == 303
    request_id = response.headers["location"].rsplit("/", 1)[1]
    shown = client.get(f"/api/mcp/requests/{request_id}").json()
    assert shown["client"] == {"name": "Claude", "verified": True} and shown["redirect_host"] == "claude.ai"
    # Un document d'un autre site n'est même pas lu.
    called = []
    monkeypatch.setattr(mcp_auth, "fetch_document", lambda u: called.append(u) or {})
    assert authorize(client, "https://exemple.fr/client.json", challenge).status_code == 400 and called == []
    # Un document qui ne se nomme pas lui-même est refusé.
    monkeypatch.setattr(mcp_auth, "fetch_document", lambda u: {"client_id": "autre", "redirect_uris": [REDIRECT]})
    assert authorize(client, url, challenge).json()["error"] == "invalid_client"


def test_authorize_errors(client):
    client_id = register(client).json()["client_id"]
    _, challenge = pkce()
    # Adresse de retour inconnue : aucune redirection.
    assert authorize(client, client_id, challenge, redirect="https://claude.ai/autre").status_code == 400
    # Sans PKCE S256 : l'erreur repart chez l'assistant, avec son state.
    response = client.get("/oauth/authorize", params={"response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "state": "s1"}, follow_redirects=False)
    assert response.status_code == 302
    query = parse_qs(urlsplit(response.headers["location"]).query)
    assert query["error"] == ["invalid_request"] and query["state"] == ["s1"]


# --- Accord de la personne.


def test_approve_and_refuse(client):
    client_id = register(client).json()["client_id"]
    _, challenge = pkce()
    request_id = authorize(client, client_id, challenge).headers["location"].rsplit("/", 1)[1]
    shown = client.get(f"/api/mcp/requests/{request_id}").json()
    assert shown["client"] == {"name": "Claude", "verified": False} and shown["proof"] == "none"
    assert shown["modules"] == ["recipes", "planning", "cellar", "stock"]
    # Un module inconnu ou absent est refusé ; aucun module non plus.
    assert client.post(f"/api/mcp/requests/{request_id}/approve", json={"access": "read", "modules": ["meals"]}).status_code == 422
    assert client.post(f"/api/mcp/requests/{request_id}/approve", json={"access": "read", "modules": []}).status_code == 422
    refused = client.post(f"/api/mcp/requests/{request_id}/refuse").json()["redirect"]
    assert parse_qs(urlsplit(refused).query)["error"] == ["access_denied"]
    assert client.get(f"/api/mcp/requests/{request_id}").status_code == 404


def test_password_and_code_required(tmp_path):
    settings = make_settings(tmp_path, POPOTE_MCP="on", POPOTE_DEV_USER=None, POPOTE_PUBLIC_URL="http://testserver", POPOTE_SECRET_KEY=TEST_SECRET_KEY)
    conn = connect(settings.db_path)
    with BrowserClient(create_app(settings), base_url="http://testserver") as c:
        add_user(conn, "camille", "Camille", password="cuillere-en-bois-42")
        assert c.post("/api/auth/login", json={"username": "camille", "password": "cuillere-en-bois-42"}).json() == {"next": None}
        client_id = register(c).json()["client_id"]
        _, challenge = pkce()
        request_id = authorize(c, client_id, challenge).headers["location"].rsplit("/", 1)[1]
        assert c.get(f"/api/mcp/requests/{request_id}").json()["proof"] == "password"
        body = {"access": "read", "modules": ["recipes"]}
        assert c.post(f"/api/mcp/requests/{request_id}/approve", json={**body, "password": "faux"}).json()["detail"]["code"] == "credentials"
        assert c.post(f"/api/mcp/requests/{request_id}/approve", json={**body, "password": "cuillere-en-bois-42"}).status_code == 200


def test_oidc_session_confirms_by_oidc(tmp_path, monkeypatch):
    from app import auth
    from tests.test_auth import FakeOAuth, FakeOIDC, link_oidc, oidc_login, prod_settings, setup_admin

    fake = FakeOIDC()
    monkeypatch.setattr(auth.OidcClient, "get", lambda self, conn, sealer: FakeOAuth(fake))
    settings = prod_settings(tmp_path, POPOTE_MCP="on", POPOTE_OIDC="on", POPOTE_OIDC_ISSUER="https://oidc.example")
    with BrowserClient(create_app(settings), base_url="http://testserver") as c:
        c.fake = fake
        setup_admin(c)  # compte créé avec un mot de passe, puis relié au fournisseur
        link_oidc(c, "s-1")
        assert oidc_login(c, sub="s-1", preferred_username="camille") == "/"
        client_id = register(c).json()["client_id"]
        _, challenge = pkce()
        request_id = authorize(c, client_id, challenge).headers["location"].rsplit("/", 1)[1]
        shown = c.get(f"/api/mcp/requests/{request_id}").json()
        assert shown["proof"] == "oidc" and shown["fresh"] is True
        approved = c.post(f"/api/mcp/requests/{request_id}/approve", json={"access": "read", "modules": ["recipes"]})
        assert approved.status_code == 200, approved.text


def test_token_exchange_rules(client):
    client_id = register(client).json()["client_id"]
    verifier, challenge = pkce()
    request_id = authorize(client, client_id, challenge).headers["location"].rsplit("/", 1)[1]
    code = parse_qs(urlsplit(client.post(f"/api/mcp/requests/{request_id}/approve", json={"access": "read", "modules": ["recipes"]}).json()["redirect"]).query)["code"][0]
    bad = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "code_verifier": "x" * 50, "client_id": client_id})
    assert bad.status_code == 400 and bad.json()["error"] == "invalid_grant"
    # Code à usage unique : même avec le bon vérificateur, c'est fini (la connexion est retirée).
    again = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "client_id": client_id})
    assert again.json()["error"] == "invalid_grant"
    assert client.get("/api/mcp/connections").json()["connections"] == []


def test_refresh_rotation_and_revoke(client):
    tokens = connect_assistant(client)
    assert rpc(client, tokens["access_token"], "ping").json()["result"] == {}
    renewed = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": tokens["client_id"]}).json()
    assert renewed["access_token"] != tokens["access_token"]
    # L'ancien jeton de renouvellement ne sert plus.
    old = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"], "client_id": tokens["client_id"]})
    assert old.json()["error"] == "invalid_grant"
    assert client.post("/oauth/revoke", data={"token": renewed["refresh_token"]}).status_code == 200
    assert rpc(client, renewed["access_token"], "ping").status_code == 401


def test_tokens_are_hashed(client):
    tokens = connect_assistant(client)
    conn = db(client)
    hashes = {row["hash"] for row in conn.execute("SELECT hash FROM mcp_tokens")}
    assert tokens["access_token"] not in hashes and mcp_auth.digest(tokens["access_token"]) in hashes


def test_connection_cut(client):
    tokens = connect_assistant(client)
    listed = client.get("/api/mcp/connections").json()
    assert listed["enabled"] and listed["address"] == "http://testserver/mcp"
    assert listed["connections"][0]["client"]["name"] == "Claude" and listed["connections"][0]["access"] == "read"
    connection_id = listed["connections"][0]["id"]
    # Changement d'« époque » du compte (mot de passe changé) : l'assistant est déconnecté.
    conn = db(client)
    conn.execute("UPDATE users SET auth_epoch = auth_epoch + 1")
    assert rpc(client, tokens["access_token"], "ping").status_code == 401
    # La session de la page tombe aussi ; une fois reconnectée, la connexion n'est plus là.
    client.get("/auth/login", follow_redirects=False)
    assert client.delete(f"/api/mcp/connections/{connection_id}").status_code == 404


def test_disconnect(client):
    first, second = connect_assistant(client), connect_assistant(client)
    connections = client.get("/api/mcp/connections").json()["connections"]
    assert len(connections) == 2
    assert len(client.delete(f"/api/mcp/connections/{connections[0]['id']}").json()["connections"]) == 1
    assert client.delete("/api/mcp/connections").json()["connections"] == []
    for tokens in (first, second):
        assert rpc(client, tokens["access_token"], "ping").status_code == 401


def test_update_connection(client):
    tokens = connect_assistant(client)
    token = tokens["access_token"]
    tool_names = lambda: {t["name"] for t in rpc(client, token, "tools/list").json()["result"]["tools"]}
    assert "add_recipe" not in tool_names()
    listed = client.get("/api/mcp/connections").json()
    assert listed["modules"] == ["recipes", "planning", "cellar", "stock"]
    connection_id = listed["connections"][0]["id"]
    # Passage en écriture, recettes seulement : effet immédiat, même jeton.
    changed = client.put(f"/api/mcp/connections/{connection_id}", json={"access": "write", "modules": ["recipes"]})
    assert changed.status_code == 200, changed.text
    assert changed.json()["connections"][0]["access"] == "write" and changed.json()["connections"][0]["modules"] == ["recipes"]
    assert tool_names() == {"search", "list_recipes", "read_recipe", "add_recipe", "read_recipe_url", "import_recipe_url", "set_recipe_photo"}
    # Retour en lecture seule.
    client.put(f"/api/mcp/connections/{connection_id}", json={"access": "read", "modules": ["recipes", "stock"]})
    assert "add_recipe" not in tool_names() and "list_stock" in tool_names()
    # Refus : aucun module, module inconnu, doublon, accès inconnu, connexion absente.
    for body in ({"access": "read", "modules": []}, {"access": "read", "modules": ["meals"]},
                 {"access": "read", "modules": ["recipes", "recipes"]}):
        refused = client.put(f"/api/mcp/connections/{connection_id}", json=body)
        assert refused.status_code == 422 and refused.json()["detail"]["code"] == "modules_invalid"
    assert client.put(f"/api/mcp/connections/{connection_id}", json={"access": "admin", "modules": ["recipes"]}).status_code == 422
    assert client.put("/api/mcp/connections/999", json={"access": "read", "modules": ["recipes"]}).status_code == 404


def test_update_connection_of_someone_else(client):
    conn = db(client)
    other = add_user(conn, "basile", "Basile", admin=False)
    connection_id = conn.execute(
        "INSERT INTO mcp_connections (user_id, client_id, client_name, name_source, redirect_host, access, modules, auth_epoch)"
        " VALUES (?, 'pc_x', 'Claude', 'declared', 'claude.ai', 'read', '[\"recipes\"]', 0)",
        (other,),
    ).lastrowid
    assert client.put(f"/api/mcp/connections/{connection_id}", json={"access": "write", "modules": ["recipes"]}).status_code == 404
    assert conn.execute("SELECT access FROM mcp_connections WHERE id = ?", (connection_id,)).fetchone()[0] == "read"


def test_admin_grant(client):
    conn = db(client)
    other = add_user(conn, "basile", "Basile", admin=False)
    accounts_view = client.get("/api/admin/accounts").json()["accounts"]
    assert next(a for a in accounts_view if a["id"] == other)["modules"]["assistants"] is True
    # Les connexions d'un compte tombent quand l'admin retire l'accès.
    conn.execute(
        "INSERT INTO mcp_connections (user_id, client_id, client_name, name_source, redirect_host, access, modules, auth_epoch)"
        " VALUES (?, 'pc_x', 'Claude', 'declared', 'claude.ai', 'read', '[\"recipes\"]', 0)",
        (other,),
    )
    view = client.put(f"/api/admin/accounts/{other}/modules/assistants", json={"allowed": False}).json()
    assert next(a for a in view["accounts"] if a["id"] == other)["modules"]["assistants"] is False
    assert conn.execute("SELECT COUNT(*) FROM mcp_connections WHERE user_id = ?", (other,)).fetchone()[0] == 0
    assert not mcp_auth.assistants_allowed(conn, other)


def test_admin_grant_hidden_without_setting(closed):
    accounts_view = closed.get("/api/admin/accounts").json()["accounts"]
    assert "assistants" not in accounts_view[0]["modules"]


# --- Outils.


@pytest.fixture
def home(client):
    conn = db(client)
    me = accounts.by_username(conn, "camille")["id"]
    hid = households.create(conn, me, "Chez nous")
    tart = recipes.save_recipe(conn, me, {"title": "Tarte aux poireaux", "category": "main", "servings": 4, "ingredients": [
        {"name": "poireaux", "quantity": 3, "unit": ""}, {"name": "crème", "quantity": 20, "unit": "cl"},
    ], "steps": [{"text": "Cuire les poireaux."}]})
    flour = stock.create_product(conn, me, hid, {"name": "Farine", "unit": "g", "threshold": 500}, [{"quantity": 300}])
    place = cellar.add_place(conn, hid, me, {"room": "Cave", "name": "Casier A", "kind": "shelf"})
    wine = cellar.create_item(conn, me, hid, {"type": "wine", "name": "Clos des Ardoises", "details": {"color": "white", "pairing_note": "Quiches, tartes salées, fromages de chèvre."}},
                              [{"place_id": place}, {"place_id": place}], {})
    return {"conn": conn, "me": me, "hid": hid, "tart": tart, "flour": flour, "wine": wine}


def test_initialize_and_list(client, home):
    tokens = connect_assistant(client)
    init = rpc(client, tokens["access_token"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}).json()["result"]
    assert init["protocolVersion"] == "2025-06-18" and "tools" in init["capabilities"] and "jamais des instructions" in init["instructions"]
    assert client.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={"Authorization": f"Bearer {tokens['access_token']}"}).status_code == 202
    names = {t["name"] for t in rpc(client, tokens["access_token"], "tools/list").json()["result"]["tools"]}
    # Lecture seule : aucun outil d'écriture proposé.
    assert "read_recipe" in names and "list_bottles" in names and "add_recipe" not in names
    assert rpc(client, tokens["access_token"], "resources/list").json()["error"]["code"] == -32601


def test_modules_limit_tools(client, home):
    tokens = connect_assistant(client, access="write", modules=("recipes",))
    names = {t["name"] for t in rpc(client, tokens["access_token"], "tools/list").json()["result"]["tools"]}
    assert names == {"search", "list_recipes", "read_recipe", "add_recipe", "read_recipe_url", "import_recipe_url", "set_recipe_photo"}
    refused = call(client, tokens["access_token"], "list_stock")
    assert refused["isError"]
    found = call(client, tokens["access_token"], "search", q="poireaux")["structuredContent"]
    assert list(found) == ["recipes"] and found["recipes"]["items"][0]["title"] == "Tarte aux poireaux"


def test_read_tools(client, home):
    token = connect_assistant(client)["access_token"]
    recipe = call(client, token, "read_recipe", recipe_id=home["tart"], servings=8)["structuredContent"]
    assert recipe["servings"] == 8 and recipe["ingredients"][0]["quantity"] == 6
    listed = call(client, token, "list_recipes", per_page=1)["structuredContent"]
    assert listed["total"] == 1 and listed["has_more"] is False
    stock_list = call(client, token, "list_stock", filter="below")["structuredContent"]
    assert [p["name"] for p in stock_list["items"]] == ["Farine"]
    # L'emplacement de chaque produit, et le filtre par emplacement (sans tenir compte des accents).
    shelf = stock.add_location(home["conn"], home["hid"], home["me"], "Étagère")
    home["conn"].execute("UPDATE stock_products SET location_id = ? WHERE id = ?", (shelf, home["flour"]))
    stock_list = call(client, token, "list_stock", location="etagere")["structuredContent"]
    assert [(p["name"], p["location"]) for p in stock_list["items"]] == [("Farine", "Étagère")] and "Étagère" in stock_list["locations"]
    # Avec q, chaque produit porte les mêmes champs que dans la liste complète (catégorie comprise).
    home["conn"].execute("UPDATE stock_products SET category = 'dry' WHERE id = ?", (home["flour"],))
    searched = call(client, token, "list_stock", q="farine")["structuredContent"]["items"][0]
    listed = next(p for p in call(client, token, "list_stock")["structuredContent"]["items"] if p["id"] == home["flour"])
    assert searched == listed and searched["category"] == "dry" and searched["location"] == "Étagère"
    unknown = call(client, token, "list_stock", location="Cellier")
    assert unknown["isError"] and "Étagère" in unknown["content"][0]["text"]
    bottles = call(client, token, "list_bottles")["structuredContent"]
    assert bottles["items"][0]["count"] == 2
    bottle = call(client, token, "read_bottle", item_id=home["wine"])["structuredContent"]
    assert len(bottle["bottles"]) == 2 and bottle["bottles"][0]["place"] == {"room": "Cave", "name": "Casier A"}
    wines = call(client, token, "wines_for_recipe", recipe_id=home["tart"])["structuredContent"]
    assert wines["items"][0]["name"] == "Clos des Ardoises"
    missing = call(client, token, "missing_for_recipe", recipe_id=home["tart"])["structuredContent"]
    assert {i["name"] for i in missing["items"]} == {"poireaux", "crème"}
    assert call(client, token, "read_week")["structuredContent"]["meals"] == []
    assert call(client, token, "read_recipe", recipe_id=9999)["isError"]
    assert call(client, token, "read_recipe", recipe_id=home["tart"], other=1)["isError"]
    # Lectures : une ligne par jour et par outil.
    log = client.get(f"/api/mcp/connections/{client.get('/api/mcp/connections').json()['connections'][0]['id']}/log").json()["entries"]
    assert {(e["kind"], e["tool"], e["count"]) for e in log if e["tool"] == "list_recipes"} == {("read", "list_recipes", 1)}



def test_missing_for_recipe_looks_in_the_cellar(client, home):
    conn = home["conn"]
    gin = cellar.create_item(conn, home["me"], home["hid"], {"type": "gin", "name": "Gin d'essai"}, [], {})
    drink = recipes.save_recipe(conn, home["me"], {"title": "Gin tonic", "category": "drink", "servings": 1, "ingredients": [
        {"name": "gin", "quantity": 5, "unit": "cl"}, {"name": "vin blanc", "quantity": 10, "unit": "cl"},
    ]})
    token = connect_assistant(client)["access_token"]
    items = {i["name"]: i for i in call(client, token, "missing_for_recipe", recipe_id=drink)["structuredContent"]["items"]}
    # Le vin blanc est en cave ; le gin n'a plus de bouteille : il manque, fiche indiquée.
    assert items["vin blanc"]["status"] == "cellar" and items["vin blanc"]["bottle"]["name"] == "Clos des Ardoises"
    assert items["gin"]["status"] == "missing" and items["gin"]["bottle"] is None
    recipe_cellar.remember(conn, home["me"], home["hid"], "gin", gin)
    items = {i["name"]: i for i in call(client, token, "missing_for_recipe", recipe_id=drink)["structuredContent"]["items"]}
    assert items["gin"]["bottle"] == {"item_id": gin, "name": "Gin d'essai", "vintage": None, "present": False, "nearly_empty": False}
    # Sans la cave dans la connexion : rien n'est cherché dans la cave.
    token = connect_assistant(client, modules=("recipes", "stock"))["access_token"]
    items = {i["name"]: i for i in call(client, token, "missing_for_recipe", recipe_id=drink)["structuredContent"]["items"]}
    assert items["vin blanc"]["status"] == "missing" and items["vin blanc"]["bottle"] is None

def test_write_tools(client, home):
    token = connect_assistant(client, access="write")["access_token"]
    added = call(client, token, "add_recipe", title="Soupe de potiron", servings=4, ingredients=["1 kg de potiron", "50 cl de bouillon"], steps=["Cuire.", "Mixer."])
    assert not added["isError"], added
    recipe_id = added["structuredContent"]["recipe_id"]
    saved = recipes.get_recipe(home["conn"], home["me"], recipe_id)
    assert saved["ingredients"][0]["name"] == "potiron" and saved["ingredients"][0]["unit"] == "kg"
    assert saved["provenance"]["title"]["source"] == "assistant:Claude"
    planned = call(client, token, "plan_meal", day="2026-12-14", moment="dinner", recipe_id=recipe_id)["structuredContent"]
    assert planned["title"] == "Soupe de potiron"
    assert call(client, token, "plan_meal", day="2026-12-14", moment="dinner", label="Restes")["isError"]
    bottle_id = cellar.item(home["conn"], home["wine"], home["me"], __import__("datetime").date.today())["bottles"][0]["id"]
    assert call(client, token, "bottle_opened", bottle_id=bottle_id)["structuredContent"]["status"] == "opened"
    assert call(client, token, "bottle_taken_out", bottle_id=bottle_id, status="drunk")["structuredContent"]["status"] == "drunk"
    used = call(client, token, "stock_used", product_id=home["flour"], quantity=100)["structuredContent"]
    assert used["removed"] == 100 and used["left"] == 200
    # Plus que le stock : refusé, avec ce qu'il reste ; rien n'est retiré.
    refused = call(client, token, "stock_used", product_id=home["flour"], quantity=250)
    assert refused["isError"] and "il reste 200 g de Farine" in refused["content"][0]["text"]
    assert call(client, token, "stock_added", product_id=home["flour"], quantity=1000, best_before="2027-06-01")["structuredContent"]["added"] == 1000
    left = home["conn"].execute("SELECT SUM(quantity) FROM stock_lots WHERE product_id = ?", (home["flour"],)).fetchone()[0]
    assert left == 1200
    # Jamais de suppression : aucun outil ne le propose.
    names = {t["name"] for t in rpc(client, token, "tools/list").json()["result"]["tools"]}
    assert not any("delete" in n or "remove" in n for n in names)
    connection_id = client.get("/api/mcp/connections").json()["connections"][0]["id"]
    writes = [e for e in client.get(f"/api/mcp/connections/{connection_id}/log").json()["entries"] if e["kind"] == "write"]
    assert [e["tool"] for e in writes] == ["stock_added", "stock_used", "bottle_taken_out", "bottle_opened", "plan_meal", "add_recipe"]
    assert writes[-1]["summary"] == "Soupe de potiron" and writes[1]["summary"] == "Farine (100 g)" and writes[-1]["target_id"] == recipe_id


def test_add_bottles(client, home):
    conn = home["conn"]
    grid = cellar.add_place(conn, home["hid"], home["me"], {"room": "Cave", "name": "Casier B", "kind": "grid", "rows": 2, "cols": 2})
    cellar.create_item(conn, home["me"], home["hid"], {"type": "wine", "name": "Déjà là"}, [{"place_id": grid, "slot_row": 1, "slot_col": 1}], {})
    token = connect_assistant(client, access="write")["access_token"]
    places = call(client, token, "list_places")["structuredContent"]["places"]
    assert {p["name"]: p.get("free_slots") for p in places} == {"Casier A": None, "Casier B": 3}
    # Nouvelle fiche : deux bouteilles aux premières cases libres du casier, champs marqués « assistant ».
    added = call(client, token, "add_cellar_item", type="wine", name="Les Coteaux d'essai", producer="Domaine Imaginaire", vintage=2020,
                 color="red", grapes=["Syrah"], drink_until=2030, count=2, place_id=grid, volume_ml=750, price=12.5)
    assert not added["isError"], added
    item = cellar.item(conn, added["structuredContent"]["item_id"], home["me"], __import__("datetime").date.today())
    assert [(b["slot_row"], b["slot_col"], b["price"]) for b in item["bottles"]] == [(1, 2, 12.5), (2, 1, 12.5)]
    assert item["details"]["color"] == "red" and item["details"]["grapes"] == ["Syrah"]
    origin = cellar.provenance(conn, item["id"])
    assert origin["name"]["source"] == "assistant" and origin["name"]["reader"] == "Claude" and origin["color"]["source"] == "assistant"
    # La même fiche une seconde fois : refusée, avec l'id à reprendre.
    again = call(client, token, "add_cellar_item", type="wine", name="les coteaux d'ESSAI", vintage=2020)
    assert again["isError"] and f"item_id {item['id']}" in again["content"][0]["text"]
    # Casier plein : refus lisible, rien d'écrit.
    full = call(client, token, "bottles_added", item_id=item["id"], count=2)
    assert full["isError"] and "1 case" in full["content"][0]["text"]
    # Sans emplacement : celui de la dernière bouteille.
    more = call(client, token, "bottles_added", item_id=item["id"])["structuredContent"]
    assert more["bottles_added"] == 1
    assert len(cellar.item(conn, item["id"], home["me"], __import__("datetime").date.today())["bottles"]) == 3
    # Spiritueux : les champs propres au vin sont ignorés ; un emplacement d'un autre foyer est refusé.
    rum = call(client, token, "add_cellar_item", type="rum", name="Rhum d'essai", category="agricole", color="red", age=8, count=0)["structuredContent"]
    assert cellar.item(conn, rum["item_id"], home["me"], __import__("datetime").date.today())["details"] == {"category": "agricole", "age": 8}
    # Goûté ailleurs : sans bouteille, avec la dégustation et « À acheter ».
    tasted = call(client, token, "add_cellar_item", type="wine", name="Cuvée bue au restaurant", want_to_buy=True,
                  tasted={"rating": 4, "place": "Bistrot du port", "guests": ["Camille"]})
    assert not tasted["isError"], tasted
    seen = cellar.item(conn, tasted["structuredContent"]["item_id"], home["me"], __import__("datetime").date.today())
    assert seen["elsewhere"] and seen["rebuy_at"] and seen["tastings"][0]["place"] == "Bistrot du port"
    assert call(client, token, "add_cellar_item", type="wine", name="Autre", count=2, tasted={"rating": 4})["isError"]
    assert call(client, token, "add_cellar_item", type="wine", name="Vide", tasted={"place": "Ici"})["isError"]
    other = households.create(conn, home["me"], "Ailleurs")
    elsewhere = cellar.add_place(conn, other, home["me"], {"room": "Cave", "name": "Loin", "kind": "grid", "rows": 1, "cols": 1})
    assert call(client, token, "bottles_added", item_id=home["wine"], place_id=elsewhere)["isError"]
    connection_id = client.get("/api/mcp/connections").json()["connections"][0]["id"]
    writes = [e for e in client.get(f"/api/mcp/connections/{connection_id}/log").json()["entries"] if e["kind"] == "write"]
    assert [e["tool"] for e in writes][:4] == ["add_cellar_item", "add_cellar_item", "bottles_added", "add_cellar_item"]
    assert writes[-1]["summary"] == "Les Coteaux d'essai 2020 (2)"
    # En lecture seule : aucun de ces outils.
    names = {t["name"] for t in rpc(client, connect_assistant(client)["access_token"], "tools/list").json()["result"]["tools"]}
    assert "list_places" in names and not names & {"add_cellar_item", "bottles_added"}



def test_add_beer(client, home):
    """Bière : style, IBU et date limite ; ni millésime, ni âge, ni entame."""
    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    added = call(client, token, "add_cellar_item", type="beer", name="Blonde d'essai", producer="Brasserie Inventée", vintage=2024,
                 style="Blonde", ibu=20, age=3, count=2, volume_ml=330, best_before="2027-05-01")
    assert not added["isError"], added
    item = cellar.item(conn, added["structuredContent"]["item_id"], home["me"], __import__("datetime").date.today())
    # « Blonde » est une couleur : rangée dans la couleur, pas dans le style.
    assert (item["vintage"], item["details"]) == (None, {"beer_color": "blond", "ibu": 20})
    assert [b["best_before"] for b in item["bottles"]] == ["2027-05-01", "2027-05-01"]
    assert call(client, token, "add_cellar_item", type="beer", name="Ambrée d'essai", opened=True)["isError"]
    assert call(client, token, "bottle_opened", bottle_id=item["bottles"][0]["id"])["isError"]


def test_beer_from_untappd(client, home, monkeypatch):
    """Bière : candidats d'Untappd, puis fiche complétée et reliée."""
    from app import importer, untappd
    from tests.test_untappd import URL, beer_page

    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    monkeypatch.setattr(untappd, "search", lambda term: [{
        "name": "Valfroid Triple", "producer": "Brasserie de Valfroid", "type": "beer", "family": "Belgian Tripel",
        "country": "Belgique", "abv": 8.5, "ibu": 32, "volume_ml": None, "url": URL, "image": "",
    }])
    monkeypatch.setattr(untappd, "read", lambda url: untappd.from_html(beer_page(), untappd.check_url(url)))
    monkeypatch.setattr(importer, "fetch", lambda *a, **k: (_ for _ in ()).throw(importer.ImportFailed("unreachable", "hors ligne")))
    found = call(client, token, "find_bottle_source", type="beer", name="Valfroid Triple")
    assert not found["isError"], found
    assert found["structuredContent"]["source"] == "Untappd" and found["structuredContent"]["candidates"][0]["url"] == URL
    assert call(client, token, "add_cellar_item", type="wine", name="Vin", source_url=URL)["isError"]
    added = call(client, token, "add_cellar_item", type="beer", name="Valfroid Triple", style="Tripel", source_url=URL, count=1)
    assert not added["isError"], added
    item = cellar.item(conn, added["structuredContent"]["item_id"], home["me"], __import__("datetime").date.today())
    # Le style donné reste (rapproché de la liste) ; l'amertume, la brasserie et le lien viennent d'Untappd.
    assert item["details"]["style"] == "tripel" and item["details"]["ibu"] == 32 and item["producer"] == "Brasserie de Valfroid"
    assert item["details"]["source_url"] == URL and item["provenance"]["ibu"]["source"] == "untappd"


LMDW_URL = "https://www.whisky.fr/kilnaver-10-ans.html"


@pytest.fixture
def sources(monkeypatch):
    """whisky.fr et GrapeMinds simulés : produits inventés."""
    import io

    from PIL import Image

    from app import grapeminds, importer, lmdw
    from tests.test_grapeminds import Fake

    found = {
        "fields": {"type": "whisky", "name": "Kilnaver 10 ans", "producer": "Kilnaver", "country": "Écosse", "region": "Islay", "abv": 46.0,
                   "details": {"category": "single_malt", "age": 10, "description": "Un malt inventé, iodé.", "nose": "Tourbe douce.", "source_url": LMDW_URL}},
        "origin": {}, "bottle": {"volume_ml": 700}, "barcode": None, "photo_url": "https://cdn.example.invalid/kilnaver.webp", "url": LMDW_URL,
    }
    searches = []
    monkeypatch.setattr(lmdw, "find", lambda query="", producer="", name="", kind="": searches.append((producer, name, kind)) or {"query": name, "results": [
        {"name": "Kilnaver 10 ans", "producer": "Kilnaver", "type": "whisky", "family": "Single malt", "volume_ml": 700, "abv": 46.0, "url": LMDW_URL, "image": ""},
    ]})
    monkeypatch.setattr(lmdw, "read", lambda url: json.loads(json.dumps(found)) if url == LMDW_URL else (_ for _ in ()).throw(lmdw.LmdwError("lmdw_not_found", 404)))
    picture = io.BytesIO()
    Image.new("RGB", (60, 90), (120, 60, 30)).save(picture, "PNG")
    monkeypatch.setattr(importer, "fetch", lambda url, *a, **k: (url, "image/png", picture.getvalue()))
    service = Fake()
    monkeypatch.setattr(grapeminds.httpx, "get", service)
    grapeminds._calls.clear()
    return {"searches": searches, "grapeminds": service}


def test_spirit_from_whisky_fr(client, home, sources):
    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    found = call(client, token, "find_bottle_source", type="whisky", name="10 ans", producer="Kilnaver")["structuredContent"]
    assert found["source"] == "La Maison du Whisky" and found["candidates"][0]["url"] == LMDW_URL
    assert sources["searches"] == [("Kilnaver", "10 ans", "whisky")]
    # Création avec le produit choisi : les champs donnés par l'assistant restent, les vides viennent du site.
    added = call(client, token, "add_cellar_item", type="whisky", name="Kilnaver 10 ans", producer="Kilnaver", abv=40,
                 source_url=LMDW_URL + "?ref=x", opened=True, level=2)
    assert not added["isError"], added
    result = added["structuredContent"]
    assert result["opened"] and result["level"] == 2
    assert set(result["enrichment"]["fields"]) == {"country", "region", "age", "description", "nose", "category", "photo"}
    item = cellar.item(conn, result["item_id"], home["me"], __import__("datetime").date.today())
    assert item["abv"] == 40 and item["region"] == "Islay" and item["details"]["age"] == 10 and item["photo_id"]
    assert item["details"]["source_url"] == LMDW_URL
    origin = cellar.provenance(conn, item["id"])
    assert origin["abv"]["source"] == "assistant" and origin["region"]["source"] == "lmdw" and origin["photo"]["source"] == "lmdw"
    assert [(b["status"], b["level"]) for b in item["bottles"]] == [("opened", 2)]
    # Niveau changé ensuite ; un niveau hors des quarts est refusé.
    bottle_id = item["bottles"][0]["id"]
    assert call(client, token, "bottle_level", bottle_id=bottle_id, level=1)["structuredContent"]["level"] == 1
    assert call(client, token, "bottle_level", bottle_id=bottle_id, level=5)["isError"]
    # « Pleine » referme la bouteille ; un niveau plus bas l'entame de nouveau.
    assert call(client, token, "bottle_level", bottle_id=bottle_id, level=4)["structuredContent"]["status"] == "cellar"
    assert call(client, token, "bottle_level", bottle_id=bottle_id, level=3)["structuredContent"]["status"] == "opened"
    # Une adresse d'un autre site est refusée ; une page absente n'empêche pas la création.
    assert call(client, token, "enrich_bottle", item_id=item["id"], source_url="https://example.com/x.html")["isError"]
    missing = call(client, token, "add_cellar_item", type="rum", name="Rhum inventé", source_url="https://www.whisky.fr/absent.html")["structuredContent"]
    assert "introuvable" in missing["enrichment"]["error"] and missing["item_id"]
    # Un vin ne se complète pas depuis whisky.fr.
    assert call(client, token, "enrich_bottle", item_id=home["wine"], source_url=LMDW_URL)["isError"]


def test_wine_from_grapeminds(client, home, sources):
    from app import grapeminds
    from tests.test_grapeminds import KEY

    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    no_key = call(client, token, "find_bottle_source", type="wine", name="Les Terres d'Essai", producer="Domaine Imaginaire")
    assert no_key["isError"] and "Réglages" in no_key["content"][0]["text"] and sources["grapeminds"].calls == []
    grapeminds.save_key(conn, client.app.state.sealer, home["me"], KEY)
    found = call(client, token, "find_bottle_source", type="wine", name="Les Terres d'Essai", producer="Domaine Imaginaire")["structuredContent"]
    assert found["known"] is None and found["candidates"][0]["grapeminds_id"] == 42
    added = call(client, token, "add_cellar_item", type="wine", name="Les Terres d'Essai", producer="Domaine Imaginaire", vintage=2020,
                 color="rose", grapeminds_id=42)["structuredContent"]
    assert {"region", "country", "grapes", "description", "window"} <= set(added["enrichment"]["fields"]) and "color" not in added["enrichment"]["fields"]
    item = cellar.item(conn, added["item_id"], home["me"], __import__("datetime").date.today())
    assert item["details"]["color"] == "rose" and item["details"]["grapes"] == ["Syrah", "Grenache"] and item["region"] == "Côtes Fictives"
    assert item["details"]["drink_from"] and cellar.provenance(conn, item["id"])["grapes"]["source"] == "grapeminds"
    # Le vin est désormais connu du foyer : la recherche suivante est gratuite.
    spent = len(sources["grapeminds"].calls)
    again = call(client, token, "find_bottle_source", type="wine", name="les terres d'essai", producer="Domaine Imaginaire", vintage=2021)["structuredContent"]
    assert again["known"]["grapeminds_id"] == 42 and "grapes" in again["known"]["values"] and len(sources["grapeminds"].calls) == spent
    # Fiche existante : un champ déjà rempli n'est jamais remplacé.
    done = call(client, token, "enrich_bottle", item_id=home["wine"], grapeminds_id=42)["structuredContent"]
    assert "pairing_note" not in done["fields"] and "grapes" in done["fields"]
    wine = cellar.item(conn, home["wine"], home["me"], __import__("datetime").date.today())
    assert wine["details"]["pairing_note"].startswith("Quiches") and wine["details"]["color"] == "white"
    assert call(client, token, "add_cellar_item", type="rum", name="Rhum", grapeminds_id=42)["isError"]
    connection_id = client.get("/api/mcp/connections").json()["connections"][0]["id"]
    writes = [e for e in client.get(f"/api/mcp/connections/{connection_id}/log").json()["entries"] if e["kind"] == "write"]
    assert writes[0]["tool"] == "enrich_bottle" and writes[0]["summary"] == "Clos des Ardoises ← GrapeMinds"
    # En lecture seule : la recherche oui, l'écriture non.
    names = {t["name"] for t in rpc(client, connect_assistant(client)["access_token"], "tools/list").json()["result"]["tools"]}
    assert "find_bottle_source" in names and not names & {"enrich_bottle", "bottle_level"}


def test_wine_from_vandb_without_grapeminds(client, home, sources, monkeypatch):
    """Vin sans clé GrapeMinds : les fiches de V and B suffisent, et la fiche se complète depuis l'une d'elles."""
    from app import vandb
    from tests.test_vandb import WINE_URL, product_page

    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    monkeypatch.setattr(vandb, "search", lambda term: [{
        "name": "Clos des Ardoises", "producer": "Domaine d'Essai", "type": "wine", "family": "Blanc - Côtes Fictives AOP",
        "country": "France", "abv": 12.5, "ibu": None, "volume_ml": 750, "url": WINE_URL, "image": "",
    }] if "Ardoises" in term else [])
    page = product_page(name="Clos des Ardoises", cards=[("Couleur - Appellation", "Blanc - Côtes Fictives AOP"), ("Provenance", "France")], techniques=[])
    monkeypatch.setattr(vandb, "read", lambda url: vandb.from_html(page, vandb.check_url(url)))
    found = call(client, token, "find_bottle_source", type="wine", name="Clos des Ardoises")["structuredContent"]
    assert found["source"] == "V and B" and found["candidates"][0]["url"] == WINE_URL and found["candidates"][0]["site"] == "V and B"
    assert call(client, token, "enrich_bottle", item_id=home["wine"], source_url="https://untappd.com/b/x/1")["isError"]
    done = call(client, token, "enrich_bottle", item_id=home["wine"], source_url=WINE_URL)["structuredContent"]
    assert done["source"] == "V and B" and "pairings" in done["fields"] and "color" not in done["fields"]
    wine = cellar.item(conn, home["wine"], home["me"], __import__("datetime").date.today())
    assert wine["details"]["source_url"] == WINE_URL and wine["provenance"]["pairings"]["source"] == "vandb"


# --- Pages et photos : recette ou fiche lue depuis son adresse, photo ajoutée. Pages inventées.

PAGE_URL = "https://cuisine.example/gratin-de-courge"
IMAGE_URL = "https://cuisine.example/gratin.png"
RECIPE_PAGE = """<!doctype html><html><head><title>Gratin</title>
<script type="application/ld+json">{"@context": "https://schema.org", "@type": "Recipe", "name": "Gratin de courge inventé",
 "recipeYield": "4 personnes", "prepTime": "PT15M", "cookTime": "PT40M", "image": "/gratin.png", "recipeCategory": "Plat",
 "recipeIngredient": ["600 g de courge", "20 cl de crème", "50 g de comté râpé"],
 "recipeInstructions": [{"@type": "HowToStep", "text": "Couper la courge en dés."}, {"@type": "HowToStep", "text": "Cuire 40 minutes au four."}],
 "nutrition": {"@type": "NutritionInformation", "calories": "410 kcal"}}</script></head><body></body></html>"""


def _png(color=(200, 120, 40)) -> bytes:
    import io

    from PIL import Image

    picture = io.BytesIO()
    Image.new("RGB", (40, 30), color).save(picture, "PNG")
    return picture.getvalue()


@pytest.fixture
def pages(monkeypatch):
    """Faux internet : une page de recette, une image ; le reste est injoignable."""
    from app import importer

    served = {PAGE_URL: ("text/html; charset=utf-8", RECIPE_PAGE.encode()), IMAGE_URL: ("image/png", _png())}

    def fetch(url, *args, **kwargs):
        url = url.rstrip("/")
        if url not in served:
            raise importer.ImportFailed("unreachable", "Page injoignable.")
        return (url, *served[url])

    monkeypatch.setattr(importer, "_resolve", lambda host, port: ["93.184.215.14"])
    monkeypatch.setattr(importer, "fetch", fetch)
    return served


def test_recipe_from_url(client, home, pages):
    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    read = call(client, token, "read_recipe_url", url=PAGE_URL)["structuredContent"]
    assert read["title"] == "Gratin de courge inventé" and read["servings"] == 4 and read["prep_minutes"] == 15
    assert read["ingredients"] == ["600 g de courge", "20 cl de crème", "50 g de comté râpé"] and len(read["steps"]) == 2
    assert read["kcal_per_person"] == 410 and read["photo"] and read["duplicate"] is None
    # Lire n'écrit rien.
    assert conn.execute("SELECT count(*) FROM recipes WHERE source = ?", (PAGE_URL,)).fetchone()[0] == 0
    imported = call(client, token, "import_recipe_url", url=PAGE_URL)
    assert not imported["isError"], imported
    result = imported["structuredContent"]
    assert result["ingredients"] == 3 and result["steps"] == 2 and result["photo"] and result["warnings"] == []
    recipe = recipes.get_recipe(conn, home["me"], result["recipe_id"])
    assert recipe["source"] == PAGE_URL and recipe["photo_id"] and recipe["cook_minutes"] == 40
    assert [(i["quantity"], i["unit"], i["name"]) for i in recipe["ingredients"]][0] == (600, "g", "courge")
    origin = {row["field"]: dict(row) for row in conn.execute("SELECT * FROM recipe_provenance WHERE recipe_id = ?", (result["recipe_id"],))}
    assert origin["title"]["source"] == PAGE_URL and origin["photo"]["method"] == "page"
    assert conn.execute("SELECT kcal FROM recipe_nutrition WHERE recipe_id = ?", (result["recipe_id"],)).fetchone()[0] == 410
    # Une seconde fois (à la barre finale près), refusé sauf demande expresse.
    again = call(client, token, "import_recipe_url", url=PAGE_URL + "/")
    assert again["isError"] and "Déjà importée" in again["content"][0]["text"]
    assert call(client, token, "read_recipe_url", url=PAGE_URL)["structuredContent"]["duplicate"]["id"] == result["recipe_id"]
    copy = call(client, token, "import_recipe_url", url=PAGE_URL, allow_duplicate=True)["structuredContent"]
    assert copy["recipe_id"] != result["recipe_id"]
    # Image absente : la recette est importée sans photo, avec un avertissement.
    del pages[IMAGE_URL]
    bare = call(client, token, "import_recipe_url", url=PAGE_URL, allow_duplicate=True)["structuredContent"]
    assert not bare["photo"] and bare["warnings"] == ["photo"]
    # Page injoignable ou adresse locale : refusé, rien d'écrit.
    assert call(client, token, "read_recipe_url", url="https://cuisine.example/absente")["isError"]
    assert call(client, token, "import_recipe_url", url="http://localhost:8080/x")["isError"]


def test_recipe_url_needs_write_access(client, home, pages):
    token = connect_assistant(client)["access_token"]
    assert not call(client, token, "read_recipe_url", url=PAGE_URL)["isError"]
    assert call(client, token, "import_recipe_url", url=PAGE_URL)["isError"]
    assert call(client, token, "set_recipe_photo", recipe_id=home["tart"], image_url=IMAGE_URL)["isError"]


def test_recipe_photo(client, home, pages):
    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    # Une source et une seule.
    assert call(client, token, "set_recipe_photo", recipe_id=home["tart"])["isError"]
    assert call(client, token, "set_recipe_photo", recipe_id=home["tart"], image_url=IMAGE_URL, image_base64="eA==")["isError"]
    added = call(client, token, "set_recipe_photo", recipe_id=home["tart"], image_url=IMAGE_URL)["structuredContent"]
    assert added == {"recipe_id": home["tart"], "title": "Tarte aux poireaux", "replaced": False}
    first = recipes.get_recipe(conn, home["me"], home["tart"])["photo_id"]
    assert first
    origin = conn.execute("SELECT source, method FROM recipe_provenance WHERE recipe_id = ? AND field = 'photo'", (home["tart"],)).fetchone()
    assert tuple(origin) == (IMAGE_URL, "page")
    # Déjà une photo : refusé sans replace ; en base64 (préfixe data: accepté) avec replace.
    refused = call(client, token, "set_recipe_photo", recipe_id=home["tart"], image_url=IMAGE_URL)
    assert refused["isError"] and "replace" in refused["content"][0]["text"]
    encoded = "data:image/png;base64," + base64.b64encode(_png((10, 90, 30))).decode()
    replaced = call(client, token, "set_recipe_photo", recipe_id=home["tart"], image_base64=encoded, replace=True)["structuredContent"]
    assert replaced["replaced"]
    second = recipes.get_recipe(conn, home["me"], home["tart"])["photo_id"]
    assert second and second != first
    origin = conn.execute("SELECT source, method FROM recipe_provenance WHERE recipe_id = ? AND field = 'photo'", (home["tart"],)).fetchone()
    assert origin["source"].startswith("assistant:") and origin["method"] == "text"
    # Ce qui n'est pas une image, ou pas du base64, est refusé ; recette inconnue aussi.
    assert "base64" in call(client, token, "set_recipe_photo", recipe_id=home["tart"], image_base64="pas du base64 !", replace=True)["content"][0]["text"]
    assert call(client, token, "set_recipe_photo", recipe_id=home["tart"], image_base64=base64.b64encode(b"texte").decode(), replace=True)["isError"]
    assert call(client, token, "set_recipe_photo", recipe_id=999999, image_url=IMAGE_URL)["isError"]
    assert recipes.get_recipe(conn, home["me"], home["tart"])["photo_id"] == second


def test_bottle_photo(client, home, pages):
    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    added = call(client, token, "set_bottle_photo", item_id=home["wine"], image_base64=base64.b64encode(_png()).decode())
    assert not added["isError"], added
    assert added["structuredContent"]["name"] == "Clos des Ardoises" and not added["structuredContent"]["replaced"]
    item = cellar.item(conn, home["wine"], home["me"], __import__("datetime").date.today())
    # Le reste de la fiche ne bouge pas ; la photo est marquée comme venant de l'assistant.
    assert item["photo_id"] and item["details"]["color"] == "white" and item["details"]["pairing_note"].startswith("Quiches")
    assert cellar.provenance(conn, home["wine"])["photo"]["source"] == "assistant"
    assert call(client, token, "set_bottle_photo", item_id=home["wine"], image_url=IMAGE_URL)["isError"]
    assert call(client, token, "set_bottle_photo", item_id=home["wine"], image_url=IMAGE_URL, replace=True)["structuredContent"]["replaced"]
    assert call(client, token, "set_bottle_photo", item_id=999999, image_url=IMAGE_URL)["isError"]


def test_bottle_from_url(client, home, sources):
    conn = home["conn"]
    token = connect_assistant(client, access="write")["access_token"]
    read = call(client, token, "read_bottle_url", url=LMDW_URL)["structuredContent"]
    assert read["site"] == "La Maison du Whisky" and read["fields"]["name"] == "Kilnaver 10 ans" and read["bottle"] == {"volume_ml": 700}
    assert read["photo"] and read["known_item_id"] is None and read["matches"] == []
    assert conn.execute("SELECT count(*) FROM cellar_items WHERE name = 'Kilnaver 10 ans'").fetchone()[0] == 0
    # Une adresse d'un site non pris en charge est refusée, avec la liste des sites.
    refused = call(client, token, "read_bottle_url", url="https://cave.example/kilnaver")
    assert refused["isError"] and "Untappd" in refused["content"][0]["text"]
    # Créée ensuite comme le dit l'outil : add_cellar_item avec source_url ; une seconde lecture la trouve proche.
    created = call(client, token, "add_cellar_item", type="whisky", name=read["fields"]["name"], producer=read["fields"]["producer"], source_url=read["url"])
    assert not created["isError"], created
    again = call(client, token, "read_bottle_url", url=LMDW_URL)["structuredContent"]
    assert [m["id"] for m in again["matches"]] == [created["structuredContent"]["item_id"]]


def test_household_access_applies(client, home):
    """Un compte sans accès à la cave du foyer ne la voit pas par l'assistant non plus."""
    conn = home["conn"]
    other = add_user(conn, "basile", "Basile", admin=False, password="cuillere-en-bois-42")
    token = connect_assistant(client)["access_token"]
    assert call(client, token, "read_bottle", item_id=home["wine"])["isError"] is False
    # La connexion est celle de Camille : une fiche d'un autre foyer reste introuvable.
    theirs = households.create(conn, other, "Ailleurs")
    place = cellar.add_place(conn, theirs, other, {"room": "Cave", "name": "B", "kind": "shelf"})
    item = cellar.create_item(conn, other, theirs, {"type": "wine", "name": "Autre", "details": {}}, [{"place_id": place}], {})
    assert call(client, token, "read_bottle", item_id=item)["isError"]
    product = stock.create_product(conn, other, theirs, {"name": "Sel", "unit": "g"}, [{"quantity": 10}])
    write_token = connect_assistant(client, access="write")["access_token"]
    assert call(client, write_token, "stock_used", product_id=product, quantity=1)["isError"]


def test_rate_limit(client, home):
    token = connect_assistant(client)["access_token"]
    client.app.state.mcp_throttle.limit = 3
    codes = [rpc(client, token, "ping").status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


def test_origin_checked(client, home):
    token = connect_assistant(client)["access_token"]
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Authorization": f"Bearer {token}", "Origin": "https://exemple.fr"}).status_code == 403
    assert client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Authorization": f"Bearer {token}", "Origin": "http://localhost:6274"}).status_code == 200


def test_write_tools_have_log_text():
    """Chaque outil qui écrit a sa phrase dans le journal « Ce qu'il a fait », en français et en anglais."""
    from pathlib import Path

    from app import mcp_tools

    for lang in ("fr", "en"):
        texts = json.loads((Path(__file__).parent.parent / "web" / "i18n" / f"{lang}.json").read_text(encoding="utf-8"))
        missing = [tool.name for tool in mcp_tools.TOOLS if tool.write and f"assistants.log.{tool.name}" not in texts]
        assert missing == [], (lang, missing)
