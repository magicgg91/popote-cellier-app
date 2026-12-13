"""Comptes : création, mots de passe, liaison au fournisseur OIDC, demandes de compte.

Règles (les mêmes que Listo) :
- le premier compte, créé au premier lancement, est administrateur ;
- l'admin crée les autres comptes, avec un mot de passe provisoire à changer
  à la première connexion ;
- une connexion OIDC ouvre le compte relié à ce « sub » ; sinon une demande de
  compte part à l'admin. Un compte local n'est jamais relié d'office d'après
  son identifiant : la personne le relie depuis une session ouverte, mot de
  passe redonné (`link_oidc`) ;
- il reste toujours au moins un admin actif qui peut entrer par mot de passe,
  pour le jour où le fournisseur est en panne.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

from . import changelog, passwords

USERNAME = re.compile(r"^[a-z0-9._-]{2,50}$")
NAME_MAX = 80
MAX_PENDING_REQUESTS = 20
REFUSED_DAYS = 30
_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


class AccountError(Exception):
    """Refus expliqué par un code (traduit dans l'interface) et un statut HTTP."""

    def __init__(self, code: str, status: int = 409):
        super().__init__(code)
        self.code = code
        self.status = status


@contextmanager
def transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def clean_username(value: object) -> str:
    username = str(value or "").strip().lower()
    if not USERNAME.match(username):
        raise AccountError("username_invalid", 422)
    return username


def clean_name(value: object, fallback: str) -> str:
    name = " ".join(str(value or "").split())[:NAME_MAX]
    return name or fallback


def count(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def get(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def by_username(conn: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE username = ?", (username.strip().lower(),)).fetchone()


def _insert(
    conn: sqlite3.Connection,
    username: str,
    display_name: str,
    *,
    is_admin: bool = False,
    password_hash: str | None = None,
    must_change: bool = False,
    oidc_sub: str | None = None,
    oidc_only: bool = False,
) -> int:
    if by_username(conn, username):
        raise AccountError("username_taken")
    cur = conn.execute(
        "INSERT INTO users (username, display_name, is_admin, password_hash, must_change_password, oidc_sub, oidc_only)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (username, display_name, int(is_admin), password_hash, int(must_change), oidc_sub, int(oidc_only)),
    )
    conn.execute("INSERT INTO user_settings (user_id) VALUES (?)", (cur.lastrowid,))
    changelog.welcome(conn, cur.lastrowid)
    return cur.lastrowid


def create(
    conn: sqlite3.Connection,
    username: str,
    display_name: str = "",
    *,
    is_admin: bool = False,
    password: str | None = None,
    must_change: bool = False,
    oidc_only: bool = False,
) -> int:
    """Crée un compte ; sans mot de passe, il n'entre que par le fournisseur OIDC."""
    username = clean_username(username)
    # Un mot de passe provisoire (à changer) est tiré au hasard : seule la longueur compte.
    if password is not None and (error := passwords.problem(password, "" if must_change else username)):
        if not (must_change and error == "password_common"):
            raise AccountError(error, 422)
    digest = passwords.hash_password(password) if password is not None else None
    with transaction(conn):
        return _insert(
            conn, username, clean_name(display_name, username), is_admin=is_admin,
            password_hash=digest, must_change=must_change and digest is not None, oidc_only=oidc_only,
        )


def setup_first_admin(conn: sqlite3.Connection, username: str, display_name: str, password: str) -> int:
    """Premier lancement : crée le compte admin, seulement si aucun compte n'existe."""
    username = clean_username(username)
    if error := passwords.problem(password, username):
        raise AccountError(error, 422)
    digest = passwords.hash_password(password)
    with transaction(conn):
        if count(conn):
            raise AccountError("setup_done", 409)
        return _insert(conn, username, clean_name(display_name, username), is_admin=True, password_hash=digest)


def ensure_dev_user(conn: sqlite3.Connection, name: str) -> int:
    """Développement : compte sans mot de passe au nom donné, admin s'il est le premier."""
    username = re.sub(r"[^a-z0-9._-]", "", name.lower())[:50] or "dev"
    username = username if len(username) >= 2 else f"{username}-dev"
    with transaction(conn):
        row = by_username(conn, username)
        if row:
            return row["id"]
        return _insert(conn, username, clean_name(name, username), is_admin=count(conn) == 0)


def password_login(conn: sqlite3.Connection, username: str, password: str) -> sqlite3.Row | None:
    """Compte dont le mot de passe est juste, sinon None (même durée si l'identifiant est inconnu)."""
    row = by_username(conn, username or "")
    digest = row["password_hash"] if row and row["password_hash"] else passwords.dummy_hash()
    ok = passwords.verify(password, digest)
    if not (ok and row and row["password_hash"]):
        return None
    if passwords.needs_rehash(row["password_hash"]):
        # Empreinte refaite avec les réglages actuels (plus forts), sans fermer de session.
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (passwords.hash_password(password), row["id"]))
    return row


def touch_login(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(f"UPDATE users SET last_login_at = {_NOW} WHERE id = ?", (user_id,))


def _bump(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute("UPDATE users SET auth_epoch = auth_epoch + 1 WHERE id = ?", (user_id,))


def _check_admin_fallback(conn: sqlite3.Connection) -> None:
    """Au moins un admin actif doit pouvoir entrer par mot de passe."""
    row = conn.execute(
        "SELECT 1 FROM users WHERE is_admin = 1 AND active = 1 AND oidc_only = 0 AND password_hash IS NOT NULL"
    ).fetchone()
    if row is None:
        raise AccountError("last_admin")


def set_password(conn: sqlite3.Connection, user_id: int, password: str, *, must_change: bool = False) -> None:
    """Nouveau mot de passe : ferme les autres sessions du compte. Un mot de passe
    provisoire (`must_change`) est tiré au hasard : seule sa longueur est vérifiée."""
    row = get(conn, user_id)
    error = passwords.problem(password, "" if must_change or row is None else row["username"])
    if error and not (must_change and error == "password_common"):
        raise AccountError(error, 422)
    digest = passwords.hash_password(password)
    with transaction(conn):
        conn.execute(
            "UPDATE users SET password_hash = ?, must_change_password = ? WHERE id = ?",
            (digest, int(must_change), user_id),
        )
        _bump(conn, user_id)


def reset_password(conn: sqlite3.Connection, user_id: int) -> str:
    """L'admin donne un mot de passe provisoire, renvoyé une seule fois."""
    row = get(conn, user_id)
    if row is None:
        raise AccountError("not_found", 404)
    if row["oidc_only"]:
        raise AccountError("oidc_only")
    temporary = passwords.random_password()
    set_password(conn, user_id, temporary, must_change=True)
    return temporary


def update(
    conn: sqlite3.Connection,
    user_id: int,
    *,
    display_name: str | None = None,
    is_admin: bool | None = None,
    active: bool | None = None,
    oidc_only: bool | None = None,
) -> None:
    """Changements faits par l'admin, refusés s'ils retirent le dernier admin à mot de passe."""
    with transaction(conn):
        row = get(conn, user_id)
        if row is None:
            raise AccountError("not_found", 404)
        if display_name is not None:
            conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (clean_name(display_name, row["username"]), user_id))
        if is_admin is not None:
            conn.execute("UPDATE users SET is_admin = ? WHERE id = ?", (int(is_admin), user_id))
        if active is not None:
            conn.execute("UPDATE users SET active = ? WHERE id = ?", (int(active), user_id))
            if not active:
                _bump(conn, user_id)
        if oidc_only is not None:
            # Le mot de passe est gardé mais refusé ; les sessions ouvertes par mot de passe tombent.
            conn.execute("UPDATE users SET oidc_only = ?, must_change_password = 0 WHERE id = ?", (int(oidc_only), user_id))
        _check_admin_fallback(conn)


def link_oidc(conn: sqlite3.Connection, user_id: int, sub: str) -> None:
    """Relie le compte à cette identité du fournisseur (demandé depuis une session ouverte)."""
    with transaction(conn):
        row = get(conn, user_id)
        if row is None:
            raise AccountError("not_found", 404)
        other = conn.execute("SELECT id FROM users WHERE oidc_sub = ?", (sub,)).fetchone()
        if other is not None and other["id"] != user_id:
            raise AccountError("oidc_taken")
        if row["oidc_sub"] is not None and row["oidc_sub"] != sub:
            raise AccountError("oidc_linked")
        conn.execute("UPDATE users SET oidc_sub = ? WHERE id = ?", (sub, user_id))
        # Une demande de compte en attente pour cette identité n'a plus d'objet.
        conn.execute("DELETE FROM account_requests WHERE oidc_sub = ?", (sub,))


def unlink_oidc(conn: sqlite3.Connection, user_id: int) -> None:
    """Délie le compte : la personne pourra le relier de nouveau depuis Mon compte."""
    with transaction(conn):
        if get(conn, user_id) is None:
            raise AccountError("not_found", 404)
        conn.execute("UPDATE users SET oidc_sub = NULL WHERE id = ?", (user_id,))
        _bump(conn, user_id)


def delete(conn: sqlite3.Connection, user_id: int) -> dict:
    """Supprime le compte et ses données personnelles (droit à l'effacement).

    - Un foyer dont la personne était seule membre disparaît, avec son stock et sa cave.
    - Un foyer partagé reste ; s'il lui appartenait, il passe à un copropriétaire,
      sinon au membre le plus ancien, avec tous les accès.
    - Les recettes, partagées par la famille, restent, sans auteur ; de même pour les
      repas prévus et partagés qu'elle a créés. Ses notes, favoris, avis, sessions,
      connexions et clés partent avec le compte (clés étrangères en cascade).
    Renvoie le nombre de foyers supprimés et transmis.
    """
    with transaction(conn):
        row = get(conn, user_id)
        if row is None:
            raise AccountError("not_found", 404)
        removed = handed = 0
        rows = conn.execute("SELECT household_id, role FROM household_members WHERE user_id = ?", (user_id,)).fetchall()
        for member in rows:
            household = member["household_id"]
            heir = conn.execute(
                "SELECT user_id FROM household_members WHERE household_id = ? AND user_id != ?"
                " ORDER BY role = 'coowner' DESC, joined_at, user_id LIMIT 1",
                (household, user_id),
            ).fetchone()
            if heir is None:
                conn.execute("DELETE FROM households WHERE id = ?", (household,))
                removed += 1
            elif member["role"] == "owner":
                conn.execute("DELETE FROM household_members WHERE household_id = ? AND user_id = ?", (household, user_id))
                conn.execute(
                    "UPDATE household_members SET role = 'owner', stock_access = 'write', cellar_access = 'write',"
                    " cellar_all_types = 1, cellar_all_places = 1 WHERE household_id = ? AND user_id = ?",
                    (household, heir["user_id"]),
                )
                conn.execute("DELETE FROM household_cellar_types WHERE household_id = ? AND user_id = ?", (household, heir["user_id"]))
                conn.execute("DELETE FROM household_cellar_places WHERE household_id = ? AND user_id = ?", (household, heir["user_id"]))
                handed += 1
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        if row["is_admin"]:
            _check_admin_fallback(conn)
    return {"households_deleted": removed, "households_handed": handed}


def list_accounts(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM users ORDER BY active DESC, lower(display_name), id")
    return [public(row) for row in rows]


def public(row: sqlite3.Row) -> dict:
    """Ce que l'administration montre d'un compte (jamais d'empreinte ni de secret)."""
    return {
        "id": row["id"],
        "username": row["username"],
        "name": row["display_name"],
        "is_admin": bool(row["is_admin"]),
        "active": bool(row["active"]),
        "has_password": row["password_hash"] is not None and not row["oidc_only"],
        "must_change_password": bool(row["must_change_password"]),
        "oidc_linked": row["oidc_sub"] is not None,
        "oidc_only": bool(row["oidc_only"]),
        "totp": bool(row["totp_enabled"]),
        "last_login_at": row["last_login_at"],
    }


# --- Connexion par le fournisseur OIDC.


def resolve_oidc(conn: sqlite3.Connection, sub: str, username: str, display_name: str) -> tuple[str, int | None]:
    """Compte ouvert par une identité OIDC : ("ok", id), ("disabled", None), ou une demande : ("request" | "pending" | "request_refused" | "full", None)."""
    with transaction(conn):
        row = conn.execute("SELECT * FROM users WHERE oidc_sub = ?", (sub,)).fetchone()
        if row is None:
            return _request(conn, sub, username, display_name), None
        if not row["active"]:
            return "disabled", None
        if row["must_change_password"]:
            # Mot de passe provisoire jamais utilisé : inutile avec le fournisseur, il est effacé.
            conn.execute(
                "UPDATE users SET password_hash = ?, must_change_password = 0 WHERE id = ?",
                (passwords.hash_password(passwords.random_password()), row["id"]),
            )
        return "ok", row["id"]


def _request(conn: sqlite3.Connection, sub: str, username: str, display_name: str) -> str:
    limit = (datetime.now(UTC) - timedelta(days=REFUSED_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("DELETE FROM account_requests WHERE status = 'refused' AND refused_at < ?", (limit,))
    existing = conn.execute("SELECT status FROM account_requests WHERE oidc_sub = ?", (sub,)).fetchone()
    if existing:
        return "pending" if existing["status"] == "pending" else "request_refused"
    pending = conn.execute("SELECT COUNT(*) FROM account_requests WHERE status = 'pending'").fetchone()[0]
    if pending >= MAX_PENDING_REQUESTS:
        return "full"
    suggested = re.sub(r"[^a-z0-9._-]", "", (username or "").lower())[:50]
    conn.execute(
        "INSERT INTO account_requests (oidc_sub, username, display_name) VALUES (?, ?, ?)",
        (sub, suggested, clean_name(display_name, suggested)[:NAME_MAX]),
    )
    return "request"


def list_requests(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT id, username, display_name, created_at FROM account_requests WHERE status = 'pending' ORDER BY id")
    return [{"id": r["id"], "username": r["username"], "name": r["display_name"], "created_at": r["created_at"]} for r in rows]


def accept_request(conn: sqlite3.Connection, request_id: int, username: str, display_name: str, is_admin: bool = False) -> int:
    """Crée le compte relié à cette identité, « fournisseur seulement »."""
    username = clean_username(username)
    with transaction(conn):
        req = conn.execute("SELECT * FROM account_requests WHERE id = ? AND status = 'pending'", (request_id,)).fetchone()
        if req is None:
            raise AccountError("not_found", 404)
        if conn.execute("SELECT 1 FROM users WHERE oidc_sub = ?", (req["oidc_sub"],)).fetchone():
            raise AccountError("oidc_taken")
        user_id = _insert(
            conn, username, clean_name(display_name, username), is_admin=is_admin,
            oidc_sub=req["oidc_sub"], oidc_only=True,
        )
        conn.execute("DELETE FROM account_requests WHERE id = ?", (request_id,))
        return user_id


def refuse_request(conn: sqlite3.Connection, request_id: int) -> None:
    with transaction(conn):
        cur = conn.execute(
            f"UPDATE account_requests SET status = 'refused', refused_at = {_NOW} WHERE id = ? AND status = 'pending'",
            (request_id,),
        )
        if cur.rowcount == 0:
            raise AccountError("not_found", 404)
