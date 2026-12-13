"""Photos : redimensionnées à l'envoi, gardées dans DATA_DIR/photos.

Chaque photo existe en deux tailles JPEG, sans métadonnées (position GPS
comprise) : `full` (1600 px au plus) et `thumb` (480 px au plus).
"""

from __future__ import annotations

import io
import secrets
import sqlite3
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_BYTES = 20 * 1024 * 1024
# 50 Mpx : les plus grandes photos de téléphone. Un JPEG est décodé directement à une
# taille réduite (draft), ce qui garde la mémoire d'un décodage sous 100 Mo environ.
MAX_PIXELS = 50_000_000
SIZES = {"full": 1600, "thumb": 480}
ID_PATTERN = r"^[0-9a-f]{32}$"
# Une photo envoyée mais jamais rattachée à une recette est supprimée après ce délai.
ORPHAN_DELAY = timedelta(days=1)


class InvalidImage(ValueError):
    pass


def directory(data_dir: Path) -> Path:
    return data_dir / "photos"


def file_path(data_dir: Path, photo_id: str, size: str) -> Path:
    return directory(data_dir) / f"{photo_id}-{size}.jpg"


def store(conn: sqlite3.Connection, data_dir: Path, content: bytes, user_id: int | None) -> dict:
    """Vérifie l'image, l'enregistre en deux tailles et renvoie sa description."""
    photo_id = secrets.token_hex(16)
    width, height = write_files(data_dir, photo_id, content)
    conn.execute(
        "INSERT INTO photos (id, width, height, created_by) VALUES (?, ?, ?, ?)",
        (photo_id, width, height, user_id),
    )
    return {"id": photo_id, "width": width, "height": height}


def write_files(data_dir: Path, photo_id: str, content: bytes) -> tuple[int, int]:
    """Vérifie l'image et l'écrit en deux tailles sous cet identifiant ; renvoie la taille `full`.
    Sert aussi à la restauration d'une archive, qui garde les identifiants."""
    if len(content) > MAX_BYTES:
        raise InvalidImage("Image trop lourde")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            image = Image.open(io.BytesIO(content))
            if image.width * image.height > MAX_PIXELS:
                raise InvalidImage("Image trop grande")
            if image.format == "JPEG":
                # Décodage à 1/2, 1/4 ou 1/8 quand l'image dépasse largement la grande taille gardée.
                image.draft("RGB", (SIZES["full"] * 2, SIZES["full"] * 2))
            image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning) as error:
        raise InvalidImage("Format d'image non reconnu") from error
    image = ImageOps.exif_transpose(image)
    if image.mode != "RGB":
        background = Image.new("RGB", image.size, (255, 255, 255))
        rgba = image.convert("RGBA")
        background.paste(rgba, mask=rgba.getchannel("A"))
        image = background

    directory(data_dir).mkdir(parents=True, exist_ok=True)
    width, height = image.size
    for size, limit in SIZES.items():
        copy = image.copy()
        copy.thumbnail((limit, limit), Image.Resampling.LANCZOS)
        copy.save(file_path(data_dir, photo_id, size), "JPEG", quality=82, optimize=True, progressive=True)
        if size == "full":
            width, height = copy.size
    return width, height


def exists(conn: sqlite3.Connection, photo_id: str) -> bool:
    return conn.execute("SELECT 1 FROM photos WHERE id = ?", (photo_id,)).fetchone() is not None


def collect_garbage(conn: sqlite3.Connection, data_dir: Path, now: datetime | None = None) -> list[str]:
    """Supprime les photos qu'aucune recette, étape ni produit du stock n'utilise, passé le délai."""
    limit = ((now or datetime.now(timezone.utc)) - ORPHAN_DELAY).strftime("%Y-%m-%dT%H:%M:%SZ")
    orphans = [
        row[0]
        for row in conn.execute(
            "SELECT id FROM photos p WHERE created_at < ?"
            " AND NOT EXISTS (SELECT 1 FROM recipes r WHERE r.photo_id = p.id)"
            " AND NOT EXISTS (SELECT 1 FROM recipe_steps s WHERE s.photo_id = p.id)"
            " AND NOT EXISTS (SELECT 1 FROM stock_products sp WHERE sp.photo_id = p.id)"
            " AND NOT EXISTS (SELECT 1 FROM cellar_items ci WHERE ci.photo_id = p.id)",
            (limit,),
        )
    ]
    for photo_id in orphans:
        conn.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
        for size in SIZES:
            file_path(data_dir, photo_id, size).unlink(missing_ok=True)
    return orphans
