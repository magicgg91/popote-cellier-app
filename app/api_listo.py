"""API de la liaison avec Listo (par compte) et retour de l'autorisation (/listo/retour)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

from . import listo
from .auth import current_user_id, refuse
from .db import get_db
from .listo import ListoError

router = APIRouter()
RETURN_PATH = "/listo/retour"
SESSION_STATE = "listo_state"


class UrlIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(max_length=300)


class NamesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    names: list[str] = Field(default_factory=list, max_length=listo.MAX_ITEMS)


class ItemIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=500)
    quantity: str = Field(default="", max_length=200)
    list_id: str = Field(max_length=100)
    # Nom du produit avant modification : sert à retenir sa liste.
    key: str = Field(default="", max_length=500)


class SendIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[ItemIn] = Field(max_length=listo.MAX_ITEMS)
    # Listo ne répond pas : garder l'envoi, qui repartira tout seul.
    queue: bool = False


class QueuedItemIn(ItemIn):
    # Vide : la liste habituelle du produit, choisie au nouvel essai.
    list_id: str = Field(default="", max_length=100)


class QueueIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[QueuedItemIn] = Field(max_length=listo.MAX_ITEMS)


def _run(action):
    try:
        return action()
    except ListoError as error:
        if error.message is None:
            refuse(error.code, error.status)
        # Le message de Listo est une donnée saisie par des personnes : l'interface l'affiche en texte.
        raise HTTPException(status_code=error.status, detail={"code": error.code, "message": error.message}) from error


def redirect_uri(request: Request) -> str:
    settings = request.app.state.settings
    base = settings.public_url or str(request.base_url).rstrip("/")
    return f"{base}{RETURN_PATH}"


@router.get("/api/listo")
def get_state(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return listo.state(conn, user_id)


@router.put("/api/listo/url")
def set_url(body: UrlIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: listo.set_url(conn, request.app.state.sealer, user_id, body.url))


@router.post("/api/listo/connect")
def connect(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    url, state = _run(lambda: listo.start(conn, request.app.state.sealer, user_id, redirect_uri(request)))
    request.session[SESSION_STATE] = state
    return {"authorize_url": url}


@router.post("/api/listo/disconnect")
def disconnect(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return listo.disconnect(conn, request.app.state.sealer, user_id)


@router.post("/api/listo/lists")
def get_lists(body: NamesIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: listo.lists(conn, request.app.state.sealer, user_id, [name[:500] for name in body.names]))


@router.get("/api/listo/shopping-lists")
def get_shopping_lists(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: listo.shopping_lists(conn, request.app.state.sealer, user_id))


@router.get("/api/listo/tile")
def get_tile(request: Request, list_id: str = Query("", alias="list", max_length=40), user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return _run(lambda: listo.tile(conn, request.app.state.sealer, user_id, list_id))


@router.post("/api/listo/send")
def send(body: SendIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    def action() -> dict:
        items = listo.clean_items([item.model_dump() for item in body.items])
        try:
            result = listo.send(conn, request.app.state.sealer, user_id, items)
        except ListoError as error:
            if body.queue and error.code in listo.OUTBOX_ERRORS:
                return {"results": [], "queued": listo.enqueue(conn, user_id, items)}
            raise
        waiting = [item for item, r in zip(items, result["results"], strict=False) if r["status"] == "error" and r.get("code") in listo.OUTBOX_ERRORS]
        if body.queue and waiting:
            result["queued"] = listo.enqueue(conn, user_id, waiting)
        return result

    return _run(action)


@router.get("/api/listo/queue")
def get_queue(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return listo.outbox(conn, user_id)


@router.post("/api/listo/queue")
def add_to_queue(body: QueueIn, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Listo ne répondait pas à l'ouverture de la fenêtre d'envoi : l'envoi est gardé tel quel."""
    def action() -> dict:
        if listo.state(conn, user_id)["status"] != "connected":
            raise ListoError("not_connected", 409)
        return listo.enqueue(conn, user_id, [item.model_dump() for item in body.items])

    return _run(action)


@router.post("/api/listo/queue/retry")
def retry_queue(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return listo.retry(conn, request.app.state.sealer, user_id)


@router.delete("/api/listo/queue/{outbox_id}")
def cancel_queued(outbox_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    if not listo.cancel(conn, user_id, outbox_id):
        refuse("not_found", 404)
    return listo.outbox(conn, user_id)


@router.get(RETURN_PATH, include_in_schema=False)
def come_back(request: Request, conn=Depends(get_db)) -> RedirectResponse:
    """Retour de Listo après « Autoriser » ou « Refuser », puis écran des réglages."""
    try:
        session_user = current_user_id(request, conn)
    except HTTPException:
        session_user = None
    session_state = request.session.get(SESSION_STATE)
    result = listo.finish(conn, request.app.state.sealer, session_user, session_state, dict(request.query_params))
    if result == "elsewhere":
        # Fenêtre à part, sans la session de Popote : la connexion se termine dans Popote.
        return RedirectResponse("/#/listo-fin", status_code=303)
    request.session.pop(SESSION_STATE, None)
    return RedirectResponse(f"/#/reglages/connexions?listo&retour={result}", status_code=303)


@router.post("/api/listo/resume")
def resume(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Termine la connexion quand Listo a répondu dans une autre fenêtre (application installée sur iPhone)."""
    result = listo.resume(conn, request.app.state.sealer, user_id, request.session.get(SESSION_STATE))
    if result not in ("waiting", "none"):
        request.session.pop(SESSION_STATE, None)
    return {"result": result}
