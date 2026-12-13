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

Qui apporte quoi (RG-R12 à R16, R18) :
- « ce qu'il faut » : des types avec un nombre voulu (0 : pas de compteur) ;
- un apport a un type (ou « Autre »), un texte, pour combien, fait maison / acheté /
  peu importe, un lien de recette facultatif ; les comptes ont deux raccourcis, une recette
  du livre et une bouteille de la cave (simple repère, rien n'est réservé ni retiré) ;
- les compteurs ne bloquent jamais : un type complet reste choisissable ;
- les invités voient toujours ce qui est apporté ; le « qui » seulement si l'organisateur
  le permet ; les apports des hôtes sont signés « Les hôtes » ;
- à l'archivage, les textes des apports restent, sans le prénom (« un invité »).
"""

from __future__ import annotations

import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from urllib.parse import urlsplit

from . import households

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
NEED_KINDS = ("aperitif", "starter", "main", "dessert", "drinks")
NEEDS_MAX = 12
NEED_LABEL_MAX = 40
WANTED_MAX = 20
ORIGINS = ("made", "bought", "any")
CONTRIBUTION_MAX = 80
URL_MAX = 500
FOR_MAX = 100
BOTTLES_MAX = 24
CONTRIBUTIONS_MAX = 100
# Heure à partir de laquelle le repas est un dîner dans le planning.
EVENING = "17:00"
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
    return datetime.now(UTC).date()


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def can_delete(conn: sqlite3.Connection, row, user_id: int) -> bool:
    """Supprimer efface invitations et réponses : réservé à qui a créé le repas et aux gestionnaires du foyer."""
    if row["created_by"] == user_id:
        return True
    member = conn.execute(
        "SELECT role FROM household_members WHERE household_id = ? AND user_id = ?", (row["household_id"], user_id)
    ).fetchone()
    return member is not None and member["role"] in households.MANAGERS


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
        "missing": missing(needs(conn, row["id"])),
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
        out["can_delete"] = can_delete(conn, row, user_id)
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
    out["needs"] = needs(conn, meal_id)
    out["missing"] = missing(out["needs"])
    viewer = {"host": host, "user_id": user_id, "response_id": out["my_response"]["id"] if not host and out["my_response"] else None}
    out["contributions"] = contributions(conn, row, viewer)
    if host:
        conn.execute(
            "INSERT INTO shared_meal_seen (meal_id, user_id, seen_at) VALUES (?, ?, ?)"
            " ON CONFLICT (meal_id, user_id) DO UPDATE SET seen_at = excluded.seen_at",
            (meal_id, user_id, _now()),
        )
    return out


# --- Le repas (hôtes)


def create(conn: sqlite3.Connection, user_id: int, household_id: int, fields: dict, current: date) -> dict:
    if household_id not in [h["id"] for h in _households(conn, user_id)]:
        raise MealError("not_found", 404)
    if not str(fields.get("host_name") or "").strip():
        display = conn.execute("SELECT display_name FROM users WHERE id = ?", (user_id,)).fetchone()
        fields = {**fields, "host_name": (display["display_name"] if display else "")[:HOST_MAX]}
    values = _clean({"title": "", "day": "", **fields})
    wanted = clean_needs(fields["needs"]) if fields.get("needs") is not None else [{"kind": k, "label": "", "wanted": 0} for k in NEED_KINDS]
    cursor = conn.execute(
        "INSERT INTO shared_meals (household_id, title, day, time, place, note, host_name, show_responses, created_by)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            household_id, values["title"], values["day"], values.get("time", ""), values.get("place", ""),
            values.get("note", ""), values["host_name"], values.get("show_responses", 1), user_id,
        ),
    )
    _save_needs(conn, cursor.lastrowid, wanted)
    return detail(conn, cursor.lastrowid, user_id, current)


def update(conn: sqlite3.Connection, meal_id: int, user_id: int, changes: dict, current: date) -> dict:
    row = _host(conn, meal_id, user_id)
    _open(row)
    values = _clean({k: v for k, v in changes.items() if k not in ("cancelled", "needs")})
    if changes.get("needs") is not None:
        _save_needs(conn, meal_id, clean_needs(changes["needs"]))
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
    row = _host(conn, meal_id, user_id)
    if not can_delete(conn, row, user_id):
        raise MealError("delete_forbidden", 403)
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


# --- Ce qu'il faut


def clean_needs(items) -> list[dict]:
    """Types du repas : ceux de départ (une fois chacun) et des types libres, nombre voulu 0 à 20."""
    if not isinstance(items, list) or len(items) > NEEDS_MAX:
        raise MealError("needs_invalid")
    out, kinds = [], set()
    for item in items:
        if not isinstance(item, dict):
            raise MealError("needs_invalid")
        kind = item.get("kind") or "custom"
        if kind not in (*NEED_KINDS, "custom"):
            raise MealError("needs_invalid")
        label = _text(item.get("label"), NEED_LABEL_MAX, "need_invalid", required=kind == "custom") if kind == "custom" else ""
        key = kind if kind != "custom" else "custom:" + label.casefold()
        if key in kinds:
            raise MealError("need_invalid")
        kinds.add(key)
        try:
            number = int(item.get("wanted") or 0)
        except (TypeError, ValueError):
            raise MealError("needs_invalid") from None
        if not 0 <= number <= WANTED_MAX:
            raise MealError("needs_invalid")
        need_id = item.get("id")
        out.append({"id": need_id if isinstance(need_id, int) else None, "kind": kind, "label": label, "wanted": number})
    return out


def _save_needs(conn: sqlite3.Connection, meal_id: int, items: list[dict]) -> None:
    """Remplace les types du repas ; un type retiré laisse ses apports dans « Autre »."""
    existing = {r["id"] for r in conn.execute("SELECT id FROM shared_meal_needs WHERE meal_id = ?", (meal_id,))}
    kept = set()
    for position, item in enumerate(items):
        if item.get("id") in existing and item["id"] not in kept:
            conn.execute(
                "UPDATE shared_meal_needs SET kind = ?, label = ?, wanted = ?, position = ? WHERE id = ?",
                (item["kind"], item["label"], item["wanted"], position, item["id"]),
            )
            kept.add(item["id"])
        else:
            conn.execute(
                "INSERT INTO shared_meal_needs (meal_id, kind, label, wanted, position) VALUES (?, ?, ?, ?, ?)",
                (meal_id, item["kind"], item["label"], item["wanted"], position),
            )
    for need_id in existing - kept:
        conn.execute("DELETE FROM shared_meal_needs WHERE id = ?", (need_id,))


def needs(conn: sqlite3.Connection, meal_id: int) -> list[dict]:
    """Chaque type, son nombre d'apports et ce qui manque ou dépasse (jamais bloquant)."""
    rows = conn.execute(
        "SELECT n.id, n.kind, n.label, n.wanted, COUNT(c.id) AS count FROM shared_meal_needs n"
        " LEFT JOIN shared_meal_contributions c ON c.need_id = n.id"
        " WHERE n.meal_id = ? GROUP BY n.id ORDER BY n.position, n.id",
        (meal_id,),
    ).fetchall()
    return [
        {
            "id": r["id"], "kind": r["kind"], "label": r["label"], "wanted": r["wanted"], "count": r["count"],
            "missing": max(r["wanted"] - r["count"], 0) if r["wanted"] else 0,
            "extra": max(r["count"] - r["wanted"], 0) if r["wanted"] else 0,
        }
        for r in rows
    ]


def missing(found: list[dict]) -> list[dict]:
    """« Il manque encore : 1 dessert, 1 boisson »."""
    return [{"kind": n["kind"], "label": n["label"], "n": n["missing"]} for n in found if n["missing"]]


# --- Qui apporte quoi


def contributions(conn: sqlite3.Connection, meal, viewer: dict) -> list[dict]:
    """Apports du repas pour qui lit : `viewer` = {host, user_id, response_id}.

    Ce qui est apporté est toujours montré ; le prénom seulement aux hôtes, ou à tous si
    l'organisateur le permet. Le livre et la cave ne sont montrés qu'à qui a fait l'apport."""
    rows = conn.execute(
        "SELECT c.*, r.name AS who, r.user_id AS author_account, rec.title AS recipe_title, i.name AS item_name, i.vintage AS item_vintage"
        " FROM shared_meal_contributions c"
        " LEFT JOIN shared_meal_responses r ON r.id = c.response_id"
        " LEFT JOIN recipes rec ON rec.id = c.recipe_id"
        " LEFT JOIN cellar_items i ON i.id = c.cellar_item"
        " WHERE c.meal_id = ? ORDER BY c.created_at, c.id",
        (meal["id"],),
    ).fetchall()
    host = viewer.get("host", False)
    names = host or bool(meal["show_responses"])
    out = []
    for r in rows:
        if r["by_hosts"]:
            mine = host
        elif viewer.get("response_id") is not None:
            mine = r["response_id"] == viewer["response_id"]
        else:
            mine = False
        ours = mine and (host or r["author_account"] is not None)
        out.append({
            "id": r["id"],
            "need_id": r["need_id"],
            "text": r["text"],
            "people": r["people"],
            "origin": r["origin"],
            "recipe_url": r["recipe_url"],
            "by_hosts": bool(r["by_hosts"]),
            "who": (r["who"] or "") if not r["by_hosts"] and (names or mine) else None,
            "mine": mine,
            "editable": host or mine,
            "bottles": r["bottles"],
            "recipe": {"id": r["recipe_id"], "title": r["recipe_title"], "servings": r["servings"]} if ours and r["recipe_id"] else None,
            "bottle": {"item_id": r["cellar_item"], "name": r["item_name"], "vintage": r["item_vintage"], "count": r["bottles"]}
            if ours and r["cellar_item"] else None,
        })
    return out


def _url(value) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    parts = urlsplit(text)
    if len(text) > URL_MAX or parts.scheme not in ("http", "https") or not parts.netloc or any(c.isspace() for c in text):
        raise MealError("url_invalid")
    return text


def _need(conn: sqlite3.Connection, meal_id: int, value) -> int | None:
    if value in (None, "", "other"):
        return None
    try:
        need_id = int(value)
    except (TypeError, ValueError):
        raise MealError("need_invalid") from None
    if not conn.execute("SELECT 1 FROM shared_meal_needs WHERE id = ? AND meal_id = ?", (need_id, meal_id)).fetchone():
        raise MealError("need_invalid")
    return need_id


def _count(value, high: int, code: str) -> int | None:
    if value in (None, ""):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise MealError(code) from None
    if not 1 <= number <= high:
        raise MealError(code)
    return number


def clean_contribution(conn: sqlite3.Connection, meal_id: int, values: dict) -> dict:
    """Champs communs d'un apport, depuis l'appli ou le lien personnel."""
    origin = values.get("origin") or "any"
    if origin not in ORIGINS:
        raise MealError("origin_invalid")
    return {
        "need_id": _need(conn, meal_id, values.get("need_id")),
        "text": _text(values.get("text"), CONTRIBUTION_MAX, "text_invalid", required=True),
        "people": _count(values.get("people"), FOR_MAX, "for_invalid"),
        "origin": origin,
        "recipe_url": _url(values.get("recipe_url")),
    }


def _writable(row) -> None:
    _open(row)
    if row["cancelled_at"]:
        raise MealError("meal_cancelled", 409)


def _contribution_room(conn: sqlite3.Connection, meal_id: int) -> None:
    if conn.execute("SELECT COUNT(*) FROM shared_meal_contributions WHERE meal_id = ?", (meal_id,)).fetchone()[0] >= CONTRIBUTIONS_MAX:
        raise MealError("contributions_full", 409)


def _shortcuts(conn: sqlite3.Connection, user_id: int, values: dict) -> dict:
    """Raccourcis d'un compte : recette du livre (module Recettes) ou bouteille de la cave
    (module Cave, fiche qu'il voit). La bouteille n'est qu'un repère : rien ne bouge en cave."""
    from . import cellar, users

    out = {"recipe_id": None, "servings": None, "cellar_item": None, "bottles": None}
    recipe_id = values.get("recipe_id")
    if recipe_id not in (None, ""):
        if not users.module_allowed(conn, user_id, "recipes"):
            raise MealError("module_forbidden", 403)
        if not isinstance(recipe_id, int) or not conn.execute("SELECT 1 FROM recipes WHERE id = ?", (recipe_id,)).fetchone():
            raise MealError("recipe_not_found", 404)
        out["recipe_id"] = recipe_id
        out["servings"] = _count(values.get("servings"), FOR_MAX, "servings_invalid")
    item_id = values.get("cellar_item")
    if item_id not in (None, ""):
        if out["recipe_id"] is not None:
            raise MealError("shortcut_invalid")
        if not users.module_allowed(conn, user_id, "cellar"):
            raise MealError("module_forbidden", 403)
        if not isinstance(item_id, int):
            raise MealError("bottle_not_found", 404)
        try:
            cellar._item_access(conn, item_id, user_id)
        except cellar.CellarError:
            raise MealError("bottle_not_found", 404) from None
        out["cellar_item"] = item_id
        out["bottles"] = _count(values.get("bottles"), BOTTLES_MAX, "bottles_invalid") or 1
    return out


def _contribution(conn: sqlite3.Connection, meal_id: int, contribution_id: int):
    row = conn.execute("SELECT * FROM shared_meal_contributions WHERE id = ? AND meal_id = ?", (contribution_id, meal_id)).fetchone()
    if row is None:
        raise MealError("not_found", 404)
    return row


def _my_response(conn: sqlite3.Connection, meal_id: int, user_id: int):
    return conn.execute("SELECT id FROM shared_meal_responses WHERE meal_id = ? AND user_id = ?", (meal_id, user_id)).fetchone()


def _can_edit(conn: sqlite3.Connection, meal_id: int, user_id: int, row) -> None:
    """Les hôtes corrigent tout ; un compte invité, ses propres apports."""
    if is_host(conn, meal_id, user_id):
        return
    mine = _my_response(conn, meal_id, user_id)
    if row["by_hosts"] or mine is None or row["response_id"] != mine["id"]:
        raise MealError("not_found", 404)


def add_contribution(conn: sqlite3.Connection, meal_id: int, user_id: int, values: dict, current: date) -> dict:
    """Apport depuis l'appli : des hôtes (« Les hôtes »), ou d'un compte invité qui a répondu."""
    meal = _row(conn, meal_id)
    who = role(conn, meal_id, user_id)
    _writable(meal)
    response_id = None
    if who == "guest":
        mine = _my_response(conn, meal_id, user_id)
        if mine is None:
            raise MealError("answer_first", 409)
        response_id = mine["id"]
    fields = {**clean_contribution(conn, meal_id, values), **_shortcuts(conn, user_id, values)}
    _contribution_room(conn, meal_id)
    conn.execute(
        "INSERT INTO shared_meal_contributions (meal_id, need_id, response_id, by_hosts, text, people, origin, recipe_url,"
        " recipe_id, servings, cellar_item, bottles, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            meal_id, fields["need_id"], response_id, 1 if who == "host" else 0, fields["text"], fields["people"], fields["origin"],
            fields["recipe_url"], fields["recipe_id"], fields["servings"], fields["cellar_item"], fields["bottles"], user_id,
        ),
    )
    return detail(conn, meal_id, user_id, current)


def _write_contribution(conn: sqlite3.Connection, contribution_id: int, fields: dict) -> None:
    assignments = ", ".join(f"{key} = ?" for key in fields)
    conn.execute(
        f"UPDATE shared_meal_contributions SET {assignments}, updated_at = ? WHERE id = ?",
        (*fields.values(), _now(), contribution_id),
    )


def update_contribution(conn: sqlite3.Connection, meal_id: int, user_id: int, contribution_id: int, values: dict, current: date) -> dict:
    meal = _row(conn, meal_id)
    role(conn, meal_id, user_id)
    row = _contribution(conn, meal_id, contribution_id)
    _can_edit(conn, meal_id, user_id, row)
    _writable(meal)
    fields = clean_contribution(conn, meal_id, values)
    if row["recipe_id"] is not None and "servings" in values:
        fields["servings"] = _count(values.get("servings"), FOR_MAX, "servings_invalid")
    if row["cellar_item"] is not None and "bottles" in values:
        fields["bottles"] = _count(values.get("bottles"), BOTTLES_MAX, "bottles_invalid") or 1
    _write_contribution(conn, contribution_id, fields)
    return detail(conn, meal_id, user_id, current)


def remove_contribution(conn: sqlite3.Connection, meal_id: int, user_id: int, contribution_id: int, current: date) -> dict:
    """Retirer un apport : le sien, ou n'importe lequel pour les hôtes (doublon, abus)."""
    role(conn, meal_id, user_id)
    row = _contribution(conn, meal_id, contribution_id)
    _can_edit(conn, meal_id, user_id, row)
    conn.execute("DELETE FROM shared_meal_contributions WHERE id = ?", (contribution_id,))
    return detail(conn, meal_id, user_id, current)


# --- Apports par le lien personnel (sans compte)


def add_public_contribution(conn: sqlite3.Connection, meal, response, values: dict) -> None:
    _writable(meal)
    fields = clean_contribution(conn, meal["id"], values)
    _contribution_room(conn, meal["id"])
    conn.execute(
        "INSERT INTO shared_meal_contributions (meal_id, need_id, response_id, text, people, origin, recipe_url) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (meal["id"], fields["need_id"], response["id"], fields["text"], fields["people"], fields["origin"], fields["recipe_url"]),
    )


def public_contribution(conn: sqlite3.Connection, response, contribution_id) -> dict | None:
    """Un apport de cette réponse, ou None."""
    try:
        number = int(contribution_id)
    except (TypeError, ValueError):
        return None
    row = conn.execute(
        "SELECT * FROM shared_meal_contributions WHERE id = ? AND response_id = ?", (number, response["id"])
    ).fetchone()
    return dict(row) if row else None


def update_public_contribution(conn: sqlite3.Connection, meal, response, contribution_id, values: dict) -> None:
    row = public_contribution(conn, response, contribution_id)
    if row is None:
        raise MealError("not_found", 404)
    _writable(meal)
    _write_contribution(conn, row["id"], clean_contribution(conn, meal["id"], values))


def delete_public_contribution(conn: sqlite3.Connection, response, contribution_id) -> None:
    row = public_contribution(conn, response, contribution_id)
    if row is not None:
        conn.execute("DELETE FROM shared_meal_contributions WHERE id = ?", (row["id"],))


# --- Planning et courses


def moment_of(time: str) -> str:
    """Dans le planning : au soir à partir de 17 h (ou sans heure), sinon au midi."""
    return "dinner" if not time or time >= EVENING else "lunch"


def in_week(conn: sqlite3.Connection, user_id: int, household_id: int, first: date, last: date) -> list[dict]:
    """Repas partagés de la période : organisés par le foyer affiché, ou où je suis invité."""
    rows = conn.execute(
        "SELECT DISTINCT s.id, s.title, s.day, s.time, s.household_id FROM shared_meals s"
        " LEFT JOIN shared_meal_guests g ON g.meal_id = s.id AND g.user_id = ?"
        " WHERE s.cancelled_at IS NULL AND s.day BETWEEN ? AND ? AND (s.household_id = ? OR g.user_id IS NOT NULL)"
        " ORDER BY s.day, s.time, s.id",
        (user_id, first.isoformat(), last.isoformat(), household_id),
    ).fetchall()
    return [
        {"id": r["id"], "title": r["title"], "day": r["day"], "time": r["time"], "moment": moment_of(r["time"]),
         "role": "host" if r["household_id"] == household_id else "guest"}
        for r in rows
    ]


def our_recipes(conn: sqlite3.Connection, household_id: int, first: date, last: date, meal_id: int | None = None) -> list[dict]:
    """Recettes que le foyer apporte à des repas partagés de la période (ou à un repas),
    sous la forme des repas du planning, pour le calcul des courses."""
    where = "c.meal_id = ?" if meal_id is not None else "s.day BETWEEN ? AND ?"
    params = (meal_id,) if meal_id is not None else (first.isoformat(), last.isoformat())
    rows = conn.execute(
        "SELECT c.id, c.servings, c.recipe_id, s.id AS meal_id, s.title AS meal_title, s.day, s.time,"
        " rec.title AS recipe_title, rec.servings AS recipe_servings, rec.photo_id AS recipe_photo"
        " FROM shared_meal_contributions c JOIN shared_meals s ON s.id = c.meal_id JOIN recipes rec ON rec.id = c.recipe_id"
        " LEFT JOIN shared_meal_responses r ON r.id = c.response_id"
        f" WHERE {where} AND s.cancelled_at IS NULL AND s.archived_at IS NULL"
        " AND ((c.by_hosts = 1 AND s.household_id = ?)"
        "  OR (c.by_hosts = 0 AND r.user_id IN (SELECT user_id FROM household_members WHERE household_id = ?)))"
        " ORDER BY s.day, s.time, c.id",
        (*params, household_id, household_id),
    ).fetchall()
    return [
        {
            "id": -r["id"], "contribution_id": r["id"], "day": r["day"], "moment": moment_of(r["time"]),
            "recipe": {"id": r["recipe_id"], "title": r["recipe_title"], "photo_id": r["recipe_photo"], "servings": r["recipe_servings"]},
            "servings": r["servings"], "cooked_on": None, "shared": {"id": r["meal_id"], "title": r["meal_title"]},
        }
        for r in rows
    ]


def for_item(conn: sqlite3.Connection, user_id: int, item_id: int, current: date) -> list[dict]:
    """Repère sur une fiche de la cave : les repas à venir (ou d'il y a moins de 7 jours)
    où cette bouteille est prévue, parmi ceux que je vois."""
    rows = conn.execute(
        "SELECT DISTINCT s.id, s.title, s.day, c.bottles FROM shared_meal_contributions c JOIN shared_meals s ON s.id = c.meal_id"
        " LEFT JOIN household_members m ON m.household_id = s.household_id AND m.user_id = ?"
        " LEFT JOIN shared_meal_responses r ON r.id = c.response_id"
        " WHERE c.cellar_item = ? AND s.cancelled_at IS NULL AND s.archived_at IS NULL"
        " AND ((c.by_hosts = 1 AND m.user_id IS NOT NULL) OR r.user_id = ?)"
        " ORDER BY s.day, s.id",
        (user_id, item_id, user_id),
    ).fetchall()
    return [{"id": r["id"], "title": r["title"], "day": r["day"], "bottles": r["bottles"], "past": r["day"] < current.isoformat()} for r in rows]


# --- Page d'invitation (sans compte)


def open_meal(conn: sqlite3.Connection, meal_id: int):
    """Le repas d'un lien d'invitation, s'il n'est pas archivé."""
    row = conn.execute("SELECT * FROM shared_meals WHERE id = ?", (meal_id,)).fetchone()
    return row if row is not None and row["archived_at"] is None else None


def public_view(conn: sqlite3.Connection, row, response_id: int | None = None) -> dict:
    """Ce que voit un invité sans compte : jamais un nom de compte, jamais les mots des autres,
    ni le livre ni la cave. `response_id` : sa réponse, pour reconnaître ses apports."""
    responses = []
    if row["show_responses"]:
        responses = [
            {"name": r["name"], "status": r["status"], "people": r["people"]}
            for r in _responses(conn, row["id"], host=False)
        ]
    found = needs(conn, row["id"])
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
        "needs": found,
        "missing": missing(found),
        "contributions": [
            {k: c[k] for k in ("id", "need_id", "text", "people", "origin", "recipe_url", "by_hosts", "who", "mine", "bottles")}
            for c in contributions(conn, row, {"host": False, "user_id": None, "response_id": response_id})
        ],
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
    """Repas de mes foyers, ou de tous pour la famille, avec comptes invités, réponses et apports.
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
        answers = conn.execute(
            "SELECT id, user_id, name, status, people, note, created_at FROM shared_meal_responses WHERE meal_id = ? ORDER BY id", (row["id"],)
        ).fetchall()
        meal["responses"] = [{k: r[k] for k in r.keys() if k != "id"} for r in answers]
        wanted = conn.execute("SELECT id, kind, label, wanted FROM shared_meal_needs WHERE meal_id = ? ORDER BY position, id", (row["id"],)).fetchall()
        meal["needs"] = [{k: r[k] for k in ("kind", "label", "wanted")} for r in wanted]
        # Apports : leur type et leur réponse, par leur rang dans les listes ci-dessus.
        need_index = {r["id"]: n for n, r in enumerate(wanted)}
        answer_index = {r["id"]: n for n, r in enumerate(answers)}
        meal["contributions"] = [
            {
                "need": need_index.get(c["need_id"]), "response": answer_index.get(c["response_id"]), "by_hosts": bool(c["by_hosts"]),
                **{k: c[k] for k in ("text", "people", "origin", "recipe_url", "recipe_id", "servings", "cellar_item", "bottles", "created_by", "created_at")},
            }
            for c in conn.execute("SELECT * FROM shared_meal_contributions WHERE meal_id = ? ORDER BY id", (row["id"],))
        ]
        result.append(meal)
    return result
