"""Repas partagés : un repas, ses invités et leurs réponses.

Règles (étude « partage et repas partagés », RG-R) :
- le repas appartient au foyer de l'organisateur : chaque membre le voit et le modifie ;
- des comptes d'autres foyers sont invités par leur nom : le repas apparaît dans leur
  onglet Repas et ils répondent dans l'appli ;
- tous les autres répondent par le lien d'invitation (un lien public par repas), sans
  compte : un prénom, oui / peut-être / non, combien de personnes, un mot ; chaque
  réponse reçoit un lien personnel pour la changer ;
- le prénom choisi est le seul nom montré : jamais le nom d'un compte aux invités ;
- les invités voient les prénoms et les réponses des autres si l'organisateur le permet
  (oui par défaut) ; les mots ne sont lus que par les hôtes ;
- 7 jours après le repas, il est archivé : le lien se ferme et les prénoms et mots des
  invités sans compte sont effacés.
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

ARCHIVE_DAYS = 7
STATUSES = ("yes", "maybe", "no")
TITLE_MAX = 100
PLACE_MAX = 100
NOTE_MAX = 500
HOST_MAX = 60
NAME_MAX = 40
WORD_MAX = 280
PEOPLE_MAX = 20
RESPONSES_MAX = 100
TIME_PATTERN = re.compile(r"^([01][0-9]|2[0-3]):[0-5][0-9]$")
TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{22,64}$")


class MealError(Exception):
    def __init__(self, code: str, status: int = 422):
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


def today() -> date:
    return datetime.now(timezone.utc).date()


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --- Archivage


def archive_due(conn: sqlite3.Connection, day: date | None = None) -> int:
    """Archive les repas passés depuis 7 jours : lien fermé, invités sans compte effacés."""
    limit = ((day or today()) - timedelta(days=ARCHIVE_DAYS)).isoformat()
    due = [r["id"] for r in conn.execute("SELECT id FROM shared_meals WHERE archived_at IS NULL AND day <= ?", (limit,))]
    for meal_id in due:
        conn.execute("UPDATE shared_meals SET archived_at = ? WHERE id = ?", (_now(), meal_id))
        conn.execute(
            "UPDATE shared_meal_responses SET name = '', note = '', token = NULL WHERE meal_id = ? AND user_id IS NULL",
            (meal_id,),
        )
        conn.execute("DELETE FROM public_links WHERE kind = 'meal' AND object_id = ?", (meal_id,))
    return len(due)


# --- Accès


def _row(conn: sqlite3.Connection, meal_id: int):
    row = conn.execute("SELECT * FROM shared_meals WHERE id = ?", (meal_id,)).fetchone()
    if row is None:
        raise MealError("not_found", 404)
    return row


def is_host(conn: sqlite3.Connection, meal_id: int, user_id: int) -> bool:
    """Membre du foyer qui organise le repas."""
    return conn.execute(
        "SELECT 1 FROM shared_meals s JOIN household_members m ON m.household_id = s.household_id"
        " WHERE s.id = ? AND m.user_id = ?",
        (meal_id, user_id),
    ).fetchone() is not None


def _is_guest(conn: sqlite3.Connection, meal_id: int, user_id: int) -> bool:
    return conn.execute("SELECT 1 FROM shared_meal_guests WHERE meal_id = ? AND user_id = ?", (meal_id, user_id)).fetchone() is not None


def role(conn: sqlite3.Connection, meal_id: int, user_id: int) -> str:
    """« host » (foyer organisateur) ou « guest » (compte invité) ; sinon introuvable."""
    _row(conn, meal_id)
    if is_host(conn, meal_id, user_id):
        return "host"
    if _is_guest(conn, meal_id, user_id):
        return "guest"
    raise MealError("not_found", 404)


def _host(conn: sqlite3.Connection, meal_id: int, user_id: int):
    row = _row(conn, meal_id)
    if not is_host(conn, meal_id, user_id):
        raise MealError("not_found", 404)
    return row


def _open(row) -> None:
    if row["archived_at"]:
        raise MealError("meal_archived", 409)


def _households(conn: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT h.id, h.name FROM households h JOIN household_members m ON m.household_id = h.id WHERE m.user_id = ? ORDER BY h.name, h.id",
        (user_id,),
    )
    return [{"id": r["id"], "name": r["name"]} for r in rows]


# --- Champs


def _text(value, limit: int, code: str, required: bool = False) -> str:
    text = " ".join(str(value or "").split())
    if required and not text:
        raise MealError(code)
    if len(text) > limit:
        raise MealError(code)
    return text


def _long_text(value, limit: int, code: str) -> str:
    """Texte sur plusieurs lignes : espaces de bout retirés, lignes gardées."""
    text = "\n".join(line.rstrip() for line in str(value or "").strip().splitlines())
    if len(text) > limit:
        raise MealError(code)
    return text


def _day(value) -> str:
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise MealError("date_invalid") from None


def _time(value) -> str:
    text = str(value or "").strip()
    if text and not TIME_PATTERN.match(text):
        raise MealError("time_invalid")
    return text


def _clean(changes: dict) -> dict:
    out = {}
    if "title" in changes:
        out["title"] = _text(changes["title"], TITLE_MAX, "title_invalid", required=True)
    if "day" in changes:
        out["day"] = _day(changes["day"])
    if "time" in changes:
        out["time"] = _time(changes["time"])
    if "place" in changes:
        out["place"] = _text(changes["place"], PLACE_MAX, "place_invalid")
    if "note" in changes:
        out["note"] = _long_text(changes["note"], NOTE_MAX, "note_invalid")
    if "host_name" in changes:
        out["host_name"] = _text(changes["host_name"], HOST_MAX, "host_invalid", required=True)
    if "show_responses" in changes:
        out["show_responses"] = 1 if changes["show_responses"] else 0
    return out


def clean_response(name, status, people, note) -> dict:
    """Réponse d'un invité : prénom obligatoire, oui / peut-être / non, 1 à 20 personnes, un mot."""
    if status not in STATUSES:
        raise MealError("status_invalid")
    try:
        number = int(people) if people not in (None, "") else 1
    except (TypeError, ValueError):
        raise MealError("people_invalid") from None
    if not 1 <= number <= PEOPLE_MAX:
        raise MealError("people_invalid")
    return {
        "name": _text(name, NAME_MAX, "name_invalid", required=True),
        "status": status,
        "people": number,
        "note": _long_text(note, WORD_MAX, "word_invalid"),
    }


# --- Lecture


def _counts(conn: sqlite3.Connection, meal_id: int) -> dict:
    counts = {"yes": 0, "yes_people": 0, "maybe": 0, "maybe_people": 0, "no": 0}
    for r in conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(people) AS people FROM shared_meal_responses WHERE meal_id = ? GROUP BY status",
        (meal_id,),
    ):
        counts[r["status"]] = r["n"]
        if r["status"] != "no":
            counts[f"{r['status']}_people"] = r["people"]
    return counts


def _summary(conn: sqlite3.Connection, row, user_id: int, current: date) -> dict:
    host = is_host(conn, row["id"], user_id)
    out = {
        "id": row["id"],
        "title": row["title"],
        "day": row["day"],
        "time": row["time"],
        "place": row["place"],
        "host_name": row["host_name"],
        "role": "host" if host else "guest",
        "cancelled": row["cancelled_at"] is not None,
        "archived": row["archived_at"] is not None,
        "past": row["day"] < current.isoformat(),
        "counts": _counts(conn, row["id"]),
        "my_response": None,
    }
    if not host:
        mine = conn.execute(
            "SELECT status, people FROM shared_meal_responses WHERE meal_id = ? AND user_id = ?", (row["id"], user_id)
        ).fetchone()
        out["my_response"] = dict(mine) if mine else None
    return out


def listing(conn: sqlite3.Connection, user_id: int, current: date) -> dict:
    """Repas à venir (aujourd'hui compris) et passés, organisés par mes foyers ou où je suis invité."""
    archive_due(conn)
    rows = conn.execute(
        "SELECT DISTINCT s.* FROM shared_meals s"
        " LEFT JOIN household_members m ON m.household_id = s.household_id AND m.user_id = ?"
        " LEFT JOIN shared_meal_guests g ON g.meal_id = s.id AND g.user_id = ?"
        " WHERE m.user_id IS NOT NULL OR g.user_id IS NOT NULL"
        " ORDER BY s.day, s.time, s.id",
        (user_id, user_id),
    ).fetchall()
    meals = [_summary(conn, row, user_id, current) for row in rows]
    return {
        "upcoming": [m for m in meals if not m["past"]],
        "past": sorted((m for m in meals if m["past"]), key=lambda m: (m["day"], m["time"]), reverse=True),
        "households": _households(conn, user_id),
    }


def _responses(conn: sqlite3.Connection, meal_id: int, host: bool) -> list[dict]:
    rows = conn.execute(
        "SELECT id, user_id, name, status, people, note, updated_at FROM shared_meal_responses WHERE meal_id = ?"
        " ORDER BY CASE status WHEN 'yes' THEN 0 WHEN 'maybe' THEN 1 ELSE 2 END, created_at, id",
        (meal_id,),
    ).fetchall()
    out = []
    for r in rows:
        item = {"id": r["id"], "name": r["name"], "status": r["status"], "people": r["people"]}
        if host:
            item.update({"note": r["note"], "account": r["user_id"] is not None, "updated_at": r["updated_at"]})
        out.append(item)
    return out


def detail(conn: sqlite3.Connection, meal_id: int, user_id: int, current: date) -> dict:
    archive_due(conn)
    who = role(conn, meal_id, user_id)
    row = _row(conn, meal_id)
    out = _summary(conn, row, user_id, current)
    out.update({
        "household_id": row["household_id"],
        "note": row["note"],
        "show_responses": bool(row["show_responses"]),
        "moved_at": row["moved_at"],
    })
    host = who == "host"
    if host or row["show_responses"]:
        out["responses"] = _responses(conn, meal_id, host)
    else:
        out["responses"] = []
    if host:
        out["guests"] = [
            {"id": r["id"], "name": r["display_name"], "responded": r["responded"] is not None}
            for r in conn.execute(
                "SELECT u.id, u.display_name, r.id AS responded FROM shared_meal_guests g JOIN users u ON u.id = g.user_id"
                " LEFT JOIN shared_meal_responses r ON r.meal_id = g.meal_id AND r.user_id = g.user_id"
                " WHERE g.meal_id = ? ORDER BY u.display_name",
                (meal_id,),
            )
        ]
    else:
        mine = conn.execute(
            "SELECT id, name, status, people, note FROM shared_meal_responses WHERE meal_id = ? AND user_id = ?", (meal_id, user_id)
        ).fetchone()
        out["my_response"] = dict(mine) if mine else None
    return out


# --- Le repas (hôtes)


def create(conn: sqlite3.Connection, user_id: int, household_id: int, fields: dict, current: date) -> dict:
    if household_id not in [h["id"] for h in _households(conn, user_id)]:
        raise MealError("not_found", 404)
    if not str(fields.get("host_name") or "").strip():
        display = conn.execute("SELECT display_name FROM users WHERE id = ?", (user_id,)).fetchone()
        fields = {**fields, "host_name": (display["display_name"] if display else "")[:HOST_MAX]}
    values = _clean({"title": "", "day": "", **fields})
    cursor = conn.execute(
        "INSERT INTO shared_meals (household_id, title, day, time, place, note, host_name, show_responses, created_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            household_id, values["title"], values["day"], values.get("time", ""), values.get("place", ""),
            values.get("note", ""), values["host_name"], values.get("show_responses", 1), user_id,
        ),
    )
    return detail(conn, cursor.lastrowid, user_id, current)


def update(conn: sqlite3.Connection, meal_id: int, user_id: int, changes: dict, current: date) -> dict:
    row = _host(conn, meal_id, user_id)
    _open(row)
    values = _clean({k: v for k, v in changes.items() if k != "cancelled"})
    if "cancelled" in changes:
        values["cancelled_at"] = (row["cancelled_at"] or _now()) if changes["cancelled"] else None
    if ("day" in values and values["day"] != row["day"]) or ("time" in values and values["time"] != row["time"]):
        values["moved_at"] = _now()
    if values:
        values["updated_at"] = _now()
        assignments = ", ".join(f"{key} = ?" for key in values)
        conn.execute(f"UPDATE shared_meals SET {assignments} WHERE id = ?", (*values.values(), meal_id))
    return detail(conn, meal_id, user_id, current)


def remove(conn: sqlite3.Connection, meal_id: int, user_id: int) -> None:
    _host(conn, meal_id, user_id)
    conn.execute("DELETE FROM shared_meals WHERE id = ?", (meal_id,))


# --- Comptes invités par leur nom


def candidates(conn: sqlite3.Connection, meal_id: int, user_id: int) -> list[dict]:
    """Comptes actifs qu'on peut inviter : ni du foyer organisateur, ni déjà invités."""
    row = _host(conn, meal_id, user_id)
    rows = conn.execute(
        "SELECT u.id, u.display_name FROM users u WHERE u.active = 1"
        " AND u.id NOT IN (SELECT user_id FROM household_members WHERE household_id = ?)"
        " AND u.id NOT IN (SELECT user_id FROM shared_meal_guests WHERE meal_id = ?)"
        " ORDER BY u.display_name COLLATE NOCASE",
        (row["household_id"], meal_id),
    )
    return [{"id": r["id"], "name": r["display_name"]} for r in rows]


def add_guest(conn: sqlite3.Connection, meal_id: int, user_id: int, guest_id: int, current: date) -> dict:
    row = _host(conn, meal_id, user_id)
    _open(row)
    if guest_id not in [c["id"] for c in candidates(conn, meal_id, user_id)]:
        raise MealError("guest_invalid")
    conn.execute("INSERT INTO shared_meal_guests (meal_id, user_id) VALUES (?, ?)", (meal_id, guest_id))
    return detail(conn, meal_id, user_id, current)


def remove_guest(conn: sqlite3.Connection, meal_id: int, user_id: int, guest_id: int, current: date) -> dict:
    _host(conn, meal_id, user_id)
    with_guest = conn.execute("DELETE FROM shared_meal_guests WHERE meal_id = ? AND user_id = ?", (meal_id, guest_id)).rowcount
    if not with_guest:
        raise MealError("not_found", 404)
    conn.execute("DELETE FROM shared_meal_responses WHERE meal_id = ? AND user_id = ?", (meal_id, guest_id))
    return detail(conn, meal_id, user_id, current)


# --- Réponses


def _room(conn: sqlite3.Connection, meal_id: int) -> None:
    if conn.execute("SELECT COUNT(*) FROM shared_meal_responses WHERE meal_id = ?", (meal_id,)).fetchone()[0] >= RESPONSES_MAX:
        raise MealError("responses_full", 409)


def respond(conn: sqlite3.Connection, meal_id: int, user_id: int, answer: dict, current: date) -> dict:
    """Réponse d'un compte invité par son nom (une par compte, remplacée)."""
    row = _row(conn, meal_id)
    if role(conn, meal_id, user_id) != "guest":
        raise MealError("not_guest", 403)
    _open(row)
    values = clean_response(answer.get("name"), answer.get("status"), answer.get("people"), answer.get("note"))
    existing = conn.execute("SELECT id FROM shared_meal_responses WHERE meal_id = ? AND user_id = ?", (meal_id, user_id)).fetchone()
    if existing:
        conn.execute(
            "UPDATE shared_meal_responses SET name = ?, status = ?, people = ?, note = ?, updated_at = ? WHERE id = ?",
            (values["name"], values["status"], values["people"], values["note"], _now(), existing["id"]),
        )
    else:
        if row["cancelled_at"]:
            raise MealError("meal_cancelled", 409)
        _room(conn, meal_id)
        conn.execute(
            "INSERT INTO shared_meal_responses (meal_id, user_id, name, status, people, note) VALUES (?, ?, ?, ?, ?, ?)",
            (meal_id, user_id, values["name"], values["status"], values["people"], values["note"]),
        )
    return detail(conn, meal_id, user_id, current)


def withdraw(conn: sqlite3.Connection, meal_id: int, user_id: int, current: date) -> dict:
    """Un compte invité retire sa réponse."""
    if role(conn, meal_id, user_id) != "guest":
        raise MealError("not_guest", 403)
    conn.execute("DELETE FROM shared_meal_responses WHERE meal_id = ? AND user_id = ?", (meal_id, user_id))
    return detail(conn, meal_id, user_id, current)


def remove_response(conn: sqlite3.Connection, meal_id: int, user_id: int, response_id: int, current: date) -> dict:
    """Les hôtes retirent une réponse (doublon, abus)."""
    _host(conn, meal_id, user_id)
    if not conn.execute("DELETE FROM shared_meal_responses WHERE id = ? AND meal_id = ?", (response_id, meal_id)).rowcount:
        raise MealError("not_found", 404)
    return detail(conn, meal_id, user_id, current)


# --- Page d'invitation (sans compte)


def open_meal(conn: sqlite3.Connection, meal_id: int):
    """Le repas d'un lien d'invitation, s'il n'est pas archivé."""
    row = conn.execute("SELECT * FROM shared_meals WHERE id = ?", (meal_id,)).fetchone()
    return row if row is not None and row["archived_at"] is None else None


def public_view(conn: sqlite3.Connection, row) -> dict:
    """Ce que voit un invité sans compte : jamais un nom de compte, jamais les mots des autres."""
    responses = []
    if row["show_responses"]:
        responses = [
            {"name": r["name"], "status": r["status"], "people": r["people"]}
            for r in _responses(conn, row["id"], host=False)
        ]
    return {
        "title": row["title"],
        "day": row["day"],
        "time": row["time"],
        "place": row["place"],
        "note": row["note"],
        "host_name": row["host_name"],
        "moved_at": row["moved_at"],
        "cancelled": row["cancelled_at"] is not None,
        "show_responses": bool(row["show_responses"]),
        "counts": _counts(conn, row["id"]),
        "responses": responses,
    }


def response_by_token(conn: sqlite3.Connection, meal_id: int, token: str):
    if not TOKEN_PATTERN.match(token or ""):
        return None
    return conn.execute(
        "SELECT * FROM shared_meal_responses WHERE meal_id = ? AND token = ? AND user_id IS NULL", (meal_id, token)
    ).fetchone()


def add_public_response(conn: sqlite3.Connection, row, answer: dict) -> str:
    """Nouvelle réponse sans compte ; rend son jeton personnel."""
    if row["cancelled_at"]:
        raise MealError("meal_cancelled", 409)
    values = clean_response(answer.get("name"), answer.get("status"), answer.get("people"), answer.get("note"))
    _room(conn, row["id"])
    token = secrets.token_urlsafe(16)
    conn.execute(
        "INSERT INTO shared_meal_responses (meal_id, token, name, status, people, note) VALUES (?, ?, ?, ?, ?, ?)",
        (row["id"], token, values["name"], values["status"], values["people"], values["note"]),
    )
    return token


def update_public_response(conn: sqlite3.Connection, response_id: int, answer: dict) -> None:
    values = clean_response(answer.get("name"), answer.get("status"), answer.get("people"), answer.get("note"))
    conn.execute(
        "UPDATE shared_meal_responses SET name = ?, status = ?, people = ?, note = ?, updated_at = ? WHERE id = ?",
        (values["name"], values["status"], values["people"], values["note"], _now(), response_id),
    )


def delete_public_response(conn: sqlite3.Connection, response_id: int) -> None:
    conn.execute("DELETE FROM shared_meal_responses WHERE id = ?", (response_id,))


def title(conn: sqlite3.Connection, meal_id: int) -> str:
    row = conn.execute("SELECT title FROM shared_meals WHERE id = ?", (meal_id,)).fetchone()
    return row["title"] if row else ""


# --- Export et restauration


def export(conn: sqlite3.Connection, user_id: int, family: bool) -> list[dict]:
    """Repas de mes foyers, ou de tous pour la famille, avec comptes invités et réponses.
    Les liens (invitation, liens personnels) n'en font pas partie."""
    if family:
        rows = conn.execute("SELECT * FROM shared_meals ORDER BY day, id").fetchall()
    else:
        rows = conn.execute(
            "SELECT s.* FROM shared_meals s JOIN household_members m ON m.household_id = s.household_id WHERE m.user_id = ? ORDER BY s.day, s.id",
            (user_id,),
        ).fetchall()
    result = []
    for row in rows:
        meal = {key: row[key] for key in (
            "household_id", "title", "day", "time", "place", "note", "host_name", "show_responses",
            "moved_at", "cancelled_at", "archived_at", "created_by", "created_at",
        )}
        meal["show_responses"] = bool(meal["show_responses"])
        meal["guests"] = [r["user_id"] for r in conn.execute("SELECT user_id FROM shared_meal_guests WHERE meal_id = ? ORDER BY user_id", (row["id"],))]
        meal["responses"] = [
            dict(r) for r in conn.execute(
                "SELECT user_id, name, status, people, note, created_at FROM shared_meal_responses WHERE meal_id = ? ORDER BY id", (row["id"],)
            )
        ]
        result.append(meal)
    return result
