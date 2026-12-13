"""Liaison avec Listo : envoyer des articles vers une liste de courses par le serveur MCP de Listo.

Popote se présente à Listo comme toute application MCP : découverte, enregistrement
dynamique, autorisation OAuth 2.1 (PKCE S256) donnée une fois par la personne dans
son navigateur, puis appels de serveur à serveur. L'adresse de Listo est choisie par
chaque compte (chacun peut utiliser un autre Listo).

Les jetons sont chiffrés en base, ne sont jamais envoyés au navigateur ni écrits dans
le journal. Les adresses de Listo sont lues à la découverte et doivent rester sur le
site choisi : aucun jeton ne part ailleurs.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import re
import secrets
import sqlite3
import threading
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit

import httpx

from . import __version__, netguard
from .sealing import Sealer
from .units import fold

log = logging.getLogger("popote")

TIMEOUT = 10.0
SCOPES = "lists:read lists:write"
PROTOCOL = "2025-11-25"
CLIENT_NAME = "Popote & Cellier"
REQUEST_LIFETIME = timedelta(minutes=10)
# Un code d'autorisation de Listo ne vaut que 60 secondes : une réponse gardée ne sert pas plus longtemps.
ANSWER_LIFETIME = timedelta(seconds=60)
# Jeton d'accès renouvelé s'il expire dans moins d'une minute.
REFRESH_MARGIN = timedelta(seconds=60)
# Listo coupe une connexion sans appel à /mcp pendant 30 jours : un ping par jour la garde.
KEEP_ALIVE_AFTER = timedelta(hours=20)
BATCH = 20
MAX_ITEMS = 100
MAX_NAME = 100
MAX_QUANTITY = 30
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
# Transport HTTP remplaçable par les tests (faux Listo, httpx.MockTransport).
transport: httpx.BaseTransport | None = None

# Messages d'erreur d'outil de Listo (en français) → codes traduits par l'interface.
TOOL_ERRORS = (
    ("Liste introuvable", "list_not_found"),
    ("Vous avez un accès en lecture seule", "list_read_only"),
    ("Cette connexion est en lecture seule", "read_only"),
    ("Plafond atteint", "rate_limit"),
    ("Les listes sont désactivées", "lists_disabled"),
    ("Les listes ne sont pas ouvertes", "lists_not_allowed"),
)
# Listo ne répond pas : l'envoi peut être gardé et repartir tout seul, 7 jours au plus.
OUTBOX_ERRORS = {"unreachable", "busy"}
OUTBOX_LIFETIME = timedelta(days=7)
# Erreurs qui touchent toute la connexion : inutile d'essayer les autres listes.
CONNECTION_ERRORS = {
    "not_connected", "lost", "unreachable", "busy", "mcp_disabled", "reconnect", "client_error",
    "read_only", "rate_limit", "lists_disabled", "lists_not_allowed",
}


class ListoError(Exception):
    """Refus expliqué par un code (traduit dans l'interface) ; message : texte de Listo, s'il y en a un."""

    def __init__(self, code: str, status: int = 422, message: str | None = None):
        super().__init__(code)
        self.code = code
        self.status = status
        self.message = message


def now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _moment(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def item_key(name: str) -> str:
    """Clé de la « dernière liste » d'un produit : nom plié, espaces réduits."""
    return " ".join(fold(name).split())[:120]


# --- Adresse et découverte


def clean_url(value: str) -> str:
    """Adresse d'un serveur Listo : https sur un nom de site, sans chemin. Sinon ListoError."""
    parts = urlsplit(value.strip().rstrip("/"))
    try:
        port = parts.port
    except ValueError as error:
        raise ListoError("address_invalid") from error
    host = parts.hostname or ""
    if parts.scheme != "https" or not host or parts.username or parts.password or parts.path or parts.query or parts.fragment:
        raise ListoError("address_invalid")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return f"https://{host}" + (f":{port}" if port and port != 443 else "")
    raise ListoError("address_invalid")


def _client() -> httpx.Client:
    # Pas de redirection suivie, pas d'en-tête Origin : appel de serveur à serveur. Adresse vérifiée
    # par netguard : réseau local refusé, sauf les noms autorisés par l'administrateur.
    return netguard.client(transport, timeout=TIMEOUT, headers={"User-Agent": f"PopoteCellier/{__version__}"})


def _json(response: httpx.Response) -> dict:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _get_document(client: httpx.Client, url: str) -> dict:
    try:
        response = client.get(url, headers={"Accept": "application/json"})
    except httpx.HTTPError as error:
        raise ListoError("unreachable", 502) from error
    if response.status_code == 404:
        raise ListoError("mcp_disabled")
    if response.status_code != 200:
        raise ListoError("not_listo")
    body = _json(response)
    if not body:
        raise ListoError("not_listo")
    return body


def discover(base: str) -> dict:
    """Lit les deux documents de découverte et vérifie qu'ils décrivent bien ce Listo-là."""
    with _client() as client:
        resource = _get_document(client, f"{base}/.well-known/oauth-protected-resource")
        meta = _get_document(client, f"{base}/.well-known/oauth-authorization-server")
    mcp_url = f"{base}/mcp"
    servers = resource.get("authorization_servers")
    if resource.get("resource") != mcp_url or not isinstance(servers, list) or not servers or servers[0] != base:
        raise ListoError("not_listo")
    if meta.get("issuer") != base:
        raise ListoError("issuer_mismatch")
    if "S256" not in (meta.get("code_challenge_methods_supported") or []):
        raise ListoError("not_listo")
    found = {"issuer": base, "mcp_url": mcp_url}
    for key in ("authorization_endpoint", "token_endpoint", "registration_endpoint", "revocation_endpoint"):
        value = meta.get(key)
        if value is None and key == "revocation_endpoint":
            found[key] = None
            continue
        # Toutes les adresses sur le même site : aucun jeton ne part ailleurs.
        if not isinstance(value, str) or not value.startswith(f"{base}/"):
            raise ListoError("not_listo")
        found[key] = value
    return found


# --- État de la liaison d'un compte


def _row(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM listo_connections WHERE user_id = ?", (user_id,)).fetchone()


def state(conn: sqlite3.Connection, user_id: int) -> dict:
    """Ce que l'interface peut savoir : adresse et état, jamais un jeton."""
    row = _row(conn, user_id)
    # Une connexion lancée et pas encore terminée : l'écran attend le retour de Listo.
    pending = conn.execute("SELECT 1 FROM listo_requests WHERE user_id = ? AND expires_at > ?", (user_id, _iso(now()))).fetchone() is not None
    if row is None:
        return {"url": "", "status": "none", "connected_at": None, "pending": pending}
    return {
        "url": row["base_url"], "status": row["status"], "connected_at": row["connected_at"] if row["status"] == "connected" else None,
        "pending": pending,
    }


def set_url(conn: sqlite3.Connection, sealer: Sealer, user_id: int, value: str) -> dict:
    """Adresse de Listo choisie par la personne. Vide : la liaison est retirée.

    Une nouvelle adresse est vérifiée (découverte) ; changer d'adresse déconnecte l'ancien Listo.
    """
    row = _row(conn, user_id)
    if not value.strip():
        if row is not None:
            disconnect(conn, sealer, user_id)
            conn.execute("DELETE FROM listo_connections WHERE user_id = ?", (user_id,))
        return state(conn, user_id)
    base = clean_url(value)
    discover(base)
    if row is not None and row["base_url"] == base:
        return state(conn, user_id)
    if row is not None:
        disconnect(conn, sealer, user_id)
    conn.execute(
        "INSERT INTO listo_connections (user_id, base_url, status) VALUES (?, ?, 'none')"
        " ON CONFLICT (user_id) DO UPDATE SET base_url = excluded.base_url, status = 'none'",
        (user_id, base),
    )
    return state(conn, user_id)


# --- Connexion : enregistrement, autorisation dans le navigateur, échange du code


def _register(meta: dict, redirect_uri: str) -> str:
    body = {
        "client_name": CLIENT_NAME,
        "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",  # nosec B105  # méthode d'authentification OAuth
    }
    try:
        with _client() as client:
            response = client.post(meta["registration_endpoint"], json=body)
    except httpx.HTTPError as error:
        raise ListoError("unreachable", 502) from error
    answer = _json(response)
    if response.status_code == 400 and answer.get("error") == "invalid_redirect_uri":
        # LISTO_MCP_SITES réglé sans le site de Popote.
        raise ListoError("site_refused")
    if response.status_code == 429:
        raise ListoError("busy", 429)
    if response.status_code == 503:
        raise ListoError("register_full", 503)
    client_id = answer.get("client_id")
    if response.status_code not in (200, 201) or not isinstance(client_id, str) or not 1 <= len(client_id) <= 200:
        raise ListoError("not_listo")
    return client_id


def start(conn: sqlite3.Connection, sealer: Sealer, user_id: int, redirect_uri: str) -> tuple[str, str]:
    """Prépare « Connecter Listo » : renvoie l'adresse d'autorisation et le state à garder en session."""
    row = _row(conn, user_id)
    if row is None:
        raise ListoError("no_address", 409)
    meta = discover(row["base_url"])
    # Un enregistrement à chaque connexion : un client_id périmé mènerait à une page d'erreur de Listo.
    client_id = _register(meta, redirect_uri)
    verifier = _b64(secrets.token_bytes(32))
    challenge = _b64(hashlib.sha256(verifier.encode()).digest())
    state_value = secrets.token_urlsafe(32)
    moment = now()
    # Une seule demande en cours par compte ; les demandes expirées disparaissent.
    conn.execute("DELETE FROM listo_requests WHERE user_id = ? OR expires_at < ?", (user_id, _iso(moment)))
    conn.execute(
        "INSERT INTO listo_requests (state_hash, user_id, base_url, client_id, code_verifier, issuer, token_endpoint,"
        " revocation_endpoint, mcp_url, redirect_uri, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            _hash(state_value), user_id, row["base_url"], client_id, sealer.seal(verifier.encode(), f"listo-request:{user_id}"),
            meta["issuer"], meta["token_endpoint"], meta["revocation_endpoint"], meta["mcp_url"], redirect_uri,
            _iso(moment + REQUEST_LIFETIME),
        ),
    )
    query = urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state_value,
        "scope": SCOPES,
        "resource": meta["mcp_url"],
    })
    return f"{meta['authorization_endpoint']}?{query}", state_value


def _post_token(url: str, form: dict) -> httpx.Response:
    with _client() as client:
        return client.post(url, data=form, headers={"Accept": "application/json"})


def _revoke(url: str | None, refresh_token: str, client_id: str) -> None:
    """Révocation au mieux : la connexion est oubliée dans Popote quoi qu'il arrive."""
    if not url:
        return
    try:
        _post_token(url, {"token": refresh_token, "client_id": client_id})
    except httpx.HTTPError:
        pass


def finish(conn: sqlite3.Connection, sealer: Sealer, session_user: int | None, session_state: str | None, query: dict) -> str:
    """Retour de Listo sur /listo/retour. Renvoie un code de résultat pour l'écran des réglages.

    La demande doit être connue, non expirée, et lancée par le même compte dans la même
    session : sinon quelqu'un pourrait relier son Popote aux listes d'un autre. Une réponse
    qui arrive sans cette session (fenêtre à part de l'application installée sur un iPhone)
    est gardée, et la connexion se termine dans Popote par resume() : « elsewhere ».
    """
    state_value = query.get("state") or ""
    request = conn.execute("SELECT * FROM listo_requests WHERE state_hash = ?", (_hash(state_value),)).fetchone() if state_value else None
    if request is None:
        return "expired"
    if _moment(request["expires_at"]) < now():
        conn.execute("DELETE FROM listo_requests WHERE state_hash = ?", (request["state_hash"],))
        return "expired"
    same = session_user == request["user_id"] and bool(session_state) and hmac.compare_digest(session_state, state_value)
    if not same:
        # Session d'un autre compte, ou deuxième réponse pour la même demande : refus.
        if (session_user is not None and session_user != request["user_id"]) or request["answer"]:
            conn.execute("DELETE FROM listo_requests WHERE state_hash = ?", (request["state_hash"],))
            return "session" if not request["answer"] else "expired"
        answer = {key: query[key] for key in ("code", "iss", "error") if isinstance(query.get(key), str)}
        conn.execute(
            "UPDATE listo_requests SET answer = ?, answered_at = ? WHERE state_hash = ?",
            (sealer.seal(json.dumps(answer).encode(), f"listo-answer:{request['user_id']}"), _iso(now()), request["state_hash"]),
        )
        return "elsewhere"
    conn.execute("DELETE FROM listo_requests WHERE state_hash = ?", (request["state_hash"],))
    return _complete(conn, sealer, request, query)


def resume(conn: sqlite3.Connection, sealer: Sealer, user_id: int, session_state: str | None) -> str:
    """Termine, dans la session qui l'a lancée, une connexion dont Listo a répondu ailleurs.

    « waiting » tant que Listo n'a pas répondu ; « none » s'il n'y a rien à terminer ici.
    """
    request = conn.execute("SELECT * FROM listo_requests WHERE state_hash = ?", (_hash(session_state),)).fetchone() if session_state else None
    if request is None or request["user_id"] != user_id:
        return "none"
    if _moment(request["expires_at"]) < now():
        conn.execute("DELETE FROM listo_requests WHERE state_hash = ?", (request["state_hash"],))
        return "expired"
    if not request["answer"]:
        return "waiting"
    conn.execute("DELETE FROM listo_requests WHERE state_hash = ?", (request["state_hash"],))
    if _moment(request["answered_at"]) + ANSWER_LIFETIME < now():
        return "expired"
    query = json.loads(sealer.open(request["answer"], f"listo-answer:{user_id}"))
    return _complete(conn, sealer, request, query)


def _complete(conn: sqlite3.Connection, sealer: Sealer, request: sqlite3.Row, query: dict) -> str:
    """Échange le code de Listo contre les jetons de la connexion."""
    if query.get("iss") != request["issuer"]:
        return "failed"
    if query.get("error"):
        return "denied" if query.get("error") == "access_denied" else "failed"
    code = query.get("code")
    if not code:
        return "failed"
    user_id = request["user_id"]
    verifier = sealer.open(request["code_verifier"], f"listo-request:{user_id}").decode()
    # Le code ne vaut que 60 secondes et une fois : échangé tout de suite, jamais rejoué.
    try:
        response = _post_token(request["token_endpoint"], {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": request["redirect_uri"],
            "client_id": request["client_id"],
            "code_verifier": verifier,
            "resource": request["mcp_url"],
        })
    except httpx.HTTPError:
        return "unreachable"
    tokens = _json(response)
    access, refresh, expires_in = tokens.get("access_token"), tokens.get("refresh_token"), tokens.get("expires_in")
    if response.status_code != 200 or not isinstance(access, str) or not isinstance(refresh, str) or not isinstance(expires_in, int):
        return "failed"
    scope = str(tokens.get("scope", ""))
    if "lists:write" not in scope.split():
        # « Lecture seule » choisi : Popote ne pourrait rien ajouter, la connexion est rendue.
        _revoke(request["revocation_endpoint"], refresh, request["client_id"])
        return "read_only"
    moment = now()
    conn.execute(
        "INSERT INTO listo_connections (user_id, base_url, status, client_id, token_endpoint, revocation_endpoint, mcp_url,"
        " access_token, access_expires_at, refresh_token, scope, connected_at, used_at)"
        " VALUES (?, ?, 'connected', ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)"
        " ON CONFLICT (user_id) DO UPDATE SET base_url = excluded.base_url, status = 'connected', client_id = excluded.client_id,"
        " token_endpoint = excluded.token_endpoint, revocation_endpoint = excluded.revocation_endpoint, mcp_url = excluded.mcp_url,"
        " access_token = excluded.access_token, access_expires_at = excluded.access_expires_at, refresh_token = excluded.refresh_token,"
        " scope = excluded.scope, connected_at = excluded.connected_at, used_at = NULL",
        (
            user_id, request["base_url"], request["client_id"], request["token_endpoint"], request["revocation_endpoint"], request["mcp_url"],
            sealer.seal(access.encode(), f"listo:{user_id}:access"), _iso(moment + timedelta(seconds=expires_in)),
            sealer.seal(refresh.encode(), f"listo:{user_id}:refresh"), scope, _iso(moment),
        ),
    )
    log.info("Listo connecté pour le compte %s.", user_id)
    return "connected"


def _lose(conn: sqlite3.Connection, user_id: int) -> None:
    """Connexion coupée par Listo (révoquée, inutilisée 30 jours…) : à reconnecter."""
    conn.execute(
        "UPDATE listo_connections SET status = 'lost', access_token = NULL, access_expires_at = NULL, refresh_token = NULL"
        " WHERE user_id = ?",
        (user_id,),
    )
    log.info("Connexion à Listo coupée pour le compte %s : à reconnecter.", user_id)


def disconnect(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> dict:
    """« Déconnecter Listo » : révocation chez Listo, puis jetons effacés même si elle échoue."""
    row = _row(conn, user_id)
    if row is None:
        return state(conn, user_id)
    if row["refresh_token"]:
        try:
            refresh = sealer.open(row["refresh_token"], f"listo:{user_id}:refresh").decode()
        except Exception:  # clé changée : rien à révoquer de lisible
            refresh = None
        if refresh:
            _revoke(row["revocation_endpoint"], refresh, row["client_id"])
    # Plus de connexion : les envois en attente ne partiront jamais.
    conn.execute("DELETE FROM listo_outbox WHERE user_id = ?", (user_id,))
    conn.execute(
        "UPDATE listo_connections SET status = 'none', client_id = NULL, access_token = NULL, access_expires_at = NULL,"
        " refresh_token = NULL, scope = NULL, connected_at = NULL, used_at = NULL WHERE user_id = ?",
        (user_id,),
    )
    return state(conn, user_id)


# --- Jetons : renouvellement, un seul à la fois par compte

_locks: dict[int, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock(user_id: int) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(user_id, threading.Lock())


def _connected(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row:
    row = _row(conn, user_id)
    if row is None or row["status"] == "none":
        raise ListoError("not_connected", 409)
    if row["status"] == "lost" or not row["refresh_token"]:
        raise ListoError("lost", 409)
    return row


def _usable(row: sqlite3.Row, sealer: Sealer, rejected: str | None) -> str | None:
    """Jeton d'accès encore bon, ou None s'il faut renouveler."""
    token = sealer.open(row["access_token"], f"listo:{row['user_id']}:access").decode()
    if rejected is not None:
        # Refusé par Listo : bon seulement si un autre envoi vient de le renouveler.
        return token if token != rejected else None
    return token if _moment(row["access_expires_at"]) - REFRESH_MARGIN > now() else None


def access_token(conn: sqlite3.Connection, sealer: Sealer, user_id: int, rejected: str | None = None) -> str:
    token = _usable(_connected(conn, user_id), sealer, rejected)
    if token:
        return token
    with _lock(user_id):
        # Relu après le verrou : souvent, l'envoi d'à côté vient de renouveler.
        row = _connected(conn, user_id)
        return _usable(row, sealer, rejected) or _refresh(conn, sealer, row)


def _refresh(conn: sqlite3.Connection, sealer: Sealer, row: sqlite3.Row) -> str:
    user_id = row["user_id"]
    form = {
        "grant_type": "refresh_token",
        "refresh_token": sealer.open(row["refresh_token"], f"listo:{user_id}:refresh").decode(),
        "client_id": row["client_id"],
        "resource": row["mcp_url"],
    }
    try:
        response = _post_token(row["token_endpoint"], form)
    except httpx.TransportError:
        # Réponse perdue en route : Listo rend la même réponse pendant 60 secondes,
        # on réessaie tout de suite avec le même jeton, et plus jamais ensuite.
        try:
            response = _post_token(row["token_endpoint"], form)
        except httpx.HTTPError as error:
            raise ListoError("unreachable", 502) from error
    except httpx.HTTPError as error:
        raise ListoError("unreachable", 502) from error
    tokens = _json(response)
    if response.status_code == 400 and tokens.get("error") == "invalid_grant":
        _lose(conn, user_id)
        raise ListoError("lost", 409)
    access, refresh, expires_in = tokens.get("access_token"), tokens.get("refresh_token"), tokens.get("expires_in")
    if response.status_code != 200 or not isinstance(access, str) or not isinstance(refresh, str) or not isinstance(expires_in, int):
        raise ListoError("busy" if response.status_code == 429 else "unreachable", 502)
    # Enregistré avant tout usage : l'ancien jeton de renouvellement ne vaut plus rien.
    conn.execute(
        "UPDATE listo_connections SET access_token = ?, access_expires_at = ?, refresh_token = ?, scope = ? WHERE user_id = ?",
        (
            sealer.seal(access.encode(), f"listo:{user_id}:access"), _iso(now() + timedelta(seconds=expires_in)),
            sealer.seal(refresh.encode(), f"listo:{user_id}:refresh"), str(tokens.get("scope", row["scope"] or "")), user_id,
        ),
    )
    return access


# --- Appels MCP


def _post_mcp(url: str, token: str, message: dict) -> httpx.Response:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": PROTOCOL,
    }
    try:
        with _client() as client:
            return client.post(url, json=message, headers=headers)
    except httpx.HTTPError as error:
        raise ListoError("unreachable", 502) from error


def _mcp(conn: sqlite3.Connection, sealer: Sealer, user_id: int, method: str, params: dict | None = None) -> dict:
    row = _connected(conn, user_id)
    message = {"jsonrpc": "2.0", "id": 1, "method": method, **({"params": params} if params is not None else {})}
    token = access_token(conn, sealer, user_id)
    response = _post_mcp(row["mcp_url"], token, message)
    if response.status_code == 401:
        # Jeton expiré ou connexion révoquée : un renouvellement, un seul nouvel essai.
        response = _post_mcp(row["mcp_url"], access_token(conn, sealer, user_id, rejected=token), message)
        if response.status_code == 401:
            _lose(conn, user_id)
            raise ListoError("lost", 409)
    status = response.status_code
    if status == 404:
        raise ListoError("mcp_disabled", 502)
    if status == 429:
        raise ListoError("busy", 429)
    if status == 403:
        error = _json(response).get("error")
        refused_scope = isinstance(error, dict) and "Portée" in str(error.get("message", ""))
        raise ListoError("reconnect" if refused_scope else "client_error", 502)
    if status >= 500:
        raise ListoError("unreachable", 502)
    if status != 200:
        raise ListoError("client_error", 502)
    body = _json(response)
    conn.execute("UPDATE listo_connections SET used_at = ? WHERE user_id = ?", (_iso(now()), user_id))
    if "error" in body:
        error = body["error"] if isinstance(body["error"], dict) else {}
        # -32602 et compagnie : erreur de Popote, rien n'a été écrit. Le message va au journal seul.
        log.warning("Listo a refusé un appel %s (%s).", method, error.get("code"))
        raise ListoError("unreachable" if error.get("code") == -32603 else "client_error", 502)
    result = body.get("result")
    return result if isinstance(result, dict) else {}


def _tool(conn: sqlite3.Connection, sealer: Sealer, user_id: int, name: str, arguments: dict) -> dict:
    result = _mcp(conn, sealer, user_id, "tools/call", {"name": name, "arguments": arguments})
    content = result.get("content")
    text = content[0].get("text", "") if isinstance(content, list) and content and isinstance(content[0], dict) else ""
    if result.get("isError"):
        message = str(text)[:300]
        for prefix, code in TOOL_ERRORS:
            if message.startswith(prefix):
                raise ListoError(code, 422, message)
        raise ListoError("refused", 422, message)
    data = result.get("structuredContent")
    if isinstance(data, dict):
        return data
    # Repli : le même JSON, après la ligne fixe d'avertissement.
    try:
        data = json.loads(text[text.index("\n") + 1 :])
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def ping(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> None:
    _mcp(conn, sealer, user_id, "ping")


def lists(conn: sqlite3.Connection, sealer: Sealer, user_id: int, names: list[str]) -> dict:
    """Listes de courses modifiables, et la liste proposée pour chaque produit :
    sa dernière liste si elle est encore là, sinon la dernière liste utilisée."""
    data = _tool(conn, sealer, user_id, "list_lists", {})
    found = []
    for entry in data.get("lists") or []:
        if not isinstance(entry, dict) or entry.get("type") != "shopping" or entry.get("access") == "reader":
            continue
        list_id = str(entry.get("id", "")).lower()
        if UUID.match(list_id):
            found.append({"id": list_id, "name": str(entry.get("name", ""))[:200]})
    ids = {entry["id"] for entry in found}
    rows = conn.execute(
        "SELECT item_key, list_id, sent_name FROM listo_last_lists WHERE user_id = ? ORDER BY updated_at DESC", (user_id,)
    ).fetchall()
    last = {row["item_key"]: row["list_id"] for row in rows}
    renamed = {row["item_key"]: row["sent_name"] for row in rows if row["sent_name"]}
    default = next((row["list_id"] for row in rows if row["list_id"] in ids), found[0]["id"] if found else None)
    choices, sent_names = {}, {}
    for name in names:
        remembered = last.get(item_key(name))
        choices[name] = remembered if remembered in ids else default
        if renamed.get(item_key(name)):
            sent_names[name] = renamed[item_key(name)]
    # names : le nom envoyé la dernière fois, quand il avait été changé.
    return {"lists": found, "choices": choices, "names": sent_names}


# --- Tuile « Courses » de l'accueil : lecture seule, rien n'est gardé en base.

TILE_ITEMS = 3


def _count(value) -> int:
    return value if isinstance(value, int) and value >= 0 else 0


def _default_list(conn: sqlite3.Connection, user_id: int, ids: list[str]) -> str | None:
    """Liste où sont partis les derniers envois, si elle est encore là ; sinon la première."""
    rows = conn.execute("SELECT list_id FROM listo_last_lists WHERE user_id = ? ORDER BY updated_at DESC", (user_id,))
    return next((row["list_id"] for row in rows if row["list_id"] in ids), ids[0] if ids else None)


def shopping_lists(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> dict:
    """Listes de courses que la connexion voit (lecture seule comprise), avec le nombre d'articles à acheter."""
    data = _tool(conn, sealer, user_id, "list_lists", {})
    found = []
    for entry in data.get("lists") or []:
        if not isinstance(entry, dict) or entry.get("type") != "shopping":
            continue
        list_id = str(entry.get("id", "")).lower()
        if not UUID.match(list_id):
            continue
        total, checked = _count(entry.get("item_count")), _count(entry.get("checked_count"))
        found.append({"id": list_id, "name": str(entry.get("name", ""))[:200], "to_buy": max(total - checked, 0), "checked": min(checked, total)})
    return {"lists": found, "default": _default_list(conn, user_id, [entry["id"] for entry in found])}


def tile(conn: sqlite3.Connection, sealer: Sealer, user_id: int, list_id: str = "") -> dict:
    """Contenu d'une tuile : la liste choisie (ou celle par défaut), le nombre à acheter,
    les premiers articles non cochés et l'adresse de la liste dans Listo.
    list : None si la liste choisie n'est plus visible, ou s'il n'y a aucune liste de courses."""
    found = shopping_lists(conn, sealer, user_id)
    by_id = {entry["id"]: entry for entry in found["lists"]}
    chosen = by_id.get(list_id.lower()) if list_id else by_id.get(found["default"] or "")
    if chosen is None:
        return {"list": None, "missing": bool(list_id)}
    items = []
    if chosen["to_buy"]:
        data = _tool(conn, sealer, user_id, "read_list", {"list_id": chosen["id"], "limit": TILE_ITEMS})
        for item in data.get("items") or []:
            if isinstance(item, dict) and not item.get("checked") and item.get("name"):
                items.append({"name": str(item["name"])[:200], "quantity": str(item.get("quantity") or "")[:60]})
    base = _connected(conn, user_id)["base_url"]
    return {
        "list": {"id": chosen["id"], "name": chosen["name"]},
        "to_buy": chosen["to_buy"],
        "checked": chosen["checked"],
        "items": items[:TILE_ITEMS],
        "url": f"{base}/#/listes/{chosen['id']}",
    }


def _remember(conn: sqlite3.Connection, user_id: int, key: str, list_id: str, sent_name: str) -> None:
    """Liste et nom envoyé retenus pour le produit (nom d'origine) ; nom identique : rien à retenir."""
    renamed = sent_name if item_key(sent_name) != item_key(key) else ""
    conn.execute(
        "INSERT INTO listo_last_lists (user_id, item_key, list_id, sent_name, updated_at) VALUES (?, ?, ?, ?, ?)"
        " ON CONFLICT (user_id, item_key) DO UPDATE SET list_id = excluded.list_id, sent_name = excluded.sent_name,"
        " updated_at = excluded.updated_at",
        (user_id, item_key(key), list_id, renamed, _iso(now())),
    )


def clean_items(items: list[dict], any_list: bool = False) -> list[dict]:
    """Produits à envoyer : nom 1 à 100 caractères, quantité 30 au plus, liste en UUID, nom d'origine facultatif.
    any_list : la liste peut manquer (envoi mis en attente avant d'avoir pu lire les listes)."""
    if not 1 <= len(items) <= MAX_ITEMS:
        raise ListoError("items_invalid")
    cleaned = []
    for item in items:
        name = " ".join(str(item.get("name", "")).split())
        quantity = " ".join(str(item.get("quantity") or "").split())
        list_id = str(item.get("list_id", "")).lower()
        if not 1 <= len(name) <= MAX_NAME:
            raise ListoError("name_invalid")
        if len(quantity) > MAX_QUANTITY:
            raise ListoError("quantity_invalid")
        if not UUID.match(list_id) and not (any_list and not list_id):
            raise ListoError("list_invalid")
        # Nom d'origine du produit (avant modification dans la fenêtre d'envoi) : la liste
        # choisie est retenue pour lui, pour être proposée la prochaine fois.
        key = " ".join(str(item.get("key") or "").split()) or name
        cleaned.append({"name": name, "quantity": quantity, "list_id": list_id, "key": key[:500]})
    return cleaned


def send(conn: sqlite3.Connection, sealer: Sealer, user_id: int, items: list[dict]) -> dict:
    """Envoi validé par la personne : chaque produit vers sa liste, 20 par appel.

    reuse_checked : un article coché est décoché et prend la nouvelle quantité ; un
    article non coché n'est pas doublé. Ni note, ni rayon : Listo met le rayon habituel.
    Sans quantité, l'article repris garde celle que Listo connaissait.
    """
    items = clean_items(items)
    results: list[dict | None] = [None] * len(items)
    groups: dict[str, list[int]] = {}
    for index, item in enumerate(items):
        groups.setdefault(item["list_id"], []).append(index)
    stop: ListoError | None = None
    for list_id, indexes in groups.items():
        for start_at in range(0, len(indexes), BATCH):
            chunk = indexes[start_at : start_at + BATCH]
            if stop is not None:
                for index in chunk:
                    results[index] = {"name": items[index]["name"], "status": "error", "code": stop.code}
                continue
            arguments = {
                "list_id": list_id,
                "items": [{"name": items[i]["name"], **({"quantity": items[i]["quantity"]} if items[i]["quantity"] else {})} for i in chunk],
                "reuse_checked": True,
            }
            try:
                data = _tool(conn, sealer, user_id, "add_items", arguments)
            except ListoError as error:
                if error.code in CONNECTION_ERRORS:
                    stop = error
                if error.code == "list_not_found":
                    # Liste supprimée ou plus cochée dans la connexion : on l'oublie (pas les noms changés).
                    conn.execute("UPDATE listo_last_lists SET list_id = '' WHERE user_id = ? AND list_id = ?", (user_id, list_id))
                for index in chunk:
                    results[index] = {"name": items[index]["name"], "status": "error", "code": error.code, "message": error.message}
                continue
            answers = data.get("results") if isinstance(data.get("results"), list) else []
            for position, index in enumerate(chunk):
                answer = answers[position] if position < len(answers) and isinstance(answers[position], dict) else {}
                results[index] = _result(items[index], answer)
                if results[index]["status"] in ("created", "reused", "already"):
                    _remember(conn, user_id, items[index]["key"], list_id, items[index]["name"])
    done = [result for result in results if result and result["status"] != "error"]
    if stop is not None and not done:
        raise stop
    counts = {status: sum(1 for r in results if r and r["status"] == status) for status in ("created", "reused", "already", "refused", "error")}
    log.info(
        "Envoi à Listo : %s créés, %s repris, %s déjà présents, %s refusés, %s en erreur.",
        counts["created"], counts["reused"], counts["already"], counts["refused"], counts["error"],
    )
    return {"results": results, "counts": counts}


def _result(item: dict, answer: dict) -> dict:
    status = answer.get("status")
    name = str(answer.get("name") or item["name"])[:200]
    if status in ("created", "reused"):
        result = {"name": name, "status": status}
        for key in ("aisle", "store", "quantity"):
            if isinstance(answer.get(key), str) and answer[key]:
                result[key] = answer[key][:100]
        return result
    if status == "ignored":
        reason = str(answer.get("reason", ""))[:200]
        if reason.startswith("déjà"):
            return {"name": name, "status": "already"}
        return {"name": name, "status": "refused", "message": reason}
    return {"name": name, "status": "error", "code": "unknown"}


# --- Envois en attente : Listo ne répondait pas, ils repartent tout seuls 7 jours durant

_outbox_locks: dict[int, threading.Lock] = {}


def _outbox_lock(user_id: int) -> threading.Lock:
    with _locks_guard:
        return _outbox_locks.setdefault(user_id, threading.Lock())


def _entry(row: sqlite3.Row) -> dict:
    items = json.loads(row["items"])
    return {
        "id": row["id"], "count": len(items), "names": [item["name"] for item in items[:3]],
        "created_at": row["created_at"], "expires_at": row["expires_at"], "tried_at": row["tried_at"], "error": row["error"],
    }


def enqueue(conn: sqlite3.Connection, user_id: int, items: list[dict]) -> dict:
    """Garde un envoi validé par la personne ; liste vide : la liste habituelle du produit."""
    items = clean_items(items, any_list=True)
    moment = now()
    cursor = conn.execute(
        "INSERT INTO listo_outbox (user_id, items, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (user_id, json.dumps(items, ensure_ascii=False), _iso(moment), _iso(moment + OUTBOX_LIFETIME)),
    )
    log.info("Listo ne répond pas : envoi de %s produits gardé pour le compte %s.", len(items), user_id)
    return _entry(conn.execute("SELECT * FROM listo_outbox WHERE id = ?", (cursor.lastrowid,)).fetchone())


def _expire(conn: sqlite3.Connection) -> None:
    abandoned = conn.execute(
        "UPDATE listo_outbox SET status = 'abandoned' WHERE status = 'waiting' AND expires_at <= ?", (_iso(now()),)
    ).rowcount
    if abandoned:
        log.info("Envois à Listo abandonnés après 7 jours : %s.", abandoned)


def outbox(conn: sqlite3.Connection, user_id: int) -> dict:
    """Envois en attente et envois abandonnés (signalés jusqu'à ce qu'on les masque), du plus ancien au plus récent."""
    _expire(conn)
    rows = conn.execute("SELECT * FROM listo_outbox WHERE user_id = ? ORDER BY created_at, id", (user_id,)).fetchall()
    return {
        "waiting": [_entry(row) for row in rows if row["status"] == "waiting"],
        "abandoned": [_entry(row) for row in rows if row["status"] == "abandoned"],
    }


def cancel(conn: sqlite3.Connection, user_id: int, outbox_id: int) -> bool:
    """Annule un envoi en attente, ou masque un envoi abandonné."""
    return conn.execute("DELETE FROM listo_outbox WHERE id = ? AND user_id = ?", (outbox_id, user_id)).rowcount > 0


def _replay(conn: sqlite3.Connection, sealer: Sealer, user_id: int, items: list[dict]) -> tuple[list[dict], int]:
    """Nouvel essai d'un envoi : (produits encore à envoyer, produits partis). Lève ListoError
    si Listo ne répond toujours pas."""
    unplaced = [item["key"] for item in items if not item["list_id"]]
    if unplaced:
        choices = lists(conn, sealer, user_id, unplaced)["choices"]
        for item in items:
            if not item["list_id"]:
                item["list_id"] = choices.get(item["key"]) or ""
    ready = [item for item in items if item["list_id"]]
    keep = [item for item in items if not item["list_id"]]
    if not ready:
        return keep, 0
    results = send(conn, sealer, user_id, ready)["results"]
    gone = 0
    for item, result in zip(ready, results, strict=False):
        code = result.get("code") if result["status"] == "error" else None
        if code in CONNECTION_ERRORS:
            keep.append(item)
        elif code == "list_not_found":
            # Liste supprimée entre-temps : la liste habituelle au prochain essai.
            keep.append({**item, "list_id": ""})
        else:
            gone += 1
    return keep, gone


def retry(conn: sqlite3.Connection, sealer: Sealer, user_id: int) -> dict:
    """Renvoie les envois en attente du compte, du plus ancien au plus récent ; s'arrête dès que
    Listo ne répond pas. Un seul nouvel essai à la fois par compte."""
    lock = _outbox_lock(user_id)
    sent = 0
    if lock.acquire(blocking=False):
        try:
            _expire(conn)
            rows = conn.execute(
                "SELECT id, items FROM listo_outbox WHERE user_id = ? AND status = 'waiting' ORDER BY created_at, id", (user_id,)
            ).fetchall()
            for row in rows:
                try:
                    keep, gone = _replay(conn, sealer, user_id, json.loads(row["items"]))
                except ListoError as error:
                    conn.execute("UPDATE listo_outbox SET tried_at = ?, error = ? WHERE id = ?", (_iso(now()), error.code, row["id"]))
                    if error.code in CONNECTION_ERRORS:
                        break
                    continue
                sent += gone
                if keep:
                    conn.execute(
                        "UPDATE listo_outbox SET items = ?, tried_at = ?, error = ? WHERE id = ?",
                        (json.dumps(keep, ensure_ascii=False), _iso(now()), "unreachable", row["id"]),
                    )
                else:
                    conn.execute("DELETE FROM listo_outbox WHERE id = ?", (row["id"],))
        finally:
            lock.release()
    if sent:
        log.info("Envois en attente : %s produits partis vers Listo pour le compte %s.", sent, user_id)
    return {"sent": sent, **outbox(conn, user_id)}


def flush(conn: sqlite3.Connection, sealer: Sealer) -> int:
    """Tâche de fond : un nouvel essai pour chaque compte connecté qui a des envois en attente."""
    _expire(conn)
    users = conn.execute(
        "SELECT DISTINCT o.user_id FROM listo_outbox o JOIN listo_connections c ON c.user_id = o.user_id"
        " WHERE o.status = 'waiting' AND c.status = 'connected'"
    ).fetchall()
    sent = 0
    for row in users:
        sent += retry(conn, sealer, row["user_id"])["sent"]
    return sent


# --- Maintien de la connexion


def keep_alive(conn: sqlite3.Connection, sealer: Sealer) -> int:
    """Un ping (et un renouvellement si besoin) pour chaque connexion inutilisée depuis 20 heures."""
    limit = _iso(now() - KEEP_ALIVE_AFTER)
    rows = conn.execute(
        "SELECT user_id FROM listo_connections WHERE status = 'connected' AND (used_at IS NULL OR used_at < ?)", (limit,)
    ).fetchall()
    done = 0
    for row in rows:
        try:
            ping(conn, sealer, row["user_id"])
            done += 1
        except ListoError:
            # Coupée : marquée « à reconnecter » ; injoignable : on réessaiera.
            continue
    return done
