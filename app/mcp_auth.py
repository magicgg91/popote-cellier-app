"""Porte MCP : autorisations OAuth 2.1 données aux assistants IA.

Un assistant s'inscrit (inscription dynamique) ou se présente par l'adresse d'un
document qui le décrit (CIMD). Il envoie la personne sur l'écran « Autoriser » ;
après son accord, il reçoit un code, puis l'échange (PKCE S256) contre un jeton
d'accès d'une heure et un jeton de renouvellement glissant de 30 jours.

Seule l'empreinte SHA-256 des jetons est gardée. Une connexion tombe quand la
personne la retire, quand l'admin retire l'accès, quand le compte est désactivé
ou que son « époque » change (mot de passe changé, par exemple).
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import sqlite3
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode, urlsplit

import httpx

from . import users

log = logging.getLogger("popote.mcp")

ACCESS_SECONDS = 3600
REFRESH_DAYS = 30
CODE_SECONDS = 300
REQUEST_SECONDS = 600
LOG_DAYS = 30
# Modules qu'un assistant peut voir (les repas partagés restent dans l'application).
MODULES = ("recipes", "planning", "cellar", "stock")
ACCESS = ("read", "write")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "[::1]", "::1")
DOCUMENT_MAX = 64 * 1024
GRANT_MODULE = "assistants"


class McpError(Exception):
    """Refus d'une demande OAuth : code d'erreur de la RFC 6749 (invalid_request…)."""

    def __init__(self, code: str, description: str = "", status: int = 400, back: dict | None = None):
        super().__init__(code)
        self.code = code
        self.description = description
        self.status = status
        # Adresse de retour sûre et state : l'erreur est renvoyée à l'assistant par elle.
        self.back = back


def _now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


def _iso(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- Accès accordé par l'admin (comme un module, autorisé par défaut).


def assistants_granted(conn: sqlite3.Connection, user_id: int) -> bool:
    """Réglage de l'admin pour ce compte : autorisé sans réglage ; un admin l'est toujours."""
    row = conn.execute("SELECT is_admin FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        return False
    if row["is_admin"]:
        return True
    grant = conn.execute(
        "SELECT allowed FROM user_module_grants WHERE user_id = ? AND module = ?", (user_id, GRANT_MODULE)
    ).fetchone()
    return grant is None or bool(grant["allowed"])


def assistants_allowed(conn: sqlite3.Connection, user_id: int) -> bool:
    row = conn.execute("SELECT active FROM users WHERE id = ?", (user_id,)).fetchone()
    return row is not None and bool(row["active"]) and assistants_granted(conn, user_id)


def set_assistants_allowed(conn: sqlite3.Connection, user_id: int, value: bool) -> None:
    """Réglage de l'admin ; retirer l'accès coupe aussitôt les connexions du compte."""
    conn.execute(
        "INSERT INTO user_module_grants (user_id, module, allowed) VALUES (?, ?, ?)"
        " ON CONFLICT (user_id, module) DO UPDATE SET allowed = excluded.allowed",
        (user_id, GRANT_MODULE, int(value)),
    )
    if not value:
        conn.execute("DELETE FROM mcp_connections WHERE user_id = ?", (user_id,))


def user_modules(conn: sqlite3.Connection, user_id: int) -> list[str]:
    """Modules que la personne a (autorisés par l'admin et activés), parmi ceux d'un assistant."""
    enabled = {m["id"] for m in users.modules(conn, user_id) if m["enabled"]}
    return [module for module in MODULES if module in enabled]


# --- Adresses de retour.


def redirect_allowed(sites: tuple[str, ...], uri: str) -> bool:
    """https vers un des sites permis (ou un sous-domaine), ou http(s) vers la machine locale."""
    try:
        parts = urlsplit(uri)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return False
    if parts.fragment or not host or parts.username or parts.password:
        return False
    if host in LOCAL_HOSTS:
        return parts.scheme in ("http", "https")
    # Un site permis, sur le port https habituel seulement.
    return parts.scheme == "https" and port in (None, 443) and any(host == site or host.endswith("." + site) for site in sites)


def _redirect_host(uri: str) -> str:
    return (urlsplit(uri).hostname or "").lower()


# --- Applications.


def _clean_name(value) -> str:
    name = " ".join(str(value or "").split())[:100]
    return name or "Assistant"


def _clean_redirects(sites: tuple[str, ...], value) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= 10:
        raise McpError("invalid_redirect_uri", "redirect_uris : 1 à 10 adresses")
    uris = []
    for uri in value:
        if not isinstance(uri, str) or len(uri) > 500 or not redirect_allowed(sites, uri):
            raise McpError("invalid_redirect_uri", "Adresse de retour non permise")
        uris.append(uri)
    return uris


def register(conn: sqlite3.Connection, sites: tuple[str, ...], data: dict) -> dict:
    """Inscription dynamique (RFC 7591) : client public, sans secret."""
    if not isinstance(data, dict):
        raise McpError("invalid_client_metadata")
    uris = _clean_redirects(sites, data.get("redirect_uris"))
    method = data.get("token_endpoint_auth_method", "none")
    if method != "none":
        raise McpError("invalid_client_metadata", "Seul un client public (none) est accepté")
    name = _clean_name(data.get("client_name"))
    # Inscriptions jamais suivies d'un accord : oubliées au bout d'un jour.
    conn.execute(
        "DELETE FROM mcp_clients WHERE name_source = 'declared' AND created_at < ?"
        " AND id NOT IN (SELECT client_id FROM mcp_connections) AND id NOT IN (SELECT client_id FROM mcp_requests)",
        (_iso(_now() - timedelta(days=1)),),
    )
    client_id = "pc_" + secrets.token_urlsafe(18)
    conn.execute(
        "INSERT INTO mcp_clients (id, name, name_source, redirect_uris) VALUES (?, ?, 'declared', ?)",
        (client_id, name, json.dumps(uris)),
    )
    return {
        "client_id": client_id,
        "client_name": name,
        "redirect_uris": uris,
        "token_endpoint_auth_method": "none",  # nosec B105  # méthode d'authentification OAuth
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
    }


def fetch_document(url: str) -> dict:
    """Document qui décrit l'application (CIMD). Remplacé dans les tests."""
    with httpx.Client(timeout=5, follow_redirects=False) as http:
        with http.stream("GET", url, headers={"Accept": "application/json"}) as response:
            if response.status_code != 200:
                raise McpError("invalid_client", "Document de l'application introuvable")
            body = b""
            for chunk in response.iter_bytes():
                body += chunk
                if len(body) > DOCUMENT_MAX:
                    raise McpError("invalid_client", "Document de l'application trop long")
    try:
        return json.loads(body)
    except ValueError:
        raise McpError("invalid_client", "Document de l'application illisible") from None


def client(conn: sqlite3.Connection, sites: tuple[str, ...], client_id: str) -> dict:
    """Application connue (inscrite), ou décrite par son document : seulement sur un site permis."""
    if client_id.startswith("https://"):
        if _redirect_host(client_id) in LOCAL_HOSTS or not redirect_allowed(sites, client_id) or len(client_id) > 500:
            raise McpError("invalid_client", "Application d'un site non permis")
        try:
            document = fetch_document(client_id)
        except httpx.HTTPError:
            raise McpError("invalid_client", "Document de l'application injoignable") from None
        if not isinstance(document, dict) or document.get("client_id") != client_id:
            raise McpError("invalid_client", "Document de l'application incohérent")
        uris = _clean_redirects(sites, document.get("redirect_uris"))
        name = _clean_name(document.get("client_name"))
        conn.execute(
            "INSERT INTO mcp_clients (id, name, name_source, redirect_uris) VALUES (?, ?, 'document', ?)"
            " ON CONFLICT (id) DO UPDATE SET name = excluded.name, redirect_uris = excluded.redirect_uris",
            (client_id, name, json.dumps(uris)),
        )
    row = conn.execute("SELECT * FROM mcp_clients WHERE id = ?", (client_id,)).fetchone()
    if row is None:
        raise McpError("invalid_client", "Application inconnue")
    return {"id": row["id"], "name": row["name"], "name_source": row["name_source"], "redirect_uris": json.loads(row["redirect_uris"])}


# --- Demande d'autorisation.


def resource_ok(value: object, base: str) -> bool:
    """Indicateur de ressource (RFC 8707) : absent, ou cette porte MCP elle-même."""
    if value in (None, ""):
        return True
    return isinstance(value, str) and value.rstrip("/") in (f"{base}/mcp", base)


def start(conn: sqlite3.Connection, sites: tuple[str, ...], params: dict, base: str = "") -> str:
    """Contrôle la demande de l'assistant et la met en attente de la personne ; renvoie son id.
    Une erreur avant de connaître une adresse de retour sûre n'y renvoie pas (McpError)."""
    app = client(conn, sites, str(params.get("client_id") or ""))
    redirect_uri = str(params.get("redirect_uri") or "")
    if redirect_uri not in app["redirect_uris"]:
        if redirect_uri or len(app["redirect_uris"]) != 1:
            raise McpError("invalid_request", "Adresse de retour inconnue")
        redirect_uri = app["redirect_uris"][0]
    state = str(params.get("state") or "")[:500]
    back = {"redirect_uri": redirect_uri, "state": state}
    if params.get("response_type") != "code":
        raise McpError("unsupported_response_type", back=back)
    challenge = str(params.get("code_challenge") or "")
    if params.get("code_challenge_method") != "S256" or not 43 <= len(challenge) <= 128:
        raise McpError("invalid_request", "PKCE S256 obligatoire", back=back)
    if base and not resource_ok(params.get("resource"), base):
        raise McpError("invalid_target", "Ressource inconnue", back=back)
    conn.execute("DELETE FROM mcp_requests WHERE expires_at < ?", (_iso(_now()),))
    request_id = secrets.token_urlsafe(18)
    conn.execute(
        "INSERT INTO mcp_requests (id, client_id, redirect_uri, state, code_challenge, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
        (request_id, app["id"], redirect_uri, state, challenge, _iso(_now() + timedelta(seconds=REQUEST_SECONDS))),
    )
    return request_id


def error_redirect(back: dict, code: str, issuer: str) -> str:
    query = {"error": code, "iss": issuer}
    if back.get("state"):
        query["state"] = back["state"]
    return _with_query(back["redirect_uri"], query)


def _with_query(uri: str, query: dict) -> str:
    return uri + ("&" if urlsplit(uri).query else "?") + urlencode(query)


def pending(conn: sqlite3.Connection, request_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT r.*, c.name AS client_name, c.name_source FROM mcp_requests r JOIN mcp_clients c ON c.id = r.client_id"
        " WHERE r.id = ? AND r.expires_at >= ?",
        (request_id, _iso(_now())),
    ).fetchone()
    if row is None:
        raise McpError("expired", "Demande expirée", 404)
    return row


def describe(conn: sqlite3.Connection, request_id: str, user_id: int) -> dict:
    """Ce que montre l'écran « Autoriser »."""
    row = pending(conn, request_id)
    return {
        "client": {"name": row["client_name"], "verified": row["name_source"] == "document"},
        "redirect_host": _redirect_host(row["redirect_uri"]),
        "modules": user_modules(conn, user_id),
    }


def approve(conn: sqlite3.Connection, request_id: str, user_id: int, access: str, modules: list[str], issuer: str) -> str:
    """Accord de la personne : connexion créée, code à usage unique ; renvoie l'adresse de retour."""
    row = pending(conn, request_id)
    if access not in ACCESS:
        raise McpError("access_invalid")
    mine = user_modules(conn, user_id)
    chosen = [module for module in MODULES if module in set(modules)]
    if not chosen or any(module not in mine for module in chosen) or len(chosen) != len(set(modules)):
        raise McpError("modules_invalid")
    epoch = conn.execute("SELECT auth_epoch FROM users WHERE id = ?", (user_id,)).fetchone()["auth_epoch"]
    conn.execute("DELETE FROM mcp_requests WHERE id = ?", (request_id,))
    connection_id = conn.execute(
        "INSERT INTO mcp_connections (user_id, client_id, client_name, name_source, redirect_host, access, modules, auth_epoch)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (user_id, row["client_id"], row["client_name"], row["name_source"], _redirect_host(row["redirect_uri"]),
         access, json.dumps(chosen), epoch),
    ).lastrowid
    code = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO mcp_tokens (hash, connection_id, kind, expires_at, redirect_uri, code_challenge) VALUES (?, ?, 'code', ?, ?, ?)",
        (digest(code), connection_id, _iso(_now() + timedelta(seconds=CODE_SECONDS)), row["redirect_uri"], row["code_challenge"]),
    )
    query = {"code": code, "iss": issuer}
    if row["state"]:
        query["state"] = row["state"]
    return _with_query(row["redirect_uri"], query)


def deny(conn: sqlite3.Connection, request_id: str, issuer: str) -> str:
    row = pending(conn, request_id)
    conn.execute("DELETE FROM mcp_requests WHERE id = ?", (request_id,))
    return error_redirect({"redirect_uri": row["redirect_uri"], "state": row["state"]}, "access_denied", issuer)


# --- Jetons.


def _issue(conn: sqlite3.Connection, connection_id: int) -> dict:
    access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    now = _now()
    conn.executemany(
        "INSERT INTO mcp_tokens (hash, connection_id, kind, expires_at) VALUES (?, ?, ?, ?)",
        [
            (digest(access), connection_id, "access", _iso(now + timedelta(seconds=ACCESS_SECONDS))),
            (digest(refresh), connection_id, "refresh", _iso(now + timedelta(days=REFRESH_DAYS))),
        ],
    )
    conn.execute("DELETE FROM mcp_tokens WHERE connection_id = ? AND expires_at < ?", (connection_id, _iso(now)))
    return {"access_token": access, "token_type": "Bearer", "expires_in": ACCESS_SECONDS, "refresh_token": refresh}  # nosec B105  # type de jeton OAuth


def _token(conn: sqlite3.Connection, value: str, kind: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT t.*, c.client_id, c.user_id FROM mcp_tokens t JOIN mcp_connections c ON c.id = t.connection_id"
        " WHERE t.hash = ? AND t.kind = ? AND t.expires_at >= ?",
        (digest(value or ""), kind, _iso(_now())),
    ).fetchone()


def _pkce_ok(verifier: str, challenge: str) -> bool:
    if not 43 <= len(verifier) <= 128:
        return False
    computed = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return secrets.compare_digest(computed, challenge)


def exchange(conn: sqlite3.Connection, client_id: str, code: str, verifier: str, redirect_uri: str) -> dict:
    row = _token(conn, code, "code")
    if row is None or row["client_id"] != client_id:
        raise McpError("invalid_grant", "Code inconnu ou expiré")
    # Usage unique : le code disparaît même si la suite échoue.
    conn.execute("DELETE FROM mcp_tokens WHERE hash = ?", (row["hash"],))
    if (redirect_uri and redirect_uri != row["redirect_uri"]) or not _pkce_ok(verifier or "", row["code_challenge"]):
        conn.execute("DELETE FROM mcp_connections WHERE id = ?", (row["connection_id"],))
        raise McpError("invalid_grant", "Vérification PKCE ou adresse de retour refusée")
    return _issue(conn, row["connection_id"])


def renew(conn: sqlite3.Connection, client_id: str, refresh_token: str) -> dict:
    """Renouvellement avec rotation : l'ancien jeton de renouvellement ne sert plus. S'il est
    présenté de nouveau (rejeu d'une copie), la connexion entière est retirée (RFC 9700 §4.14.2)."""
    row = _token(conn, refresh_token, "refresh")
    if row is None:
        used = conn.execute(
            "SELECT connection_id FROM mcp_used_refresh WHERE hash = ? AND expires_at >= ?",
            (digest(refresh_token or ""), _iso(_now())),
        ).fetchone()
        if used:
            log.warning("Jeton de renouvellement MCP rejoué : connexion %s retirée", used["connection_id"])
            conn.execute("DELETE FROM mcp_connections WHERE id = ?", (used["connection_id"],))
        raise McpError("invalid_grant", "Jeton de renouvellement inconnu ou expiré")
    if row["client_id"] != client_id or connection(conn, row["connection_id"]) is None:
        raise McpError("invalid_grant", "Jeton de renouvellement inconnu ou expiré")
    conn.execute("DELETE FROM mcp_tokens WHERE hash = ?", (row["hash"],))
    conn.execute("DELETE FROM mcp_used_refresh WHERE expires_at < ?", (_iso(_now()),))
    conn.execute(
        "INSERT OR IGNORE INTO mcp_used_refresh (hash, connection_id, expires_at) VALUES (?, ?, ?)",
        (row["hash"], row["connection_id"], row["expires_at"]),
    )
    return _issue(conn, row["connection_id"])


def revoke(conn: sqlite3.Connection, token: str) -> None:
    """Révocation (RFC 7009) : la connexion entière tombe, quel que soit le jeton donné."""
    row = conn.execute("SELECT connection_id FROM mcp_tokens WHERE hash = ? AND kind != 'code'", (digest(token or ""),)).fetchone()
    if row:
        conn.execute("DELETE FROM mcp_connections WHERE id = ?", (row["connection_id"],))


def connection(conn: sqlite3.Connection, connection_id: int) -> dict | None:
    """Connexion encore valable : compte actif, même époque, accès de l'admin."""
    row = conn.execute(
        "SELECT c.*, u.auth_epoch AS current_epoch FROM mcp_connections c JOIN users u ON u.id = c.user_id WHERE c.id = ?",
        (connection_id,),
    ).fetchone()
    if row is None:
        return None
    if row["auth_epoch"] != row["current_epoch"] or not assistants_allowed(conn, row["user_id"]):
        conn.execute("DELETE FROM mcp_connections WHERE id = ?", (connection_id,))
        return None
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "client_name": row["client_name"],
        "access": row["access"],
        "modules": json.loads(row["modules"]),
        "last_used_at": row["last_used_at"],
    }


def authenticate(conn: sqlite3.Connection, access_token: str) -> dict | None:
    row = _token(conn, access_token, "access")
    if row is None:
        return None
    found = connection(conn, row["connection_id"])
    if found is None:
        return None
    now = _iso(_now())
    # Dernier usage : écrit au plus une fois par minute.
    if not found["last_used_at"] or found["last_used_at"][:16] != now[:16]:
        conn.execute("UPDATE mcp_connections SET last_used_at = ? WHERE id = ?", (now, found["id"]))
    # Modules en vigueur : ceux choisis à l'accord que la personne a toujours.
    found["modules"] = [m for m in found["modules"] if m in user_modules(conn, found["user_id"])]
    return found


# --- Connexions vues par la personne.


def list_connections(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT id FROM mcp_connections WHERE user_id = ? ORDER BY created_at DESC, id DESC", (user_id,)
    ).fetchall()
    result = []
    for row in rows:
        found = connection(conn, row["id"])
        if found is None:
            continue
        detail = conn.execute("SELECT * FROM mcp_connections WHERE id = ?", (row["id"],)).fetchone()
        result.append({
            "id": found["id"],
            "client": {"name": detail["client_name"], "verified": detail["name_source"] == "document"},
            "redirect_host": detail["redirect_host"],
            "access": found["access"],
            "modules": found["modules"],
            "created_at": detail["created_at"],
            "last_used_at": detail["last_used_at"],
        })
    return result


def update_connection(conn: sqlite3.Connection, user_id: int, connection_id: int, access: str, modules: list[str]) -> bool:
    """La personne change l'accès ou les modules d'une connexion ; effet dès la requête suivante de l'assistant."""
    if connection(conn, connection_id) is None:
        return False
    if access not in ACCESS:
        raise McpError("access_invalid")
    mine = user_modules(conn, user_id)
    chosen = [module for module in MODULES if module in set(modules)]
    if not chosen or any(module not in mine for module in chosen) or len(chosen) != len(modules):
        raise McpError("modules_invalid")
    return conn.execute(
        "UPDATE mcp_connections SET access = ?, modules = ? WHERE id = ? AND user_id = ?",
        (access, json.dumps(chosen), connection_id, user_id),
    ).rowcount == 1


def disconnect(conn: sqlite3.Connection, user_id: int, connection_id: int | None = None) -> int:
    if connection_id is None:
        return conn.execute("DELETE FROM mcp_connections WHERE user_id = ?", (user_id,)).rowcount
    return conn.execute("DELETE FROM mcp_connections WHERE id = ? AND user_id = ?", (connection_id, user_id)).rowcount


# --- Journal.


def prune_log(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM mcp_log WHERE at < ?", (_iso(_now() - timedelta(days=LOG_DAYS)),))


def log_write(conn: sqlite3.Connection, connection_id: int, tool: str, summary: str, target_type: str | None, target_id: int | None) -> None:
    conn.execute(
        "INSERT INTO mcp_log (connection_id, kind, tool, summary, target_type, target_id) VALUES (?, 'write', ?, ?, ?, ?)",
        (connection_id, tool, summary[:300], target_type, target_id),
    )


def log_read(conn: sqlite3.Connection, connection_id: int, tool: str) -> None:
    """Lectures : une ligne par jour et par outil, avec le nombre d'appels."""
    day = _iso(_now())[:10]
    updated = conn.execute(
        "UPDATE mcp_log SET count = count + 1, at = ? WHERE connection_id = ? AND kind = 'read' AND tool = ? AND substr(at, 1, 10) = ?",
        (_iso(_now()), connection_id, tool, day),
    ).rowcount
    if not updated:
        conn.execute("INSERT INTO mcp_log (connection_id, kind, tool) VALUES (?, 'read', ?)", (connection_id, tool))


def read_log(conn: sqlite3.Connection, user_id: int, connection_id: int) -> list[dict] | None:
    owner = conn.execute("SELECT 1 FROM mcp_connections WHERE id = ? AND user_id = ?", (connection_id, user_id)).fetchone()
    if owner is None:
        return None
    prune_log(conn)
    rows = conn.execute(
        "SELECT at, kind, tool, summary, target_type, target_id, count FROM mcp_log WHERE connection_id = ? ORDER BY at DESC, id DESC LIMIT 200",
        (connection_id,),
    )
    return [dict(row) for row in rows]
