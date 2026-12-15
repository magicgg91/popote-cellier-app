"""API de l'import de recettes : par lien (schema.org), par texte collé, par photos des pages
ou par un PDF (lus par le service de lecture de la personne, comme les étiquettes de la cave).

L'import ne crée rien : il renvoie un brouillon que la personne relit, corrige
puis enregistre par la route de création habituelle. Seule la photo de la page
est téléchargée tout de suite ; si la recette n'est pas enregistrée, elle
disparaît avec les photos orphelines.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import Field

from . import importer, pdf_reader, photos, provenance, recipe_search, vision
from .api_recipes import Strict
from .auth import current_user_id, module_user
from .db import get_db
from .units import fold

router = APIRouter(prefix="/api/import", dependencies=[Depends(module_user("recipes"))])


class UrlIn(Strict):
    url: str = Field(min_length=1, max_length=2000)


class TextIn(Strict):
    text: str = Field(min_length=1, max_length=50_000)


class PhotosIn(Strict):
    # Photos déjà envoyées (POST /api/photos), dans l'ordre des pages. Elles ne deviennent pas la
    # photo de la recette : non rattachées, elles disparaissent avec les photos orphelines.
    photo_ids: list[str] = Field(min_length=1, max_length=pdf_reader.MAX_PAGES)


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


@router.get("/search")
def search(
    q: str = Query(min_length=1, max_length=200),
    sites: list[str] | None = Query(default=None, max_length=len(recipe_search.SITES)),
    conn=Depends(get_db),
) -> dict:
    """Recettes trouvées sur les sites sources ; rien n'est lu au-delà de la page de résultats.
    Une recette déjà importée depuis la même page porte son numéro (`recipe_id`)."""
    try:
        found = recipe_search.search(q, sites)
    except recipe_search.SearchError as error:
        raise HTTPException(status_code=error.status, detail={"code": error.code}) from error
    for result in found["results"]:
        same = _same_source(conn, result["url"])
        result["recipe_id"] = same["id"] if same else None
    return found


@router.get("/thumb")
def thumb(url: str = Query(max_length=1000)) -> Response:
    """Miniature d'un résultat, récupérée par le serveur : le navigateur ne contacte pas le site."""
    try:
        content = recipe_search.thumbnail(url)
    except recipe_search.SearchError:
        raise HTTPException(status_code=404) from None
    return Response(content, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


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


def _vision_failed(error: vision.VisionError) -> HTTPException:
    return HTTPException(status_code=error.status, detail={"code": error.code, "message": "", **error.values})


def _from_reading(conn, request: Request, user_id: int, kind: str, images: list[bytes], text: str = "", pages: int = 0) -> dict:
    """Recette lue par le service de lecture de la personne, sur des images ou un texte."""
    state = request.app.state
    try:
        found = vision.read_recipe(conn, state.settings, state.sealer, user_id, images, text)
        draft = importer.from_reading(found["answer"], {
            "kind": kind, "pages": pages or len(images), "reader": found["reader"], "service": found["service"], "fallback": found["fallback"],
        })
    except vision.VisionError as error:
        raise _vision_failed(error) from error
    except importer.ImportFailed as error:
        raise _failed(error) from error
    draft["photo_id"] = None
    draft["provenance_source"] = kind
    draft["duplicate"] = _same_title(conn, draft["title"])
    return draft


@router.get("/reading")
def reading(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Qui lira les photos ou le PDF : le modèle de la maison, le service de la personne, ou personne."""
    state = request.app.state
    status = vision.status(conn, state.settings, state.sealer, user_id)
    return {
        **vision.available(conn, state.settings, state.sealer, user_id),
        "mode": status["mode"], "house": status["house"]["configured"],
        "service_short": status["service_short"], "used": status["used"], "limit": status["limit"],
        "max_pages": pdf_reader.MAX_PAGES,
    }


@router.post("/photos")
def import_photos(body: PhotosIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    images = []
    for photo_id in body.photo_ids:
        path = photos.file_path(request.app.state.settings.data_dir, photo_id, "full")
        if not photos.exists(conn, photo_id) or not path.exists():
            raise HTTPException(status_code=422, detail={"code": "photo_invalid", "message": ""})
        images.append(path.read_bytes())
    return _from_reading(conn, request, user_id, provenance.PHOTO, images)


@router.post("/pdf")
async def import_pdf(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """PDF envoyé tel quel (application/pdf), lu en mémoire et jamais gardé. Un PDF « texte » est
    lu par le service de lecture s'il y en a un, sinon comme un texte collé ; un PDF scanné, par
    ses images de pages."""
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/pdf":
        raise HTTPException(status_code=415, detail={"code": "pdf_invalid", "message": ""})
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > pdf_reader.MAX_BYTES:
        raise HTTPException(status_code=413, detail={"code": "pdf_too_big", "message": ""})
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > pdf_reader.MAX_BYTES:
            raise HTTPException(status_code=413, detail={"code": "pdf_too_big", "message": ""})
    return await run_in_threadpool(_pdf_draft, conn, request, user_id, bytes(content))


def _pdf_draft(conn, request: Request, user_id: int, content: bytes) -> dict:
    try:
        found = pdf_reader.read(content)
    except pdf_reader.PdfError as error:
        raise HTTPException(status_code=422, detail={"code": error.code, "message": ""}) from error
    state = request.app.state
    if found["text"] and not vision.available(conn, state.settings, state.sealer, user_id)["available"]:
        # Pas de service de lecture : le texte est lu comme un texte collé.
        try:
            draft = importer.from_text(found["text"])
        except importer.ImportFailed as error:
            raise _failed(error) from error
        draft["origin"] = {"kind": provenance.PDF, "pages": found["read"], "reader": "", "service": "", "fallback": False}
        draft["photo_id"] = None
        draft["provenance_source"] = provenance.PDF
        draft["duplicate"] = _same_title(conn, draft["title"])
    else:
        draft = _from_reading(conn, request, user_id, provenance.PDF, found["images"], found["text"], found["read"])
    if found["pages"] > found["read"]:
        draft["warnings"].append("pages_cut")
    return draft


@router.get("/recent")
def recent(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return {"items": provenance.recent_imports(conn)}
