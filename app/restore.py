"""Restauration d'un export de la famille : toutes les données sont remplacées par celles de l'archive.

Réservée aux administrateurs, en trois temps : l'archive est déposée et lue (aperçu,
rien ne change), puis restaurée après confirmation, avec une copie de la base gardée
30 jours pour revenir en arrière.

Ce qui est remplacé : recettes, foyers, stock, cave, photos, et pour chaque compte ses
favoris, notes, historique, réglages d'affichage, modules et accueil. Les tables sont
vidées puis remplies avec les numéros de l'archive (les liens vers une recette restent
bons). Les comptes sont rapprochés par identifiant : un compte existant garde son mot de
passe, sa double authentification, ses clés et sa connexion à Listo ; un compte absent
est créé sans mot de passe, à donner ensuite. Les réglages d'administration ne bougent pas.
Les liens publics (partages) sont tous retirés.

Les anciennes photos restent sur le disque tant qu'une copie de la base peut en avoir
besoin ; elles partent avec la dernière copie.
"""

from __future__ import annotations

import json
import re
import secrets
import sqlite3
import zipfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

from . import accounts, db, equipment, nutrition, photos, translation
from .export import FORMAT

VERSIONS = (1, 2)
KEEP = timedelta(days=30)
# Archive déposée mais pas restaurée : effacée au bout d'un jour.
UPLOAD_KEEP = timedelta(days=1)
MAX_JSON = 256 * 1024 * 1024
TOKEN = re.compile(r"^[0-9a-f]{32}$")
BACKUP = re.compile(r"^avant-restauration-(\d{8}T\d{6}Z)\.sqlite3$")
PHOTO_FILE = re.compile(r"^photos/([0-9a-f]{32})\.jpg$")

# Tables vidées, enfants d'abord (les clés étrangères sont actives).
REPLACED = (
    "translations", "public_links", "shared_meal_seen", "shared_meal_contributions", "shared_meal_needs", "shared_meal_responses", "shared_meal_guests", "shared_meals", "meal_plan", "planning_user", "notifications", "daily_recipe", "recipe_cooked", "recipe_user", "recipe_families", "recipe_provenance", "recipe_nutrition", "nutrition_links",
    "recipe_equipment", "recipe_tags", "recipe_steps", "recipe_ingredients",
    "stock_equivalences", "stock_ingredient_links", "stock_provenance", "stock_lots", "stock_products", "stock_locations", "stock_user",
    "cellar_ingredient_links", "cellar_tastings", "cellar_reviews", "cellar_provenance", "cellar_bottles", "cellar_items",
    "household_cellar_places", "household_cellar_types", "cellar_places", "cellar_wines", "cellar_user",
    "household_requests", "household_members", "households",
    "user_tiles", "user_home", "user_settings", "user_modules",
)


class RestoreError(Exception):
    def __init__(self, code: str, status: int = 422):
        super().__init__(code)
        self.code = code
        self.status = status


def _now() -> datetime:
    return datetime.now(UTC)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y%m%dT%H%M%SZ")


def uploads_dir(data_dir: Path) -> Path:
    return data_dir / "restauration"


def backups_dir(data_dir: Path) -> Path:
    return data_dir / "copies"


# --- Archive déposée


def new_upload(data_dir: Path) -> tuple[str, Path]:
    """Emplacement d'une archive qu'on dépose ; les dépôts abandonnés sont effacés au passage."""
    folder = uploads_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    limit = (_now() - UPLOAD_KEEP).timestamp()
    for old in folder.glob("*.zip"):
        if old.stat().st_mtime < limit:
            old.unlink(missing_ok=True)
    token = secrets.token_hex(16)
    return token, folder / f"{token}.zip"


def upload_path(data_dir: Path, token: str) -> Path:
    path = uploads_dir(data_dir) / f"{token}.zip"
    if not TOKEN.match(token or "") or not path.exists():
        raise RestoreError("archive_missing", 404)
    return path


def discard(data_dir: Path, token: str) -> None:
    if TOKEN.match(token or ""):
        (uploads_dir(data_dir) / f"{token}.zip").unlink(missing_ok=True)


def read(path: Path) -> dict:
    """Lit et vérifie `export.json` : un export de la famille, dans une version connue."""
    try:
        with zipfile.ZipFile(path) as archive:
            info = archive.getinfo("export.json")
            if info.file_size > MAX_JSON:
                raise RestoreError("archive_invalid")
            data = json.loads(archive.read(info))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as error:
        raise RestoreError("archive_invalid") from error
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise RestoreError("archive_invalid")
    if data.get("version") not in VERSIONS:
        raise RestoreError("version_unsupported")
    if data.get("scope") != "family":
        raise RestoreError("not_family")
    for key in ("users", "recipes", "households", "photos", "stock", "cellar", "planning", "shared_meals"):
        if not isinstance(data.get(key, []), list):
            raise RestoreError("archive_invalid")
    return data


def _counts(data: dict) -> dict:
    items = [item for home in data.get("cellar", []) for item in home.get("items", [])]
    return {
        "recipes": len(data.get("recipes", [])),
        "households": len(data.get("households", [])),
        "products": sum(len(home.get("products", [])) for home in data.get("stock", [])),
        "bottles": sum(1 for item in items for b in item.get("bottles", []) if b.get("status") in ("cellar", "opened")),
        "photos": len(data.get("photos", [])),
        "users": len(data.get("users", [])),
    }


def _current(conn: sqlite3.Connection) -> dict:
    one = lambda sql: conn.execute(sql).fetchone()[0]  # noqa: E731
    return {
        "recipes": one("SELECT count(*) FROM recipes"),
        "households": one("SELECT count(*) FROM households"),
        "products": one("SELECT count(*) FROM stock_products"),
        "bottles": one("SELECT count(*) FROM cellar_bottles WHERE status IN ('cellar', 'opened')"),
    }


def _username(value) -> str | None:
    try:
        return accounts.clean_username(value)
    except (accounts.AccountError, TypeError, AttributeError):
        return None


def preview(conn: sqlite3.Connection, data: dict, user_id: int, size: int) -> dict:
    """Ce que contient l'archive et ce qu'il adviendra de chaque compte ; rien ne change."""
    me = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()["username"]
    people = []
    for user in data.get("users", []):
        name = _username(user.get("username"))
        if not name:
            continue
        row = conn.execute("SELECT password_hash, oidc_only FROM users WHERE username = ?", (name,)).fetchone()
        status = "me" if name == me else "kept" if row else "created"
        people.append({"username": name, "name": user.get("name") or name, "status": status})
    exported_by = data.get("exported_by") or {}
    return {
        "exported_at": data.get("exported_at"),
        "exported_by": exported_by.get("name") if isinstance(exported_by, dict) else None,
        "app_version": data.get("app_version"),
        "version": data["version"],
        "size": size,
        "counts": _counts(data),
        "current": _current(conn),
        "accounts": people,
    }


# --- Copies de la base


def backups(data_dir: Path, now: datetime | None = None) -> list[dict]:
    """Copies gardées, la plus récente d'abord ; celles de plus de 30 jours sont effacées."""
    folder = backups_dir(data_dir)
    now = now or _now()
    result = []
    for path in sorted(folder.glob("avant-restauration-*.sqlite3"), reverse=True) if folder.exists() else []:
        match = BACKUP.match(path.name)
        if not match:
            continue
        made = datetime.strptime(match.group(1), "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
        if now - made > KEEP:
            path.unlink(missing_ok=True)
            continue
        result.append({
            "name": path.name,
            "created_at": made.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "expires_on": (made + KEEP).date().isoformat(),
            "size": path.stat().st_size,
        })
    return result


def _backup(conn: sqlite3.Connection, data_dir: Path) -> dict:
    folder = backups_dir(data_dir)
    folder.mkdir(parents=True, exist_ok=True)
    moment = _now()
    path = folder / f"avant-restauration-{_stamp(moment)}.sqlite3"
    target = sqlite3.connect(path)
    try:
        conn.backup(target)
    finally:
        target.close()
    return {"name": path.name, "created_at": moment.strftime("%Y-%m-%dT%H:%M:%SZ"), "expires_on": (moment + KEEP).date().isoformat()}


def collect_photo_files(conn: sqlite3.Connection, data_dir: Path, now: datetime | None = None) -> int:
    """Sans copie de la base en cours, efface les fichiers de photos qu'aucune ligne ne connaît
    (anciennes photos d'avant une restauration). Les fichiers récents sont laissés : une photo
    en cours d'envoi a ses fichiers avant sa ligne."""
    if backups(data_dir, now):
        return 0
    folder = photos.directory(data_dir)
    if not folder.exists():
        return 0
    known = {row[0] for row in conn.execute("SELECT id FROM photos")}
    limit = ((now or _now()) - timedelta(days=1)).timestamp()
    removed = 0
    for path in folder.glob("*.jpg"):
        photo_id = path.stem.rsplit("-", 1)[0]
        if photo_id not in known and path.stat().st_mtime < limit:
            path.unlink(missing_ok=True)
            removed += 1
    return removed


def revert(conn: sqlite3.Connection, data_dir: Path, name: str) -> None:
    """Remet la base telle qu'elle était avant une restauration (copie gardée)."""
    if not BACKUP.match(name or "") or name not in {b["name"] for b in backups(data_dir)}:
        raise RestoreError("backup_missing", 404)
    kept = _security_rows(conn)
    source = sqlite3.connect(backups_dir(data_dir) / name)
    try:
        source.backup(conn)
    finally:
        source.close()
    db.migrate(conn)
    _put_back_security_rows(conn, kept)


def _security_rows(conn: sqlite3.Connection) -> dict:
    """Sessions ouvertes et journal de sécurité : ils ne reviennent pas en arrière avec la base."""
    return {
        "sessions": [dict(r) for r in conn.execute("SELECT * FROM sessions")],
        "audit_log": [dict(r) for r in conn.execute("SELECT * FROM audit_log")],
    }


def _put_back_security_rows(conn: sqlite3.Connection, kept: dict) -> None:
    users = {r[0] for r in conn.execute("SELECT id FROM users")}
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("DELETE FROM sessions")
        for row in kept["sessions"]:
            if row["user_id"] in users:
                conn.execute(
                    "INSERT INTO sessions (id, user_id, method, user_agent, created_at, last_seen_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (row["id"], row["user_id"], row["method"], row["user_agent"], row["created_at"], row["last_seen_at"]),
                )
        conn.execute("DELETE FROM audit_log")
        for row in kept["audit_log"]:
            conn.execute(
                "INSERT INTO audit_log (id, at, action, actor_id, target_id, ip, detail) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    row["id"], row["at"], row["action"],
                    row["actor_id"] if row["actor_id"] in users else None,
                    row["target_id"] if row["target_id"] in users else None,
                    row["ip"], row["detail"],
                ),
            )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


# --- Restauration


def _rating(value) -> int | None:
    """Note exportée sur 5 (demi-points) → stockée de 1 à 10."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.5 <= value <= 5:
        return None
    return int(round(value * 2))


def _tile(tile: dict, version: int) -> tuple[str, str, str]:
    """Tuile de l'accueil ; en version 1, une taille (small, large…) à convertir comme la migration 0015."""
    name = tile.get("tile")
    if version >= 2:
        return name, tile.get("width") or "full", tile.get("content") or ""
    size = tile.get("size")
    width = "half" if size == "small" else "full"
    if name == "recipe_of_day":
        content = "photo" if size == "large" else "compact"
    elif name in ("favorites", "recent", "stock_soon", "stock_below"):
        content = "6" if size == "large" else "3"
    else:
        content = ""
    return name, width, content


def _photo_files(archive: zipfile.ZipFile, data_dir: Path, data: dict) -> set[str]:
    """Écrit les photos de l'archive (pleine taille et vignette) ; renvoie celles qui sont lisibles."""
    names = {m.group(1): info for info in archive.infolist() if (m := PHOTO_FILE.match(info.filename))}
    done = set()
    for photo in data.get("photos", []):
        photo_id = photo.get("id")
        info = names.get(photo_id)
        if info is None or info.file_size > photos.MAX_BYTES:
            continue
        if photos.file_path(data_dir, photo_id, "full").exists() and photos.file_path(data_dir, photo_id, "thumb").exists():
            done.add(photo_id)
            continue
        try:
            photos.write_files(data_dir, photo_id, archive.read(info))
            done.add(photo_id)
        except photos.InvalidImage:
            continue
    return done


def restore(conn: sqlite3.Connection, data_dir: Path, path: Path, user_id: int, keep_copy: bool = True) -> dict:
    """Remplace toutes les données par celles de l'archive. Renvoie le résumé de la fin."""
    data = read(path)
    copy = _backup(conn, data_dir) if keep_copy else None
    with zipfile.ZipFile(path) as archive:
        _photo_files(archive, data_dir, data)
    version = data["version"]
    me = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()["username"]
    created: list[dict] = []
    conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("UPDATE recipes SET parent_id = NULL")
        for table in REPLACED:
            conn.execute(f"DELETE FROM {table}")  # noqa: S608 — noms fixes ci-dessus
        conn.execute("UPDATE recipes SET photo_id = NULL")
        conn.execute("DELETE FROM recipes")
        conn.execute("DELETE FROM photos")
        users = _users(conn, data, me, created)
        _insert_photos(conn, data)
        _recipes(conn, data, users)
        nutrition.restore_links(conn, data.get("nutrition_links"))
        _people(conn, data, users, version)
        _households(conn, data, users)
        _stock(conn, data)
        _cellar(conn, data, users)
        _planning(conn, data, users)
        _shared_meals(conn, data, users)
        conn.execute("COMMIT")
    except (sqlite3.IntegrityError, KeyError, TypeError, ValueError, AttributeError) as error:
        # Archive incohérente (modifiée à la main, abîmée) : rien n'a changé.
        conn.execute("ROLLBACK")
        raise RestoreError("archive_invalid") from error
    except Exception:
        conn.execute("ROLLBACK")
        raise
    path.unlink(missing_ok=True)
    return {
        "counts": {**_current(conn), "photos": conn.execute("SELECT count(*) FROM photos").fetchone()[0]},
        "created": created,
        "backup": copy,
    }


def _users(conn: sqlite3.Connection, data: dict, me: str, created: list[dict]) -> dict[int, int]:
    """Numéro d'un compte dans l'archive → numéro ici, en rapprochant par identifiant."""
    mapping: dict[int, int] = {}
    for user in data.get("users", []):
        name = _username(user.get("username"))
        if not name or not isinstance(user.get("id"), int):
            continue
        row = conn.execute("SELECT id FROM users WHERE username = ?", (name,)).fetchone()
        if row is None:
            new_id = accounts._insert(conn, name, accounts.clean_name(user.get("name") or "", name), is_admin=bool(user.get("is_admin")))
            if user.get("email"):
                conn.execute("UPDATE users SET email = ? WHERE id = ?", (str(user["email"])[:200], new_id))
            created.append({"id": new_id, "username": name, "name": user.get("name") or name})
            mapping[user["id"]] = new_id
        else:
            mapping[user["id"]] = row["id"]
    return mapping


def _insert_photos(conn: sqlite3.Connection, data: dict) -> None:
    for photo in data.get("photos", []):
        if re.match(photos.ID_PATTERN, str(photo.get("id"))):
            conn.execute(
                "INSERT OR IGNORE INTO photos (id, width, height, created_at) VALUES (?, ?, ?, ?)",
                (photo["id"], int(photo.get("width") or 0), int(photo.get("height") or 0), photo.get("created_at") or _now().strftime("%Y-%m-%dT%H:%M:%SZ")),
            )


def _photo(conn: sqlite3.Connection, photo_id) -> str | None:
    return photo_id if photo_id and conn.execute("SELECT 1 FROM photos WHERE id = ?", (photo_id,)).fetchone() else None


def _when(value) -> str:
    return value if isinstance(value, str) and value else _now().strftime("%Y-%m-%dT%H:%M:%SZ")


def _recipes(conn: sqlite3.Connection, data: dict, users: dict) -> None:
    parents = []
    for recipe in data.get("recipes", []):
        rid = recipe["id"]
        conn.execute(
            "INSERT INTO recipes (id, title, category, servings, prep_minutes, cook_minutes, rest_minutes, source, photo_id, created_by, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                rid, recipe["title"], recipe.get("category"), recipe.get("servings") or 4, recipe.get("prep_minutes"),
                recipe.get("cook_minutes"), recipe.get("rest_minutes"), recipe.get("source") or "", _photo(conn, recipe.get("photo_id")),
                users.get(recipe.get("created_by")), _when(recipe.get("created_at")), _when(recipe.get("updated_at")),
            ),
        )
        if recipe.get("parent_id"):
            parents.append((recipe["parent_id"], rid))
        for tag in recipe.get("tags", []):
            conn.execute("INSERT OR IGNORE INTO recipe_tags (recipe_id, tag) VALUES (?, ?)", (rid, tag))
        equipment.write(conn, rid, recipe.get("equipment") or [])
        if recipe.get("lang") in translation.LANGS:
            conn.execute("UPDATE recipes SET lang = ? WHERE id = ?", (recipe["lang"], rid))
        translation.restore(conn, "recipe", rid, recipe.get("translations"), users.get(recipe.get("created_by")))
        for position, item in enumerate(recipe.get("ingredients", [])):
            conn.execute(
                "INSERT INTO recipe_ingredients (recipe_id, position, group_name, quantity, quantity_max, unit, name, note) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (rid, position, item.get("group") or "", item.get("quantity"), item.get("quantity_max"), item.get("unit") or "", item["name"], item.get("note") or ""),
            )
        for position, step in enumerate(recipe.get("steps", [])):
            conn.execute(
                "INSERT INTO recipe_steps (recipe_id, position, text, photo_id, timer_minutes) VALUES (?, ?, ?, ?, ?)",
                (rid, position, step["text"], _photo(conn, step.get("photo_id")), step.get("timer_minutes")),
            )
        for field, origin in (recipe.get("provenance") or {}).items():
            conn.execute(
                "INSERT INTO recipe_provenance (recipe_id, field, source, method, confidence, imported_at) VALUES (?, ?, ?, ?, ?, ?)",
                (rid, field, origin["source"], origin["method"], origin["confidence"], _when(origin.get("imported_at"))),
            )
        nutrition.restore_recipe(conn, rid, recipe.get("nutrition"))
        if isinstance(recipe.get("pairing_families"), list):
            conn.execute("INSERT INTO recipe_families (recipe_id, families) VALUES (?, ?)", (rid, json.dumps(recipe["pairing_families"])))
    for parent, child in parents:
        conn.execute("UPDATE recipes SET parent_id = ? WHERE id = ? AND EXISTS (SELECT 1 FROM recipes WHERE id = ?)", (parent, child, parent))


def _people(conn: sqlite3.Connection, data: dict, users: dict, version: int) -> None:
    """Réglages, modules, accueil, favoris, notes et historique de chaque compte."""
    recipes = {row[0] for row in conn.execute("SELECT id FROM recipes")}
    for user in data.get("users", []):
        uid = users.get(user.get("id"))
        if uid is None:
            continue
        settings = user.get("settings")
        if isinstance(settings, dict):
            conn.execute(
                "INSERT OR REPLACE INTO user_settings (user_id, theme, accent, language, onboarded, show_nutrition) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    uid, settings.get("theme") or "auto", settings.get("accent") or "terracotta", settings.get("language") or "auto",
                    int(bool(settings.get("onboarded"))), int(bool(settings.get("show_nutrition"))),
                ),
            )
        for module, enabled in (user.get("modules") or {}).items():
            conn.execute("INSERT INTO user_modules (user_id, module, enabled) VALUES (?, ?, ?)", (uid, module, int(bool(enabled))))
        tiles = user.get("home_tiles") or []
        if tiles:
            conn.execute("INSERT INTO user_home (user_id, customized) VALUES (?, 1)", (uid,))
            for position, tile in enumerate(tiles):
                name, width, content = _tile(tile, version)
                conn.execute("INSERT OR IGNORE INTO user_tiles (user_id, position, tile, width, content) VALUES (?, ?, ?, ?, ?)", (uid, position, name, width, content))
        for mark in user.get("recipes", []):
            if mark.get("recipe_id") in recipes:
                conn.execute(
                    "INSERT INTO recipe_user (user_id, recipe_id, favorite, rating, comment) VALUES (?, ?, ?, ?, ?)",
                    (uid, mark["recipe_id"], int(bool(mark.get("favorite"))), _rating(mark.get("rating")), mark.get("comment") or ""),
                )
        moments = (user.get("planning") or {}).get("moments")
        if moments:
            conn.execute("INSERT INTO planning_user (user_id, moments) VALUES (?, ?)", (uid, ",".join(moments)))
        for cooked in user.get("cooked", []):
            if cooked.get("recipe_id") in recipes:
                conn.execute("INSERT INTO recipe_cooked (user_id, recipe_id, cooked_on) VALUES (?, ?, ?)", (uid, cooked["recipe_id"], cooked["date"]))


def _households(conn: sqlite3.Connection, data: dict, users: dict) -> None:
    for home in data.get("households", []):
        hid = home["id"]
        conn.execute("INSERT INTO households (id, name, created_at) VALUES (?, ?, ?)", (hid, home["name"], _when(home.get("created_at"))))
        if isinstance(home.get("equipment"), list):
            equipment.set_household(conn, hid, home["equipment"])
        if home.get("auto_translate") is True:
            conn.execute("UPDATE households SET auto_translate = 1 WHERE id = ?", (hid,))
        for member in home.get("members", []):
            uid = users.get(member.get("user_id"))
            if uid is None:
                continue
            access = member.get("access") or {}
            conn.execute(
                "INSERT INTO household_members (household_id, user_id, role, stock_access, cellar_access, cellar_all_types, cellar_all_places, joined_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    hid, uid, member.get("role") or "member", access.get("stock") or "none", access.get("cellar") or "none",
                    int(access.get("cellar_types") is None), int(access.get("cellar_places") is None), _when(member.get("joined_at")),
                ),
            )
            for cellar_type in access.get("cellar_types") or []:
                conn.execute("INSERT OR IGNORE INTO household_cellar_types (household_id, user_id, type) VALUES (?, ?, ?)", (hid, uid, cellar_type))
        for request in home.get("requests", []):
            uid = users.get(request.get("user_id"))
            if uid is not None:
                conn.execute("INSERT OR IGNORE INTO household_requests (household_id, user_id, created_at) VALUES (?, ?, ?)", (hid, uid, _when(request.get("created_at"))))


def _stock(conn: sqlite3.Connection, data: dict) -> None:
    for home in data.get("stock", []):
        hid = home["household_id"]
        for position, place in enumerate(home.get("locations", [])):
            conn.execute("INSERT INTO stock_locations (id, household_id, name, position) VALUES (?, ?, ?, ?)", (place["id"], hid, place["name"], place.get("position", position)))
        for product in home.get("products", []):
            pid = product["id"]
            conn.execute(
                "INSERT INTO stock_products (id, household_id, location_id, name, brand, category, unit, threshold, usual, barcode, photo_id, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    pid, hid, product.get("location_id"), product["name"], product.get("brand") or "", product.get("category") or "other",
                    product.get("unit") or "", product.get("threshold"), int(bool(product.get("usual"))), product.get("barcode"),
                    _photo(conn, product.get("photo_id")), _when(product.get("created_at")), _when(product.get("updated_at")),
                ),
            )
            for field, origin in (product.get("provenance") or {}).items():
                conn.execute(
                    "INSERT INTO stock_provenance (product_id, field, source, confidence, imported_at) VALUES (?, ?, ?, ?, ?)",
                    (pid, field, origin["source"], origin["confidence"], _when(origin.get("imported_at"))),
                )
            for lot in product.get("lots", []):
                conn.execute(
                    "INSERT INTO stock_lots (product_id, quantity, purchased_on, use_by, best_before, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (pid, lot["quantity"], lot.get("purchased_on"), lot.get("use_by"), lot.get("best_before"), _when(lot.get("created_at"))),
                )
            for eq in product.get("equivalences", []):
                conn.execute(
                    "INSERT OR IGNORE INTO stock_equivalences (product_id, unit, quantity, to_unit, source, recipe_title, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (pid, eq.get("unit") or "", eq["quantity"], eq.get("to_unit") or "", eq.get("source") or "manual", eq.get("recipe_title"), _when(eq.get("created_at"))),
                )


def _safe_details(details) -> dict:
    """Détails d'une fiche de cave : un lien d'origine qui n'est pas https est écarté,
    comme à la saisie (une archive modifiée ne doit pas glisser un lien « javascript: »)."""
    details = dict(details) if isinstance(details, dict) else {}
    url = details.get("source_url")
    if url is not None and not (
        isinstance(url, str) and url.startswith("https://") and len(url) <= 500 and not any(c.isspace() for c in url)
    ):
        details.pop("source_url")
    return details


def _cellar(conn: sqlite3.Connection, data: dict, users: dict) -> None:
    access = {}
    for home in data.get("households", []):
        for member in home.get("members", []):
            places = (member.get("access") or {}).get("cellar_places")
            if places is not None and users.get(member.get("user_id")) is not None:
                access[(home["id"], users[member["user_id"]])] = places
    for home in data.get("cellar", []):
        hid = home["household_id"]
        for place in home.get("places", []):
            conn.execute(
                "INSERT INTO cellar_places (id, household_id, room, name, kind, rows, cols, position) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (place["id"], hid, place["room"], place["name"], place["kind"], place.get("rows"), place.get("cols"), place.get("position") or 0),
            )
        for item in home.get("items", []):
            iid = item["id"]
            conn.execute(
                "INSERT INTO cellar_items (id, household_id, type, subtype, name, producer, country, region, vintage, abv, details, photo_id, created_by, created_at, updated_at, rebuy_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    iid, hid, item["type"], item.get("subtype") or "", item["name"], item.get("producer") or "", item.get("country") or "",
                    item.get("region") or "", item.get("vintage"), item.get("abv"), json.dumps(_safe_details(item.get("details")), ensure_ascii=False),
                    _photo(conn, item.get("photo_id")), users.get(item.get("created_by")), _when(item.get("created_at")), _when(item.get("updated_at")), item.get("rebuy_at"),
                ),
            )
            if item.get("lang") in translation.LANGS:
                conn.execute("UPDATE cellar_items SET lang = ? WHERE id = ?", (item["lang"], iid))
            translation.restore(conn, "cellar", iid, item.get("translations"), users.get(item.get("created_by")))
            for field, origin in (item.get("provenance") or {}).items():
                conn.execute(
                    "INSERT INTO cellar_provenance (item_id, field, source, method, confidence, reader, imported_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (iid, field, origin["source"], origin["method"], origin["confidence"], origin.get("reader") or "", _when(origin.get("imported_at"))),
                )
            for b in item.get("bottles", []):
                conn.execute(
                    "INSERT INTO cellar_bottles (id, item_id, place_id, slot_row, slot_col, volume_ml, price, purchased_on, purchased_at, gift, gift_from, barcode, status, opened_on, level, out_on, created_at, best_before)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        b["id"], iid, b.get("place_id"), b.get("slot_row"), b.get("slot_col"), b.get("volume_ml"), b.get("price"), b.get("purchased_on"),
                        b.get("purchased_at") or "", 1 if b.get("gift") else 0, b.get("gift_from") or "", b.get("barcode"), b.get("status") or "cellar", b.get("opened_on"), b.get("level"), b.get("out_on"), _when(b.get("created_at")), b.get("best_before"),
                    ),
                )
            for review in item.get("reviews", []):
                uid = users.get(review.get("user_id"))
                if uid is not None:
                    conn.execute(
                        "INSERT INTO cellar_reviews (item_id, user_id, rating, comment, updated_at) VALUES (?, ?, ?, ?, ?)",
                        (iid, uid, _rating(review.get("rating")), review.get("comment") or "", _when(review.get("updated_at"))),
                    )
            bottles = {b["id"] for b in item.get("bottles", [])}
            for tasting in item.get("tastings", []):
                conn.execute(
                    "INSERT INTO cellar_tastings (item_id, user_id, bottle_id, tasted_on, rating, comment, guests, place, created_at)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        iid, users.get(tasting.get("user_id")), tasting.get("bottle_id") if tasting.get("bottle_id") in bottles else None,
                        tasting["tasted_on"], _rating(tasting.get("rating")), tasting.get("comment") or "",
                        json.dumps(tasting.get("guests") or [], ensure_ascii=False), str(tasting.get("place") or "")[:120],
                        _when(tasting.get("created_at")),
                    ),
                )
        for wine in home.get("wines", []):
            conn.execute(
                "INSERT OR IGNORE INTO cellar_wines (household_id, producer_key, name_key, grapeminds_id, data, enriched_at) VALUES (?, ?, ?, ?, ?, ?)",
                (hid, wine["producer_key"], wine["name_key"], wine["grapeminds_id"], json.dumps(wine.get("data") or {}, ensure_ascii=False), _when(wine.get("enriched_at"))),
            )
    places = {row[0] for row in conn.execute("SELECT id FROM cellar_places")}
    for (hid, uid), allowed in access.items():
        for place_id in allowed:
            if place_id in places:
                conn.execute("INSERT OR IGNORE INTO household_cellar_places (household_id, user_id, place_id) VALUES (?, ?, ?)", (hid, uid, place_id))


def _planning(conn: sqlite3.Connection, data: dict, users: dict) -> None:
    """Planning des repas ; le lien vers l'historique « cuisinée le » n'est pas gardé."""
    homes = {row[0] for row in conn.execute("SELECT id FROM households")}
    recipes = {row[0] for row in conn.execute("SELECT id FROM recipes")}
    for home in data.get("planning", []):
        if home.get("household_id") not in homes:
            continue
        for meal in home.get("meals", []):
            recipe_id = meal.get("recipe_id") if meal.get("recipe_id") in recipes else None
            label = meal.get("label") or ""
            if recipe_id is None and not label:
                continue
            conn.execute(
                "INSERT OR IGNORE INTO meal_plan (household_id, day, moment, recipe_id, label, servings, cooked_on, created_by, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    home["household_id"], meal["day"], meal["moment"], recipe_id, label, meal.get("servings"),
                    meal.get("cooked_on"), users.get(meal.get("created_by")), _when(meal.get("created_at")),
                ),
            )


def _shared_meals(conn: sqlite3.Connection, data: dict, users: dict) -> None:
    """Repas partagés, comptes invités et réponses ; les liens ne sont pas recréés."""
    homes = {row[0] for row in conn.execute("SELECT id FROM households")}
    for meal in data.get("shared_meals", []):
        if meal.get("household_id") not in homes:
            continue
        cursor = conn.execute(
            "INSERT INTO shared_meals (household_id, title, day, time, place, note, host_name, show_responses,"
            " moved_at, cancelled_at, archived_at, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                meal["household_id"], meal["title"], meal["day"], meal.get("time") or "", meal.get("place") or "",
                meal.get("note") or "", meal["host_name"], 1 if meal.get("show_responses", True) else 0,
                meal.get("moved_at"), meal.get("cancelled_at"), meal.get("archived_at"),
                users.get(meal.get("created_by")), _when(meal.get("created_at")),
            ),
        )
        meal_id = cursor.lastrowid
        for guest in meal.get("guests", []):
            if users.get(guest):
                conn.execute("INSERT OR IGNORE INTO shared_meal_guests (meal_id, user_id) VALUES (?, ?)", (meal_id, users[guest]))
        answers = []
        for answer in meal.get("responses", []):
            account = answer.get("user_id")
            if account is not None and not users.get(account):
                answers.append(None)
                continue
            cursor = conn.execute(
                "INSERT OR IGNORE INTO shared_meal_responses (meal_id, user_id, name, status, people, note, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    meal_id, users.get(account) if account is not None else None, answer.get("name") or "",
                    answer["status"], answer.get("people") or 1, answer.get("note") or "", _when(answer.get("created_at")),
                ),
            )
            answers.append(cursor.lastrowid if cursor.rowcount else None)
        _meal_contributions(conn, meal_id, meal, answers, users)


def _meal_contributions(conn: sqlite3.Connection, meal_id: int, meal: dict, answers: list, users: dict) -> None:
    """Ce qu'il faut et les apports d'un repas ; une recette ou une fiche de cave disparue
    laisse l'apport sans raccourci."""
    needs = []
    for position, need in enumerate(meal.get("needs", [])):
        cursor = conn.execute(
            "INSERT INTO shared_meal_needs (meal_id, kind, label, wanted, position) VALUES (?, ?, ?, ?, ?)",
            (meal_id, need["kind"], need.get("label") or "", need.get("wanted") or 0, position),
        )
        needs.append(cursor.lastrowid)
    def exists(table: str, value) -> bool:
        return value is not None and conn.execute(f"SELECT 1 FROM {table} WHERE id = ?", (value,)).fetchone() is not None

    for item in meal.get("contributions", []):
        response = answers[item["response"]] if isinstance(item.get("response"), int) and 0 <= item["response"] < len(answers) else None
        if not item.get("by_hosts") and response is None:
            continue
        need = needs[item["need"]] if isinstance(item.get("need"), int) and 0 <= item["need"] < len(needs) else None
        recipe = item.get("recipe_id") if exists("recipes", item.get("recipe_id")) else None
        bottle = item.get("cellar_item") if exists("cellar_items", item.get("cellar_item")) else None
        conn.execute(
            "INSERT INTO shared_meal_contributions (meal_id, need_id, response_id, by_hosts, text, people, origin, recipe_url,"
            " recipe_id, servings, cellar_item, bottles, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                meal_id, need, None if item.get("by_hosts") else response, 1 if item.get("by_hosts") else 0, item["text"],
                item.get("people"), item.get("origin") or "any", item.get("recipe_url") or "", recipe,
                item.get("servings") if recipe else None, bottle, item.get("bottles") if bottle else None,
                users.get(item.get("created_by")), _when(item.get("created_at")),
            ),
        )
