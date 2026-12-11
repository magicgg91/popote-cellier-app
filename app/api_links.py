"""Liens publics : API du compte (/api/links), réglage de l'administrateur et pages publiques (/p/<jeton>)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from . import photos, public_links, public_page, users
from .api_admin import admin_id
from .auth import client_ip, current_user_id, refuse
from .db import get_db
from .limiter import Throttle
from .public_links import LinkError

router = APIRouter(prefix="/api/links")
admin_router = APIRouter(prefix="/api/admin/public-links")
public_router = APIRouter(prefix="/p")

# En-têtes des pages publiques : pas d'indexation, pas d'adresse d'origine transmise, aucun script.
PUBLIC_HEADERS = {
    "X-Robots-Tag": "noindex, nofollow",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}
# Robots des messageries qui lisent la page pour l'aperçu : ils ne comptent pas comme une ouverture.
PREVIEW_BOTS = ("bot", "facebookexternalhit", "whatsapp", "telegram", "slack", "discord", "skype", "preview", "embedly")


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["recipe", "bottle"]
    object_id: int = Field(ge=1)


class Switch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool


def _base(request: Request) -> str:
    return request.app.state.settings.public_url or str(request.base_url).rstrip("/")


def _with_url(request: Request, link: dict | None) -> dict | None:
    if link is None:
        return None
    return {**link, "url": f"{_base(request)}/p/{link['token']}"}


def _fail(error: LinkError):
    refuse(error.code, error.status)


@router.get("")
def my_links(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return {"enabled": public_links.enabled(conn), "links": [_with_url(request, link) for link in public_links.mine(conn, user_id)]}


@router.get("/find")
def find_link(
    request: Request, kind: Literal["recipe", "bottle"], object_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)
) -> dict:
    try:
        link = public_links.find(conn, user_id, kind, object_id)
    except LinkError as error:
        _fail(error)
    return {"enabled": public_links.enabled(conn), "link": _with_url(request, link)}


@router.post("")
def create_link(body: LinkIn, request: Request, response: Response, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    try:
        link, created = public_links.create(conn, user_id, body.kind, body.object_id)
    except LinkError as error:
        _fail(error)
    response.status_code = 201 if created else 200
    return _with_url(request, link)


@router.delete("/{link_id}", status_code=204)
def delete_link(link_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> Response:
    try:
        public_links.remove(conn, user_id, link_id)
    except LinkError as error:
        _fail(error)
    return Response(status_code=204)


@admin_router.get("")
def links_setting(user_id: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    count = conn.execute("SELECT COUNT(*) FROM public_links").fetchone()[0]
    return {"enabled": public_links.enabled(conn), "count": count}


@admin_router.put("")
def change_links_setting(body: Switch, user_id: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    public_links.set_enabled(conn, body.enabled)
    return links_setting(user_id, conn)


# --- Pages publiques : aucune session lue, aucun cookie posé.


def _throttled(request: Request) -> bool:
    throttle: Throttle = request.app.state.public_throttle
    return not throttle.allow(client_ip(request))


def _texts(conn, row, request: Request) -> public_page.Texts:
    return public_page.Texts(users.language(conn, row["created_by"], request.headers.get("accept-language", "")))


def _gone(request: Request, conn, status: int = 404) -> HTMLResponse:
    language = users.language(conn, 0, request.headers.get("accept-language", ""))
    return HTMLResponse(public_page.gone(public_page.Texts(language)), status_code=status, headers={**PUBLIC_HEADERS, "Cache-Control": "no-store"})


@public_router.get("/{token}", response_class=HTMLResponse, include_in_schema=False)
def public_page_view(token: str, request: Request, portions: str | None = None, conn=Depends(get_db)) -> HTMLResponse:
    if _throttled(request):
        return _gone(request, conn, 429)
    row = public_links.resolve(conn, token)
    if row is None:
        return _gone(request, conn)
    t = _texts(conn, row, request)
    url = f"{_base(request)}/p/{token}"
    agent = request.headers.get("user-agent", "").lower()
    if portions is None and not any(bot in agent for bot in PREVIEW_BOTS):
        public_links.count_open(conn, row["id"])
    if row["kind"] == "recipe":
        view = public_links.recipe_view(conn, row["object_id"])
        photo = f"/p/{token}/photo" if view["photo_id"] else None
        html = public_page.recipe(t, view, public_links.portions(portions, view["servings"]), url, photo, photo and _base(request) + photo)
    else:
        view = public_links.bottle_view(conn, row["object_id"])
        photo = f"/p/{token}/photo" if view["photo_id"] else None
        html = public_page.bottle(t, view, url, photo, photo and _base(request) + photo)
    return HTMLResponse(html, headers={**PUBLIC_HEADERS, "Cache-Control": "no-store"})


@public_router.get("/{token}/photo", include_in_schema=False)
def public_photo(token: str, request: Request, conn=Depends(get_db)) -> Response:
    if _throttled(request):
        return Response(status_code=429, headers=PUBLIC_HEADERS)
    row = public_links.resolve(conn, token)
    photo_id = public_links.photo_of(conn, row) if row else None
    path = photos.file_path(request.app.state.settings.data_dir, photo_id, "full") if photo_id else None
    if path is None or not path.exists():
        return Response(status_code=404, headers=PUBLIC_HEADERS)
    return FileResponse(path, media_type="image/jpeg", headers={**PUBLIC_HEADERS, "Cache-Control": "private, max-age=300"})
