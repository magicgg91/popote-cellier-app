"""Secours : redonne l'accès à un compte quand plus aucun admin ne peut se connecter.

    docker exec popote-cellier python -m app.rescue <identifiant>

Le compte devient admin, actif et « mot de passe ou OIDC » ; sa double
authentification est retirée ; un mot de passe provisoire s'affiche, à
changer à la première connexion. Toutes ses sessions sont fermées.
"""

from __future__ import annotations

import sys

from . import accounts, twofactor
from .config import Settings
from .db import connect, migrate


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("Usage : python -m app.rescue <identifiant>", file=sys.stderr)
        return 2
    settings = Settings.from_env()
    conn = connect(settings.db_path)
    try:
        migrate(conn)
        row = accounts.by_username(conn, argv[0])
        if row is None:
            names = ", ".join(r["username"] for r in conn.execute("SELECT username FROM users ORDER BY username"))
            print(f"Compte inconnu : {argv[0]}. Comptes : {names or 'aucun'}", file=sys.stderr)
            return 1
        with accounts.transaction(conn):
            conn.execute("UPDATE users SET is_admin = 1, active = 1, oidc_only = 0 WHERE id = ?", (row["id"],))
        twofactor.disable(conn, row["id"])
        temporary = accounts.passwords.random_password()
        accounts.set_password(conn, row["id"], temporary, must_change=True)
    finally:
        conn.close()
    print(f"Compte « {row['username']} » : admin, mot de passe provisoire : {temporary}")
    print("À changer à la première connexion. Si POPOTE_LOCAL_LOGIN=off, retirez cette ligne d'abord.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
