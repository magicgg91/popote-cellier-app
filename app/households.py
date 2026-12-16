"""Foyers : personnes, demandes pour entrer, accès au stock et à la cave.

Le propriétaire (un seul par foyer) et les copropriétaires règlent les personnes
et leurs accès ; ils ont eux-mêmes tous les accès. Les autres personnes ont, pour
le stock et pour la cave séparément, « none », « read » ou « write » ; l'accès à
la cave peut se limiter à certains types de bouteilles et à certains emplacements.

Ce module ne suppose aucun module fonctionnel actif : le stock et la cave
s'appuient sur `access()` pour savoir ce qu'une personne peut voir ou changer.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager

from . import equipment

LEVELS = ("none", "read", "write")
CELLAR_TYPES = ("wine", "beer", "whisky", "rum", "gin", "other_spirit")
MANAGERS = ("owner", "coowner")
NAME_MAX = 60
FULL_ACCESS = {"stock": "write", "cellar": "write", "cellar_types": None, "cellar_places": None}
NO_ACCESS = {"stock": "none", "cellar": "none", "cellar_types": None, "cellar_places": None}


class HouseholdError(Exception):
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
    except Exception:
        conn.execute("ROLLBACK")
        raise


def clean_name(name: str) -> str:
    name = " ".join((name or "").split())
    if not 1 <= len(name) <= NAME_MAX:
        raise HouseholdError("name_invalid", 422)
    return name


def clean_access(access: dict) -> dict:
    """Accès complet et valide : {"stock", "cellar", "cellar_types" et "cellar_places" : None ou liste}.

    None : sans limite. Une liste ne peut pas être vide ; les deux limites s'ajoutent
    (par exemple les whiskys du bar du salon)."""
    stock, cellar = access.get("stock", "none"), access.get("cellar", "none")
    if stock not in LEVELS or cellar not in LEVELS:
        raise HouseholdError("access_invalid", 422)
    types, places = access.get("cellar_types"), access.get("cellar_places")
    if cellar == "none" or types is None:
        types = None
    else:
        if not types or any(t not in CELLAR_TYPES for t in types):
            raise HouseholdError("access_invalid", 422)
        types = [t for t in CELLAR_TYPES if t in types]
    if cellar == "none" or places is None:
        places = None
    else:
        if not places or any(not isinstance(p, int) or isinstance(p, bool) for p in places):
            raise HouseholdError("access_invalid", 422)
        places = sorted(set(places))
    return {"stock": stock, "cellar": cellar, "cellar_types": types, "cellar_places": places}


def _member(conn: sqlite3.Connection, household_id: int, user_id: int):
    return conn.execute(
        "SELECT * FROM household_members WHERE household_id = ? AND user_id = ?", (household_id, user_id)
    ).fetchone()


def _row_access(conn: sqlite3.Connection, row) -> dict:
    if row["role"] in MANAGERS:
        return dict(FULL_ACCESS)
    types = None
    if not row["cellar_all_types"]:
        found = {
            r["type"]
            for r in conn.execute(
                "SELECT type FROM household_cellar_types WHERE household_id = ? AND user_id = ?",
                (row["household_id"], row["user_id"]),
            )
        }
        types = [t for t in CELLAR_TYPES if t in found]
    places = None
    if not row["cellar_all_places"]:
        places = [
            r["place_id"]
            for r in conn.execute(
                "SELECT place_id FROM household_cellar_places WHERE household_id = ? AND user_id = ? ORDER BY place_id",
                (row["household_id"], row["user_id"]),
            )
        ]
    return {"stock": row["stock_access"], "cellar": row["cellar_access"], "cellar_types": types, "cellar_places": places}


def access(conn: sqlite3.Connection, household_id: int, user_id: int) -> dict:
    """Ce que la personne peut faire dans le foyer ; « none » partout si elle n'en est pas."""
    row = _member(conn, household_id, user_id)
    if row is None:
        return dict(NO_ACCESS)
    return _row_access(conn, row)


def _write_access(conn: sqlite3.Connection, household_id: int, user_id: int, value: dict) -> None:
    places = value.get("cellar_places")
    if places is not None:
        marks = ",".join("?" * len(places))
        known = conn.execute(
            f"SELECT COUNT(*) FROM cellar_places WHERE household_id = ? AND id IN ({marks})", (household_id, *places)
        ).fetchone()[0]
        if known != len(places):
            raise HouseholdError("access_invalid", 422)
    conn.execute(
        "UPDATE household_members SET stock_access = ?, cellar_access = ?, cellar_all_types = ?, cellar_all_places = ?"
        " WHERE household_id = ? AND user_id = ?",
        (value["stock"], value["cellar"], int(value["cellar_types"] is None), int(places is None), household_id, user_id),
    )
    conn.execute("DELETE FROM household_cellar_places WHERE household_id = ? AND user_id = ?", (household_id, user_id))
    conn.executemany(
        "INSERT INTO household_cellar_places (household_id, user_id, place_id) VALUES (?, ?, ?)",
        [(household_id, user_id, p) for p in places or []],
    )
    conn.execute("DELETE FROM household_cellar_types WHERE household_id = ? AND user_id = ?", (household_id, user_id))
    conn.executemany(
        "INSERT INTO household_cellar_types (household_id, user_id, type) VALUES (?, ?, ?)",
        [(household_id, user_id, t) for t in value["cellar_types"] or []],
    )


def _exists(conn: sqlite3.Connection, household_id: int) -> bool:
    return conn.execute("SELECT 1 FROM households WHERE id = ?", (household_id,)).fetchone() is not None


def _manager(conn: sqlite3.Connection, household_id: int, actor: int):
    """Ligne de la personne qui agit ; refus si elle ne gère pas le foyer."""
    row = _member(conn, household_id, actor)
    if row is None:
        raise HouseholdError("not_found", 404)
    if row["role"] not in MANAGERS:
        raise HouseholdError("manager_only", 403)
    return row


# --- Lecture


def overview(conn: sqlite3.Connection, user_id: int) -> dict:
    """Mes foyers (avec mes accès) et les autres foyers (nom et propriétaire seulement)."""
    mine = []
    for row in conn.execute(
        "SELECT m.*, h.name FROM household_members m JOIN households h ON h.id = m.household_id"
        " WHERE m.user_id = ? ORDER BY h.name COLLATE NOCASE, h.id",
        (user_id,),
    ).fetchall():
        manager = row["role"] in MANAGERS
        members = conn.execute(
            "SELECT u.id, u.display_name AS name FROM household_members m JOIN users u ON u.id = m.user_id"
            " WHERE m.household_id = ? ORDER BY m.joined_at, u.id",
            (row["household_id"],),
        ).fetchall()
        pending = (
            conn.execute("SELECT COUNT(*) FROM household_requests WHERE household_id = ?", (row["household_id"],)).fetchone()[0]
            if manager
            else 0
        )
        mine.append({
            "id": row["household_id"],
            "name": row["name"],
            "role": row["role"],
            "access": _row_access(conn, row),
            "members": [dict(m) for m in members],
            "pending_requests": pending,
        })
    others = [
        {"id": row["id"], "name": row["name"], "owner": row["owner"], "requested": bool(row["requested"])}
        for row in conn.execute(
            "SELECT h.id, h.name, u.display_name AS owner,"
            " EXISTS (SELECT 1 FROM household_requests r WHERE r.household_id = h.id AND r.user_id = ?) AS requested"
            " FROM households h"
            " LEFT JOIN household_members o ON o.household_id = h.id AND o.role = 'owner'"
            " LEFT JOIN users u ON u.id = o.user_id"
            " WHERE NOT EXISTS (SELECT 1 FROM household_members m WHERE m.household_id = h.id AND m.user_id = ?)"
            " ORDER BY h.name COLLATE NOCASE, h.id",
            (user_id, user_id),
        )
    ]
    return {"mine": mine, "others": others}


def detail(conn: sqlite3.Connection, household_id: int, user_id: int) -> dict:
    """Fiche d'un foyer pour une personne qui en fait partie ; les accès des autres
    et les demandes ne sont donnés qu'à ceux qui gèrent le foyer."""
    me = _member(conn, household_id, user_id)
    if me is None:
        raise HouseholdError("not_found", 404)
    manager = me["role"] in MANAGERS
    name = conn.execute("SELECT name FROM households WHERE id = ?", (household_id,)).fetchone()["name"]
    members = []
    for row in conn.execute(
        "SELECT m.*, u.display_name, u.username FROM household_members m JOIN users u ON u.id = m.user_id"
        " WHERE m.household_id = ? ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'coowner' THEN 1 ELSE 2 END, m.joined_at, u.id",
        (household_id,),
    ).fetchall():
        members.append({
            "id": row["user_id"],
            "name": row["display_name"],
            "username": row["username"],
            "role": row["role"],
            "access": _row_access(conn, row) if manager or row["user_id"] == user_id else None,
        })
    requests = []
    if manager:
        requests = [
            dict(r)
            for r in conn.execute(
                "SELECT u.id, u.display_name AS name, u.username, r.created_at FROM household_requests r"
                " JOIN users u ON u.id = r.user_id WHERE r.household_id = ? ORDER BY r.created_at, u.id",
                (household_id,),
            )
        ]
    return {
        "id": household_id,
        "name": name,
        "role": me["role"],
        "access": _row_access(conn, me),
        "can_manage": manager,
        "equipment": equipment.of_household(conn, household_id),
        "equipment_keys": list(equipment.KEYS),
        "auto_translate": bool(conn.execute("SELECT auto_translate FROM households WHERE id = ?", (household_id,)).fetchone()["auto_translate"]),
        "members": members,
        "requests": requests,
        "cellar_types": list(CELLAR_TYPES),
        "cellar_places": [
            dict(r)
            for r in conn.execute(
                "SELECT id, room, name FROM cellar_places WHERE household_id = ? ORDER BY position, id", (household_id,)
            )
        ],
    }


# --- Foyer


def create(conn: sqlite3.Connection, user_id: int, name: str) -> int:
    name = clean_name(name)
    with transaction(conn):
        household_id = conn.execute("INSERT INTO households (name) VALUES (?)", (name,)).lastrowid
        conn.execute(
            "INSERT INTO household_members (household_id, user_id, role, stock_access, cellar_access)"
            " VALUES (?, ?, 'owner', 'write', 'write')",
            (household_id, user_id),
        )
    return household_id


def rename(conn: sqlite3.Connection, household_id: int, actor: int, name: str) -> None:
    name = clean_name(name)
    _manager(conn, household_id, actor)
    conn.execute("UPDATE households SET name = ? WHERE id = ?", (name, household_id))


def set_equipment(conn: sqlite3.Connection, household_id: int, actor: int, values: list[str] | None) -> None:
    _manager(conn, household_id, actor)
    equipment.set_household(conn, household_id, values)


def set_auto_translate(conn: sqlite3.Connection, household_id: int, actor: int, on: bool) -> None:
    """Traduire automatiquement les nouvelles recettes et fiches du foyer (gestionnaires seulement)."""
    _manager(conn, household_id, actor)
    conn.execute("UPDATE households SET auto_translate = ? WHERE id = ?", (int(on), household_id))


def delete(conn: sqlite3.Connection, household_id: int, actor: int) -> None:
    """Supprime le foyer et tout ce qui lui appartient : propriétaire seulement."""
    if _manager(conn, household_id, actor)["role"] != "owner":
        raise HouseholdError("owner_only", 403)
    conn.execute("DELETE FROM households WHERE id = ?", (household_id,))


# --- Demandes


def request_join(conn: sqlite3.Connection, household_id: int, user_id: int) -> None:
    if not _exists(conn, household_id):
        raise HouseholdError("not_found", 404)
    if _member(conn, household_id, user_id) is not None:
        raise HouseholdError("already_member")
    conn.execute(
        "INSERT INTO household_requests (household_id, user_id) VALUES (?, ?) ON CONFLICT DO NOTHING",
        (household_id, user_id),
    )


def cancel_request(conn: sqlite3.Connection, household_id: int, user_id: int) -> None:
    conn.execute("DELETE FROM household_requests WHERE household_id = ? AND user_id = ?", (household_id, user_id))


def _pending(conn: sqlite3.Connection, household_id: int, user_id: int) -> bool:
    return conn.execute(
        "SELECT 1 FROM household_requests WHERE household_id = ? AND user_id = ?", (household_id, user_id)
    ).fetchone() is not None


def accept(conn: sqlite3.Connection, household_id: int, actor: int, user_id: int, value: dict) -> None:
    """Fait entrer la personne qui l'a demandé, avec les accès choisis."""
    value = clean_access(value)
    with transaction(conn):
        _manager(conn, household_id, actor)
        if not _pending(conn, household_id, user_id):
            raise HouseholdError("request_not_found", 404)
        conn.execute("DELETE FROM household_requests WHERE household_id = ? AND user_id = ?", (household_id, user_id))
        conn.execute("INSERT INTO household_members (household_id, user_id) VALUES (?, ?)", (household_id, user_id))
        _write_access(conn, household_id, user_id, value)


def refuse(conn: sqlite3.Connection, household_id: int, actor: int, user_id: int) -> None:
    _manager(conn, household_id, actor)
    if not _pending(conn, household_id, user_id):
        raise HouseholdError("request_not_found", 404)
    cancel_request(conn, household_id, user_id)


# --- Personnes


def _target(conn: sqlite3.Connection, household_id: int, actor_row, user_id: int):
    """Personne que l'on règle : pas soi-même, pas le propriétaire, et un
    copropriétaire ne règle pas un autre copropriétaire."""
    target = _member(conn, household_id, user_id)
    if target is None:
        raise HouseholdError("member_not_found", 404)
    if user_id == actor_row["user_id"]:
        raise HouseholdError("self")
    if target["role"] == "owner" or (target["role"] == "coowner" and actor_row["role"] != "owner"):
        raise HouseholdError("owner_only", 403)
    return target


def update_member(
    conn: sqlite3.Connection, household_id: int, actor: int, user_id: int, value: dict | None = None, coowner: bool | None = None
) -> None:
    """Change les accès d'une personne et, pour le propriétaire seulement, son rôle de copropriétaire.
    Une personne qui cesse d'être copropriétaire garde tous les accès, à régler ensuite."""
    if value is not None:
        value = clean_access(value)
    with transaction(conn):
        actor_row = _manager(conn, household_id, actor)
        target = _target(conn, household_id, actor_row, user_id)
        if coowner is not None and coowner != (target["role"] == "coowner"):
            if actor_row["role"] != "owner":
                raise HouseholdError("owner_only", 403)
            conn.execute(
                "UPDATE household_members SET role = ? WHERE household_id = ? AND user_id = ?",
                ("coowner" if coowner else "member", household_id, user_id),
            )
            if not coowner and value is None:
                _write_access(conn, household_id, user_id, FULL_ACCESS)
        if value is not None:
            _write_access(conn, household_id, user_id, value)


def remove_member(conn: sqlite3.Connection, household_id: int, actor: int, user_id: int) -> None:
    """Retire une personne du foyer ; avec actor == user_id, la personne quitte le foyer."""
    with transaction(conn):
        if actor == user_id:
            row = _member(conn, household_id, actor)
            if row is None:
                raise HouseholdError("not_found", 404)
            if row["role"] == "owner":
                raise HouseholdError("owner_leaves")
        else:
            _target(conn, household_id, _manager(conn, household_id, actor), user_id)
        conn.execute("DELETE FROM household_members WHERE household_id = ? AND user_id = ?", (household_id, user_id))


def transfer(conn: sqlite3.Connection, household_id: int, actor: int, user_id: int) -> None:
    """Donne la propriété à une personne du foyer ; l'ancien propriétaire reste,
    avec le droit de modifier le stock et toute la cave."""
    with transaction(conn):
        if _manager(conn, household_id, actor)["role"] != "owner":
            raise HouseholdError("owner_only", 403)
        if user_id == actor:
            raise HouseholdError("self")
        if _member(conn, household_id, user_id) is None:
            raise HouseholdError("member_not_found", 404)
        conn.execute("UPDATE household_members SET role = 'member' WHERE household_id = ? AND user_id = ?", (household_id, actor))
        _write_access(conn, household_id, actor, FULL_ACCESS)
        conn.execute("UPDATE household_members SET role = 'owner' WHERE household_id = ? AND user_id = ?", (household_id, user_id))


# --- Export


def export(conn: sqlite3.Connection, user_id: int, family: bool) -> list[dict]:
    """Foyers pour l'export : les miens avec mes accès, ou tous avec leurs personnes et demandes."""
    if not family:
        return [
            {"id": h["id"], "name": h["name"], "role": h["role"], "access": h["access"]}
            for h in overview(conn, user_id)["mine"]
        ]
    result = []
    for row in conn.execute("SELECT id, name, created_at, equipment, auto_translate FROM households ORDER BY id").fetchall():
        members = conn.execute(
            "SELECT * FROM household_members WHERE household_id = ? ORDER BY joined_at, user_id", (row["id"],)
        ).fetchall()
        result.append({
            "id": row["id"],
            "name": row["name"],
            "created_at": row["created_at"],
            "equipment": equipment.of_household(conn, row["id"]),
            "auto_translate": bool(row["auto_translate"]),
            "members": [
                {"user_id": m["user_id"], "role": m["role"], "access": _row_access(conn, m), "joined_at": m["joined_at"]}
                for m in members
            ],
            "requests": [
                dict(r)
                for r in conn.execute(
                    "SELECT user_id, created_at FROM household_requests WHERE household_id = ? ORDER BY created_at, user_id",
                    (row["id"],),
                )
            ],
        })
    return result
