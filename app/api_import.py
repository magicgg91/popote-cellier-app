"""API de l'import de recettes : par lien (schema.org) ou par texte collé.

L'import ne crée rien : il renvoie un brouillon que la personne relit, corrige
puis enregistre par la route de création habituelle. Seule la photo de la page
est téléchargée tout de suite ; si la recette n'est pas enregistrée, elle
disparaît avec les photos orphelines.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import Field

from . import importer, photos, provenance
from .api_recipes import Strict
from .auth import current_user_id, module_user
from .db import get_db
from .units import fold

router = APIRouter(prefix="/api/import", dependencies=[Depends(module_user("recipes"))])


class UrlIn(Strict):
    url: str = Field(min_length=1, max_length=2000)


class TextIn(Strict):
    text: str = Field(min_length=1, max_length=50_000)


def _same_source(conn, source: str) -> dict | None:
    """Recette déjà importée depuis la même page (à la barre finale près)."""
    bare = source.rstrip("/")
    row = conn.execute(
        "SELECT id, title FROM recipes WHERE source IN (?, ?) ORDER BY id LIMIT 1", (bare, bare + "/")
    ).fetchone()
    return dict(row) if row else None


def _same_title(conn, title: str) -> dict | None:
    if not title:
        return None
    row = conn.execute("SELECT id, title FROM recipes WHERE fold(title) = ? ORDER BY id LIMIT 1", (fold(title),)).fetchone()
    return dict(row) if row else None


def _attach_photo(conn, request: Request, draft: dict, user_id: int) -> None:
    """Télécharge la photo de la page ; en cas d'échec, la recette reste sans photo."""
    draft["photo_id"] = None
    if not draft.get("image_url"):
        return
    try:
        url = importer.check_url(draft["image_url"])
        _, _, content = importer.fetch(url, photos.MAX_BYTES, accept="image/avif,image/webp,image/*;q=0.8")
        draft["photo_id"] = photos.store(conn, request.app.state.settings.data_dir, content, user_id)["id"]
        draft["provenance"]["photo"] = {"method": "page", "confidence": "high"}
    except (importer.ImportFailed, photos.InvalidImage):
        draft["warnings"].append("photo")


def _failed(error: importer.ImportFailed) -> HTTPException:
    return HTTPException(status_code=422, detail={"code": error.code, "message": str(error)})


# Routes synchrones : FastAPI les exécute à part, la lecture d'une page ne bloque pas le serveur.
@router.post("/url")
def import_url(body: UrlIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    try:
        draft = importer.from_url(body.url)
    except importer.ImportFailed as error:
        raise _failed(error) from error
    _attach_photo(conn, request, draft, user_id)
    draft["provenance_source"] = draft["source"]
    draft["duplicate"] = _same_source(conn, draft["source"])
    return draft


@router.post("/text")
def import_text(body: TextIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    try:
        draft = importer.from_text(body.text)
    except importer.ImportFailed as error:
        raise _failed(error) from error
    draft["photo_id"] = None
    draft["provenance_source"] = provenance.PASTED
    draft["duplicate"] = _same_title(conn, draft["title"])
    return draft


@router.get("/recent")
def recent(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return {"items": provenance.recent_imports(conn)}
