"""Journal des événements de sécurité : en base (table `audit_log`, gardée un an)
et dans le journal du serveur (niveau INFO).

Une ligne dit quoi (`action`), qui l'a fait (`actor_id`), sur quel compte
(`target_id`), depuis quelle adresse, avec un court détail (jamais de secret ni
de mot de passe).
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime, timedelta

log = logging.getLogger("popote.audit")
KEEP_DAYS = 365
PAGE = 100
DETAIL_MAX = 200

ACTIONS = frozenset({
    "setup", "login", "login_failed", "logout", "logout_others",
    "password_changed", "password_reset", "account_created", "account_updated", "account_deleted",
    "totp_enabled", "totp_disabled", "recovery_codes", "oidc_linked", "oidc_unlinked",
    "request_accepted", "request_refused", "restore", "restore_reverted", "mcp_granted", "mcp_revoked",
    "local_hosts", "oidc_secret", "browser_name",
})


def record(
    conn: sqlite3.Connection,
    action: str,
    *,
    actor: int | None = None,
    target: int | None = None,
    ip: str = "",
    detail: str = "",
) -> None:
    if action not in ACTIONS:
        raise ValueError(action)
    detail = " ".join(str(detail or "").split())[:DETAIL_MAX]
    conn.execute(
        "INSERT INTO audit_log (action, actor_id, target_id, ip, detail) VALUES (?, ?, ?, ?, ?)",
        (action, actor, target, (ip or "")[:64], detail),
    )
    limit = (datetime.now(UTC) - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute("DELETE FROM audit_log WHERE at < ?", (limit,))
    log.info("audit %s actor=%s target=%s ip=%s %s", action, actor, target, ip, detail)


def entries(conn: sqlite3.Connection, before: int | None = None, limit: int = PAGE) -> dict:
    """Les dernières lignes, de la plus récente à la plus ancienne ; `before` pour la page suivante."""
    rows = conn.execute(
        "SELECT a.*, actor.display_name AS actor_name, target.display_name AS target_name"
        " FROM audit_log a LEFT JOIN users actor ON actor.id = a.actor_id LEFT JOIN users target ON target.id = a.target_id"
        " WHERE (? IS NULL OR a.id < ?) ORDER BY a.id DESC LIMIT ?",
        (before, before, limit + 1),
    ).fetchall()
    items = [
        {
            "id": r["id"], "at": r["at"], "action": r["action"], "ip": r["ip"], "detail": r["detail"],
            "actor": r["actor_name"], "target": r["target_name"],
        }
        for r in rows[:limit]
    ]
    return {"entries": items, "more": len(rows) > limit}
