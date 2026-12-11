"""« Quoi de neuf » : journal des mises à jour livré avec l'application.

web/changelog.json est écrit à la main à chaque PR, la plus récente entrée en tête ;
`version` est le numéro de la PR : un repère interne (ce qui a été lu), jamais
affiché ; l'écran montre une section par entrée, titrée par sa date. Le fichier est contrôlé strictement par
clean_changelog : un journal abîmé arrête le démarrage du serveur (erreur de
développement, attrapée par les tests). Chaque compte garde deux numéros :
la dernière entrée vue dans la page et la dernière dont il a fermé le bandeau.
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import date
from functools import lru_cache
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "web" / "changelog.json"
KINDS = ("new", "better", "fix")
MAX_TEXT = 300
MAX_ITEMS = 20
MAX_ENTRIES = 500
_DAY = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


class ChangelogError(ValueError):
    """Journal refusé : le message dit où est l'erreur."""


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ChangelogError(f"{where} : texte vide ou absent")
    if len(value) > MAX_TEXT:
        raise ChangelogError(f"{where} : plus de {MAX_TEXT} caractères")
    if "<" in value or any(unicodedata.category(c) == "Cc" for c in value):
        raise ChangelogError(f"{where} : caractère interdit")
    return value.strip()


def _version(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ChangelogError(f"{where} : numéro de version invalide")
    return value


def _date(value: object, where: str) -> str:
    try:
        if not isinstance(value, str) or not _DAY.match(value):
            raise ValueError
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ChangelogError(f"{where} : date invalide (AAAA-MM-JJ)") from None


def clean_changelog(data: object) -> list[dict]:
    """Recopie le journal champ par champ (les champs inconnus sont écartés) ; refuse tout à la moindre erreur."""
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        raise ChangelogError("le journal doit être un objet avec une liste « entries »")
    raw = data["entries"]
    if len(raw) > MAX_ENTRIES:
        raise ChangelogError(f"plus de {MAX_ENTRIES} entrées")
    entries: list[dict] = []
    for n, entry in enumerate(raw, start=1):
        where = f"entrée {n}"
        if not isinstance(entry, dict):
            raise ChangelogError(f"{where} : objet attendu")
        version = _version(entry.get("version"), where)
        if entries and version >= entries[-1]["version"]:
            raise ChangelogError(f"{where} : les numéros doivent décroître du haut vers le bas")
        items = entry.get("items")
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
            raise ChangelogError(f"{where} : 1 à {MAX_ITEMS} lignes")
        lines = []
        for m, item in enumerate(items, start=1):
            at = f"{where}, ligne {m}"
            if not isinstance(item, dict):
                raise ChangelogError(f"{at} : objet attendu")
            if item.get("kind") not in KINDS:
                raise ChangelogError(f"{at} : genre inconnu")
            admin = item.get("admin", False)
            if not isinstance(admin, bool):
                raise ChangelogError(f"{at} : admin doit être vrai ou faux")
            line = {"kind": item["kind"], "fr": _text(item.get("fr"), f"{at} (fr)"), "en": _text(item.get("en"), f"{at} (en)")}
            if admin:
                line["admin"] = True
            lines.append(line)
        entries.append({"version": version, "date": _date(entry.get("date"), where), "items": lines})
    return entries


def entries_for(entries: list[dict], admin: bool) -> list[dict]:
    """Sans les lignes réservées à l'admin pour les autres comptes ; une entrée vidée disparaît."""
    if admin:
        return entries
    kept = []
    for entry in entries:
        items = [item for item in entry["items"] if not item.get("admin")]
        if items:
            kept.append({**entry, "items": items})
    return kept


def latest(entries: list[dict]) -> int:
    """Numéro de la plus récente entrée (0 s'il n'y en a pas)."""
    return entries[0]["version"] if entries else 0


def load(path: Path = PATH) -> list[dict]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ChangelogError(f"{path.name} illisible : {error}") from None
    entries = clean_changelog(data)
    if not entries:
        raise ChangelogError(f"{path.name} : aucune entrée")
    return entries


@lru_cache(maxsize=1)
def installed() -> list[dict]:
    """Le journal de cette version, lu une fois."""
    return load()


def news(latest_version: int, seen: int, dismissed: int) -> dict:
    """Bandeau de l'accueil et pastilles (même règle que l'écran)."""
    return {"banner": latest_version > max(seen, dismissed), "badge": latest_version > seen}


def state(conn: sqlite3.Connection, user_id: int, admin: bool) -> dict:
    """Ce que le profil envoie : rien sur les autres comptes."""
    row = conn.execute("SELECT changelog_seen, changelog_dismissed FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    mine = entries_for(installed(), admin)
    return {
        "latest": latest(mine),
        "date": mine[0]["date"] if mine else "",
        "seen": row["changelog_seen"] if row else 0,
        "dismissed": row["changelog_dismissed"] if row else 0,
    }


def mark(conn: sqlite3.Connection, user_id: int, seen: int | None = None, dismissed: int | None = None) -> None:
    """Les numéros ne font que monter, jamais au-delà du plus récent du journal installé."""
    top = latest(installed())
    for column, value in (("changelog_seen", seen), ("changelog_dismissed", dismissed)):
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{column} : entier positif ou nul attendu")
        # Nom de colonne tiré de la liste ci-dessus, jamais de la requête.
        conn.execute(f"UPDATE user_settings SET {column} = MAX({column}, ?) WHERE user_id = ?", (min(value, top), user_id))


def welcome(conn: sqlite3.Connection, user_id: int) -> None:
    """Un nouveau compte part du numéro le plus récent : pas de « mis à jour » dès son arrivée."""
    top = latest(installed())
    try:
        conn.execute("UPDATE user_settings SET changelog_seen = ?, changelog_dismissed = ? WHERE user_id = ?", (top, top, user_id))
    except sqlite3.OperationalError:
        # Base d'avant la migration 0027 (essais de migration) : le compte partira de 0.
        pass
