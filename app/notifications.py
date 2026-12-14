"""Notifications : ce qui demande l'attention de la personne, et son résumé du jour sur le téléphone.

Une notification vit tant que sa raison existe (produit sous le seuil, bouteille à boire…) :
elle est recalculée à chaque lecture et avant chaque résumé, et disparaît quand la raison
disparaît. Chaque type ne dépend que de son module : sans Stock, rien sur le stock, etc.

Le résumé part une fois par jour, à l'heure choisie (fuseau de l'appareil), seulement s'il y a
du nouveau : chaque notification n'y figure qu'une fois.
"""

from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import cellar, keys, listo, stock, users, webpush
from .config import Settings
from .sealing import Sealer
from .webpush import PushError

log = logging.getLogger("popote.notifications")
I18N_DIR = Path(__file__).resolve().parent.parent / "web" / "i18n"
# Types, et s'ils sont actifs sans réglage de la personne.
KINDS = {
    "stock_low": True,
    "use_by": True,
    "cellar_drink": True,
    "cellar_opened": False,
    "listo_waiting": True,
    "meal_news": True,
    "meal_reminder": True,
}
# Date limite de consommation : prévenir 2 jours avant.
USE_BY_DAYS = 2
# Bouteille entamée « depuis longtemps » : un vin s'abîme en quelques jours, un spiritueux en mois.
OPENED_DAYS = {"wine": 5}
OPENED_DAYS_SPIRIT = 365
# Envoi à Listo qui attend depuis plus d'une heure.
LISTO_WAIT = timedelta(hours=1)
# Les notifications lues depuis plus de 30 jours ne sont plus montrées.
KEEP_READ = timedelta(days=30)
LIST_LIMIT = 200
DIGEST_LINES = 3
MAX_DEVICES = 10
# Après 5 échecs de suite, l'appareil est retiré (abonnement sans doute perdu).
MAX_FAILURES = 5
DEFAULT_SUBJECT = "mailto:popote@example.com"


class NotificationError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


@contextmanager
def _transaction(conn: sqlite3.Connection):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise


# --- Réglages


def _row(conn: sqlite3.Connection, user_id: int):
    return conn.execute("SELECT * FROM notification_settings WHERE user_id = ?", (user_id,)).fetchone()


def _zone(name: str):
    if name:
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return None


def local_now(timezone_name: str, moment: datetime | None = None) -> datetime:
    """Heure de l'appareil de la personne ; fuseau inconnu : celui du serveur (variable TZ)."""
    moment = moment or now()
    zone = _zone(timezone_name)
    return moment.astimezone(zone) if zone else moment.astimezone()


def available(conn: sqlite3.Connection, user_id: int) -> dict[str, bool]:
    """Types possibles pour la personne : selon ses modules et sa liaison avec Listo."""
    enabled = {m["id"] for m in users.modules(conn, user_id) if m["enabled"]}
    listo_on = users.listo_status(conn, user_id) != "off"
    return {
        "stock_low": "stock" in enabled,
        "use_by": "stock" in enabled,
        "cellar_drink": "cellar" in enabled,
        "cellar_opened": "cellar" in enabled,
        "listo_waiting": listo_on,
        "meal_news": "meals" in enabled,
        "meal_reminder": "meals" in enabled,
    }


def chosen(conn: sqlite3.Connection, user_id: int) -> dict[str, bool]:
    row = _row(conn, user_id)
    overrides = json.loads(row["kinds"]) if row else {}
    return {kind: bool(overrides.get(kind, default)) for kind, default in KINDS.items()}


def settings(conn: sqlite3.Connection, user_id: int) -> dict:
    row = _row(conn, user_id)
    return {
        "kinds": chosen(conn, user_id),
        "available": available(conn, user_id),
        "digest_hour": row["digest_hour"] if row else 8,
        "timezone": row["timezone"] if row else "",
        "devices": conn.execute("SELECT COUNT(*) FROM push_subscriptions WHERE user_id = ?", (user_id,)).fetchone()[0],
        "use_by_days": USE_BY_DAYS,
    }


def update_settings(
    conn: sqlite3.Connection, user_id: int, kinds: dict[str, bool] | None = None, digest_hour: int | None = None, timezone_name: str | None = None,
) -> dict:
    if kinds is not None and any(kind not in KINDS or not isinstance(value, bool) for kind, value in kinds.items()):
        raise NotificationError("kind_invalid")
    if digest_hour is not None and not 0 <= digest_hour <= 23:
        raise NotificationError("hour_invalid")
    if timezone_name and _zone(timezone_name) is None:
        raise NotificationError("timezone_invalid")
    with _transaction(conn):
        conn.execute("INSERT OR IGNORE INTO notification_settings (user_id) VALUES (?)", (user_id,))
        if kinds:
            merged = {**chosen(conn, user_id), **kinds}
            overrides = {kind: value for kind, value in merged.items() if value != KINDS[kind]}
            conn.execute("UPDATE notification_settings SET kinds = ? WHERE user_id = ?", (json.dumps(overrides), user_id))
        if digest_hour is not None:
            conn.execute("UPDATE notification_settings SET digest_hour = ? WHERE user_id = ?", (digest_hour, user_id))
        if timezone_name is not None:
            conn.execute("UPDATE notification_settings SET timezone = ? WHERE user_id = ?", (timezone_name, user_id))
    return settings(conn, user_id)


# --- Calcul


def _several(rows: list) -> bool:
    return len(rows) > 1


def _stock(conn: sqlite3.Connection, user_id: int, today: date, kinds: dict[str, bool]) -> dict[str, tuple[str, dict]]:
    found = {}
    households = stock.readable_households(conn, user_id)
    for household in households:
        where = household["name"] if _several(households) else ""
        rows = conn.execute("SELECT * FROM stock_products WHERE household_id = ?", (household["id"],)).fetchall()
        lots = stock._lots(conn, [row["id"] for row in rows])
        limit = (today + timedelta(days=USE_BY_DAYS)).isoformat()
        for row in rows:
            summary = stock._summary(row, lots[row["id"]], today)
            base = {"product_id": row["id"], "name": row["name"], "household": where}
            if kinds["stock_low"] and summary["below"]:
                found[f"stock_low:{row['id']}"] = ("stock_low", {
                    **base, "quantity": summary["quantity"], "threshold": summary["threshold"], "unit": summary["unit"],
                })
            use_by = min((lot["use_by"] for lot in lots[row["id"]] if lot["use_by"] and lot["quantity"] > 0), default=None)
            if kinds["use_by"] and use_by and use_by <= limit:
                found[f"use_by:{row['id']}:{use_by}"] = ("use_by", {**base, "date": use_by})
    return found


def _cellar(conn: sqlite3.Connection, user_id: int, today: date, kinds: dict[str, bool]) -> dict[str, tuple[str, dict]]:
    found = {}
    households = cellar.readable_households(conn, user_id)
    hidden = cellar._hidden(conn, user_id)
    for household in households:
        where = household["name"] if _several(households) else ""
        access = cellar.require(conn, household["id"], user_id)
        for item in cellar._visible_items(conn, household["id"], access, user_id, today):
            if item["type"] in hidden or not item["count"]:
                continue
            title = f"{item['name']} {item['vintage']}" if item["vintage"] else item["name"]
            base = {"item_id": item["id"], "name": title, "type": item["type"], "household": where}
            if kinds["cellar_drink"] and item["window"] in ("ending", "past"):
                found[f"cellar_drink:{item['id']}:{item['window']}"] = ("cellar_drink", {
                    **base, "window": item["window"], "until": item["drink_until"],
                    # Bière : date limite de la bouteille la plus pressée.
                    **({"date": item["best_before"]} if item["type"] == "beer" else {}),
                })
            if kinds["cellar_opened"]:
                days = OPENED_DAYS.get(item["type"], OPENED_DAYS_SPIRIT)
                limit = (today - timedelta(days=days)).isoformat()
                opened = sorted(b["opened_on"] for b in item["open_bottles"] if b["opened_on"])
                if opened and opened[0] <= limit:
                    found[f"cellar_opened:{item['id']}:{opened[0]}"] = ("cellar_opened", {**base, "opened_on": opened[0]})
    return found


def _listo(conn: sqlite3.Connection, user_id: int, moment: datetime) -> dict[str, tuple[str, dict]]:
    entries = listo.outbox(conn, user_id)
    old = _iso(moment - LISTO_WAIT)
    late = [e for e in entries["waiting"] if e["created_at"] <= old]
    if not late and not entries["abandoned"]:
        return {}
    count = len(entries["waiting"]) + len(entries["abandoned"])
    return {"listo_waiting": ("listo_waiting", {"count": count, "abandoned": len(entries["abandoned"])})}


def _meals(conn: sqlite3.Connection, user_id: int, today: date, kinds: dict[str, bool]) -> dict[str, tuple[str, dict]]:
    """Repas partagés : pour les hôtes, les réponses et apports des invités arrivés depuis leur
    dernière visite du repas, regroupés ; pour les comptes invités, un rappel la veille."""
    found = {}
    if kinds["meal_news"]:
        rows = conn.execute(
            "SELECT s.id, s.title, COALESCE(v.seen_at, s.created_at) AS seen FROM shared_meals s"
            " JOIN household_members m ON m.household_id = s.household_id AND m.user_id = ?"
            " LEFT JOIN shared_meal_seen v ON v.meal_id = s.id AND v.user_id = ?"
            " WHERE s.archived_at IS NULL AND s.cancelled_at IS NULL AND s.day >= ?",
            (user_id, user_id, today.isoformat()),
        ).fetchall()
        for row in rows:
            answers = conn.execute(
                "SELECT COUNT(*) FROM shared_meal_responses WHERE meal_id = ? AND updated_at > ?", (row["id"], row["seen"])
            ).fetchone()[0]
            brought = conn.execute(
                "SELECT COUNT(*) FROM shared_meal_contributions WHERE meal_id = ? AND by_hosts = 0 AND updated_at > ?", (row["id"], row["seen"])
            ).fetchone()[0]
            if answers or brought:
                found[f"meal_news:{row['id']}:{answers}:{brought}"] = ("meal_news", {
                    "meal_id": row["id"], "name": row["title"], "responses": answers, "contributions": brought,
                })
    if kinds["meal_reminder"]:
        tomorrow = (today + timedelta(days=1)).isoformat()
        rows = conn.execute(
            "SELECT s.id, s.title, s.day, s.time FROM shared_meals s JOIN shared_meal_guests g ON g.meal_id = s.id AND g.user_id = ?"
            " LEFT JOIN shared_meal_responses r ON r.meal_id = s.id AND r.user_id = g.user_id"
            " WHERE s.day = ? AND s.cancelled_at IS NULL AND s.archived_at IS NULL AND COALESCE(r.status, '') != 'no'",
            (user_id, tomorrow),
        ).fetchall()
        for row in rows:
            found[f"meal_reminder:{row['id']}:{row['day']}"] = ("meal_reminder", {
                "meal_id": row["id"], "name": row["title"], "date": row["day"], "time": row["time"],
            })
    return found


def current(conn: sqlite3.Connection, user_id: int, today: date, moment: datetime | None = None) -> dict[str, tuple[str, dict]]:
    """Raisons actuelles de notifier, selon les types choisis et possibles : {clé: (type, données)}."""
    possible = available(conn, user_id)
    kinds = {kind: on and possible[kind] for kind, on in chosen(conn, user_id).items()}
    found: dict[str, tuple[str, dict]] = {}
    if kinds["stock_low"] or kinds["use_by"]:
        found.update(_stock(conn, user_id, today, kinds))
    if kinds["cellar_drink"] or kinds["cellar_opened"]:
        found.update(_cellar(conn, user_id, today, kinds))
    if kinds["listo_waiting"]:
        found.update(_listo(conn, user_id, moment or now()))
    if kinds["meal_news"] or kinds["meal_reminder"]:
        found.update(_meals(conn, user_id, today, kinds))
    return found


def _today(conn: sqlite3.Connection, user_id: int, moment: datetime) -> date:
    row = _row(conn, user_id)
    return local_now(row["timezone"] if row else "", moment).date()


def refresh(conn: sqlite3.Connection, user_id: int, moment: datetime | None = None) -> None:
    """Met les notifications de la personne en accord avec la situation actuelle."""
    moment = moment or now()
    found = current(conn, user_id, _today(conn, user_id, moment), moment)
    with _transaction(conn):
        existing = {row["key"]: row for row in conn.execute("SELECT id, key, params FROM notifications WHERE user_id = ?", (user_id,))}
        for key in existing.keys() - found.keys():
            conn.execute("DELETE FROM notifications WHERE id = ?", (existing[key]["id"],))
        for key, (kind, params) in found.items():
            text = json.dumps(params, ensure_ascii=False, sort_keys=True)
            if key not in existing:
                conn.execute(
                    "INSERT INTO notifications (user_id, kind, key, params, created_at) VALUES (?, ?, ?, ?, ?)",
                    (user_id, kind, key, text, _iso(moment)),
                )
            elif existing[key]["params"] != text:
                conn.execute("UPDATE notifications SET params = ? WHERE id = ?", (text, existing[key]["id"]))


# À date égale, les plus urgentes d'abord.
PRIORITY = {"meal_reminder": 0, "use_by": 1, "stock_low": 2, "meal_news": 3, "listo_waiting": 4, "cellar_drink": 5, "cellar_opened": 6}


def _order(entry: dict) -> tuple:
    params = entry["params"]
    return (PRIORITY.get(entry["kind"], 9), params.get("date", ""), params.get("window") != "past", params.get("until") or 0, str(params.get("name", "")).casefold())


def _entry(row) -> dict:
    return {"id": row["id"], "kind": row["kind"], "params": json.loads(row["params"]), "created_at": row["created_at"], "read": row["read_at"] is not None}


def listing(conn: sqlite3.Connection, user_id: int, moment: datetime | None = None) -> dict:
    """Notifications à montrer, la plus récente d'abord (lues depuis plus de 30 jours : cachées)."""
    moment = moment or now()
    refresh(conn, user_id, moment)
    rows = conn.execute(
        "SELECT * FROM notifications WHERE user_id = ? AND (read_at IS NULL OR read_at >= ?) ORDER BY created_at DESC, id DESC LIMIT ?",
        (user_id, _iso(moment - KEEP_READ), LIST_LIMIT),
    ).fetchall()
    items = sorted((_entry(row) for row in rows), key=_order)
    items.sort(key=lambda entry: entry["created_at"], reverse=True)
    return {"items": items, "unread": unread(conn, user_id)}


def unread(conn: sqlite3.Connection, user_id: int) -> int:
    return conn.execute("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND read_at IS NULL", (user_id,)).fetchone()[0]


def count(conn: sqlite3.Connection, user_id: int, moment: datetime | None = None) -> dict:
    refresh(conn, user_id, moment)
    return {"unread": unread(conn, user_id)}


def mark_read(conn: sqlite3.Connection, user_id: int, ids: list[int] | None = None, moment: datetime | None = None) -> dict:
    """Marque comme lues les notifications données, ou toutes."""
    stamp = _iso(moment or now())
    if ids is None:
        conn.execute("UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL", (stamp, user_id))
    elif ids:
        marks = ",".join("?" * len(ids))
        conn.execute(f"UPDATE notifications SET read_at = ? WHERE user_id = ? AND read_at IS NULL AND id IN ({marks})", (stamp, user_id, *ids))
    return {"unread": unread(conn, user_id)}


# --- Textes du téléphone (mêmes textes que l'interface : web/i18n)


@lru_cache(maxsize=4)
def _messages(language: str) -> dict[str, str]:
    path = I18N_DIR / f"{language if language in ('fr', 'en') else 'fr'}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _plural(language: str, number: int) -> str:
    # Règles CLDR : en français, 0 et 1 sont au singulier.
    if language == "fr":
        return "one" if number in (0, 1) else "other"
    return "one" if number == 1 else "other"


def _t(language: str, key: str, number: int | None = None, **params) -> str:
    messages = _messages(language)
    if number is not None:
        key = f"{key}.{_plural(language, number)}"
    text = messages.get(key) or _messages("fr").get(key, key)
    for name, value in params.items():
        text = text.replace("{" + name + "}", str(value))
    return text


def text(language: str, kind: str, params: dict, today: date) -> str:
    """Phrase d'une notification, comme l'interface l'écrit (fichier web/js/views/notifications.js)."""
    name = params.get("name", "")
    if kind == "stock_low":
        return _t(language, "notif.stock_low", name=name)
    if kind == "use_by" or (kind == "cellar_drink" and params.get("date")):
        # Date limite d'un produit du stock, ou d'une bière (« à boire »).
        days = (date.fromisoformat(params["date"]) - today).days
        state = "past" if days < 0 else "today" if days == 0 else "tomorrow" if days == 1 else "soon"
        prefix = "notif.use_by" if kind == "use_by" else "notif.beer"
        return _t(language, f"{prefix}.{state}", name=name, days=days)
    if kind == "cellar_drink":
        return _t(language, f"notif.cellar.{params['window']}", name=name, year=params.get("until") or "")
    if kind == "cellar_opened":
        days = max(0, (today - date.fromisoformat(params["opened_on"])).days)
        return _t(language, "notif.cellar.opened", days, name=name, days=days)
    if kind == "listo_waiting":
        return _t(language, "notif.listo", params["count"], count=params["count"])
    if kind == "meal_news":
        parts = [_t(language, "notif.meal.responses", params["responses"], n=params["responses"]) if params["responses"] else "",
                 _t(language, "notif.meal.contributions", params["contributions"], n=params["contributions"]) if params["contributions"] else ""]
        what = _t(language, "notif.meal.both", first=parts[0], second=parts[1]) if all(parts) else parts[0] or parts[1]
        return _t(language, "notif.meal.news", what=what, name=name)
    if kind == "meal_reminder":
        return _t(language, "notif.meal.reminder", name=name)
    return kind


def digest_message(language: str, rows: list, today: date) -> dict:
    """Résumé du jour : titre « 3 choses à voir aujourd'hui » et les premières lignes."""
    lines = [text(language, row["kind"], json.loads(row["params"]), today) for row in rows[:DIGEST_LINES]]
    if len(rows) > DIGEST_LINES:
        lines.append(_t(language, "notif.push.more", len(rows) - DIGEST_LINES, count=len(rows) - DIGEST_LINES))
    return {
        "title": _t(language, "notif.push.title", len(rows), count=len(rows)),
        "body": "\n".join(lines),
        "url": "/#/notifications",
        "tag": "popote-digest",
    }


# --- Appareils (Web Push)


def push_key(conn: sqlite3.Connection, sealer: Sealer) -> str:
    return webpush.public_key(keys.vapid_key(conn, sealer))


def subscribe(
    conn: sqlite3.Connection, user_id: int, endpoint: str, p256dh: str, auth: str,
    moment: datetime | None = None, session_id: str | None = None,
) -> dict:
    """Enregistre l'appareil. Un appareil déjà enregistré pour une autre personne lui est
    confié seulement avec les mêmes clés (même navigateur) : connaître l'adresse ne suffit pas.
    Il suit la session `session_id` : il cesse de recevoir quand elle se ferme."""
    try:
        webpush.check_subscription(endpoint, p256dh, auth)
    except PushError as error:
        raise NotificationError(error.code) from None
    with _transaction(conn):
        owned = conn.execute("SELECT user_id, p256dh, auth FROM push_subscriptions WHERE endpoint = ?", (endpoint,)).fetchone()
        if owned is not None and owned["user_id"] != user_id and (owned["p256dh"], owned["auth"]) != (p256dh, auth):
            raise NotificationError("device_taken", 409)
        if owned is None and conn.execute("SELECT COUNT(*) FROM push_subscriptions WHERE user_id = ?", (user_id,)).fetchone()[0] >= MAX_DEVICES:
            raise NotificationError("too_many_devices")
        conn.execute(
            "INSERT INTO push_subscriptions (user_id, endpoint, p256dh, auth, created_at, session_id) VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (endpoint) DO UPDATE SET user_id = excluded.user_id, p256dh = excluded.p256dh, auth = excluded.auth,"
            " session_id = excluded.session_id, failures = 0",
            (user_id, endpoint, p256dh, auth, _iso(moment or now()), session_id),
        )
    return settings(conn, user_id)


def unsubscribe(conn: sqlite3.Connection, user_id: int, endpoint: str) -> dict:
    conn.execute("DELETE FROM push_subscriptions WHERE user_id = ? AND endpoint = ?", (user_id, endpoint))
    return settings(conn, user_id)


def _subject(app_settings: Settings) -> str:
    return app_settings.public_url if app_settings.public_url.startswith("https://") else DEFAULT_SUBJECT


def send_to_user(conn: sqlite3.Connection, sealer: Sealer, app_settings: Settings, user_id: int, message: dict, moment: datetime | None = None) -> int:
    """Envoie un message à tous les appareils de la personne ; renvoie le nombre d'appareils atteints."""
    pem = keys.vapid_key(conn, sealer)
    subject = _subject(app_settings)
    reached = 0
    for row in conn.execute("SELECT * FROM push_subscriptions WHERE user_id = ?", (user_id,)).fetchall():
        try:
            status = webpush.send(pem, subject, dict(row), message)
        except PushError as error:
            status = None
            log.warning("Notification du téléphone : %s (compte %s).", error.code, user_id)
        if status is not None and 200 <= status < 300:
            reached += 1
            conn.execute("UPDATE push_subscriptions SET sent_at = ?, failures = 0 WHERE id = ?", (_iso(moment or now()), row["id"]))
        elif status in (404, 410) or row["failures"] + 1 >= MAX_FAILURES:
            # Appareil désabonné (ou perdu) : il n'existe plus pour le service de notification.
            conn.execute("DELETE FROM push_subscriptions WHERE id = ?", (row["id"],))
            log.info("Notification du téléphone : appareil retiré (compte %s, réponse %s).", user_id, status)
        else:
            conn.execute("UPDATE push_subscriptions SET failures = failures + 1 WHERE id = ?", (row["id"],))
            log.warning("Notification du téléphone refusée (compte %s, réponse %s).", user_id, status)
    return reached


def send_test(conn: sqlite3.Connection, sealer: Sealer, app_settings: Settings, user_id: int, language: str) -> dict:
    if not conn.execute("SELECT 1 FROM push_subscriptions WHERE user_id = ?", (user_id,)).fetchone():
        raise NotificationError("no_device", 409)
    message = {"title": _t(language, "notif.push.test.title"), "body": _t(language, "notif.push.test.body"), "url": "/#/notifications", "tag": "popote-test"}
    return {"reached": send_to_user(conn, sealer, app_settings, user_id, message)}


def send_digests(conn: sqlite3.Connection, sealer: Sealer, app_settings: Settings, moment: datetime | None = None) -> int:
    """Résumé du jour pour chaque personne dont l'heure est passée ; renvoie le nombre de résumés envoyés."""
    moment = moment or now()
    sent = 0
    for (user_id,) in conn.execute("SELECT DISTINCT user_id FROM push_subscriptions").fetchall():
        row = _row(conn, user_id)
        local = local_now(row["timezone"] if row else "", moment)
        hour = row["digest_hour"] if row else 8
        if local.hour < hour or (row and row["digest_on"] == local.date().isoformat()):
            continue
        refresh(conn, user_id, moment)
        fresh = conn.execute(
            "SELECT * FROM notifications WHERE user_id = ? AND read_at IS NULL AND pushed_at IS NULL ORDER BY created_at, id", (user_id,),
        ).fetchall()
        if fresh:
            message = digest_message(users.language(conn, user_id), fresh, local.date())
            if not send_to_user(conn, sealer, app_settings, user_id, message, moment):
                # Aucun appareil atteint : nouvel essai au prochain passage.
                if conn.execute("SELECT 1 FROM push_subscriptions WHERE user_id = ?", (user_id,)).fetchone():
                    continue
            marks = ",".join("?" * len(fresh))
            conn.execute(f"UPDATE notifications SET pushed_at = ? WHERE id IN ({marks})", (_iso(moment), *[r["id"] for r in fresh]))
            sent += 1
        conn.execute("INSERT OR IGNORE INTO notification_settings (user_id) VALUES (?)", (user_id,))
        conn.execute("UPDATE notification_settings SET digest_on = ? WHERE user_id = ?", (local.date().isoformat(), user_id))
    return sent
