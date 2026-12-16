"""Liens publics : API du compte (/api/links), réglage de l'administrateur et pages publiques (/p/<jeton>).

L'invitation à un repas partagé est la seule page publique où l'on écrit : un formulaire
sans script, et un cookie limité à l'adresse de l'invitation qui retient le lien personnel
de la réponse (aucun cookie de compte).
"""

from __future__ import annotations

import logging
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from . import meals, photos, public_links, public_page, translation, users
from .api_admin import admin_id
from .auth import client_ip, current_user_id, refuse
from .db import get_db
from .limiter import Throttle
from .meals import MealError
from .public_links import LinkError

log = logging.getLogger("popote.links")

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
# Invitation à un repas : un formulaire envoyé à la même adresse, et un petit script (« Mon lien »).
MEAL_HEADERS = {
    **PUBLIC_HEADERS,
    "Content-Security-Policy": "default-src 'none'; style-src 'self'; img-src 'self'; script-src 'self'; connect-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
    # Avec « no-referrer », le navigateur poste le formulaire avec « Origin: null », refusé par le
    # contrôle d'origine. « same-origin » ne donne toujours l'adresse à aucun autre site.
    "Referrer-Policy": "same-origin",
}
# Délai conseillé au visiteur qui a dépassé le débit des pages publiques (fenêtre de Throttle).
BUSY_RETRY_SECONDS = 60
INVITE_COOKIE = "popote_invite"
INVITE_COOKIE_DAYS = 60
FORM_MAX_BYTES = 4096
# Robots des messageries qui lisent la page pour l'aperçu : ils ne comptent pas comme une ouverture.
PREVIEW_BOTS = ("bot", "facebookexternalhit", "whatsapp", "telegram", "slack", "discord", "skype", "preview", "embedly")


class LinkIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["recipe", "bottle", "meal"]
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
    request: Request, kind: Literal["recipe", "bottle", "meal"], object_id: int, user_id: int = Depends(current_user_id), conn=Depends(get_db)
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
    if created:
        _check_public_url(request)
    return _with_url(request, link)


def _check_public_url(request: Request) -> None:
    """Le lien est bâti sur POPOTE_PUBLIC_URL : une autre adresse que celle du site le rend introuvable."""
    public = request.app.state.settings.public_url
    used = request.headers.get("host", "")
    if public and used and urlsplit(public).netloc.lower() != used.lower():
        log.warning("lien public créé sur %s, mais POPOTE_PUBLIC_URL désigne %s : vérifiez cette adresse", used, urlsplit(public).netloc)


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
    """Langue du visiteur (son navigateur) s'il en demande une que l'appli connaît, sinon celle
    de la personne qui partage."""
    header = request.headers.get("accept-language", "")
    asked = any(part.strip().lower().split(";")[0].split("-")[0] in ("fr", "en") for part in header.split(",")[:20])
    return public_page.Texts(users.language(conn, 0, header) if asked else users.language(conn, row["created_by"], ""))


def _visitor_texts(request: Request, conn) -> public_page.Texts:
    return public_page.Texts(users.language(conn, 0, request.headers.get("accept-language", "")))


def _gone(request: Request, conn, status: int = 404) -> HTMLResponse:
    return HTMLResponse(public_page.gone(_visitor_texts(request, conn)), status_code=status, headers={**PUBLIC_HEADERS, "Cache-Control": "no-store"})


def _busy(request: Request, conn) -> HTMLResponse:
    """Trop de visites depuis la même adresse : une page à part, pas « lien plus actif »."""
    headers = {**PUBLIC_HEADERS, "Cache-Control": "no-store", "Retry-After": str(BUSY_RETRY_SECONDS)}
    return HTMLResponse(public_page.busy(_visitor_texts(request, conn)), status_code=429, headers=headers)


@public_router.get("/{token}", response_class=HTMLResponse, include_in_schema=False)
def public_page_view(token: str, request: Request, portions: str | None = None, conn=Depends(get_db)) -> HTMLResponse:
    if _throttled(request):
        return _busy(request, conn)
    meals.archive_due(conn)
    row = public_links.resolve(conn, token)
    if row is None:
        return _gone(request, conn)
    t = _texts(conn, row, request)
    if row["kind"] == "meal":
        return _meal_page(request, conn, row, t, token)
    url = f"{_base(request)}/p/{token}"
    agent = request.headers.get("user-agent", "").lower()
    if portions is None and not any(bot in agent for bot in PREVIEW_BOTS):
        public_links.count_open(conn, row["id"])
    if row["kind"] == "recipe":
        view = translation.public_recipe(conn, row["object_id"], public_links.recipe_view(conn, row["object_id"]), t.language)
        photo = f"/p/{token}/photo" if view["photo_id"] else None
        html = public_page.recipe(t, view, public_links.portions(portions, view["servings"]), url, photo, photo and _base(request) + photo)
    else:
        view = translation.public_bottle(conn, row["object_id"], public_links.bottle_view(conn, row["object_id"]), t.language)
        photo = f"/p/{token}/photo" if view["photo_id"] else None
        html = public_page.bottle(t, view, url, photo, photo and _base(request) + photo)
    return HTMLResponse(html, headers={**PUBLIC_HEADERS, "Cache-Control": "no-store"})


@public_router.get("/{token}/photo", include_in_schema=False)
def public_photo(token: str, request: Request, conn=Depends(get_db)) -> Response:
    if _throttled(request):
        return Response(status_code=429, headers={**PUBLIC_HEADERS, "Retry-After": str(BUSY_RETRY_SECONDS)})
    row = public_links.resolve(conn, token)
    photo_id = public_links.photo_of(conn, row) if row else None
    path = photos.file_path(request.app.state.settings.data_dir, photo_id, "full") if photo_id else None
    if path is None or not path.exists():
        return Response(status_code=404, headers=PUBLIC_HEADERS)
    return FileResponse(path, media_type="image/jpeg", headers={**PUBLIC_HEADERS, "Cache-Control": "private, max-age=300"})


# --- Invitation à un repas partagé


def _personal_url(request: Request, token: str, response_token: str) -> str:
    return f"{_base(request)}/p/{token}/r/{response_token}"


def _remember(request: Request, response: Response, token: str, response_token: str) -> None:
    response.set_cookie(
        INVITE_COOKIE, response_token, max_age=INVITE_COOKIE_DAYS * 86400, path=f"/p/{token}",
        httponly=True, samesite="lax", secure=request.app.state.settings.secure_cookies,
    )


def _forget(request: Request, response: Response, token: str) -> None:
    response.delete_cookie(INVITE_COOKIE, path=f"/p/{token}", httponly=True, samesite="lax", secure=request.app.state.settings.secure_cookies)


def _meal_page(request: Request, conn, row, t, token: str) -> HTMLResponse:
    """Invitation : le formulaire, ou la réponse que ce téléphone a déjà envoyée."""
    meal = meals.open_meal(conn, row["object_id"])
    agent = request.headers.get("user-agent", "").lower()
    if not any(bot in agent for bot in PREVIEW_BOTS):
        public_links.count_open(conn, row["id"])
    mine = meals.response_by_token(conn, meal["id"], request.cookies.get(INVITE_COOKIE, ""))
    view = meals.public_view(conn, meal, mine["id"] if mine is not None else None)
    if mine is not None:
        html = public_page.meal_mine(t, view, mine, _personal_url(request, token, mine["token"]), editing=False)
    else:
        html = public_page.meal_invite(t, view, f"{_base(request)}/p/{token}")
    return HTMLResponse(html, headers=MEAL_HEADERS)


async def _form(request: Request) -> dict | None:
    body = await request.body()
    if len(body) > FORM_MAX_BYTES:
        return None
    fields = parse_qs(body.decode("utf-8", errors="replace"), keep_blank_values=True, max_num_fields=10)
    return {key: values[0] for key, values in fields.items()}


def _meal_link(request: Request, conn, token: str):
    """(lien, repas, textes) d'une invitation active, ou None."""
    meals.archive_due(conn)
    row = public_links.resolve(conn, token)
    if row is None or row["kind"] != "meal":
        return None
    meal = meals.open_meal(conn, row["object_id"])
    return (row, meal, _texts(conn, row, request)) if meal is not None else None


def _error(t, error: MealError) -> str:
    return t(f"public.meal.error.{error.code}")


@public_router.post("/{token}", response_class=HTMLResponse, include_in_schema=False)
async def answer_invitation(token: str, request: Request, conn=Depends(get_db)) -> Response:
    """Nouvelle réponse sans compte : enregistrée, puis la page personnelle."""
    if _throttled(request):
        return _busy(request, conn)
    found = _meal_link(request, conn, token)
    if found is None:
        return _gone(request, conn)
    row, meal, t = found
    values = await _form(request)
    if values is None:
        return _gone(request, conn, 413)
    try:
        response_token = meals.add_public_response(conn, meal, values)
    except MealError as error:
        view = meals.public_view(conn, meal)
        html = public_page.meal_invite(t, view, f"{_base(request)}/p/{token}", values, _error(t, error))
        return HTMLResponse(html, status_code=422, headers=MEAL_HEADERS)
    redirect = RedirectResponse(f"/p/{token}/r/{response_token}", status_code=303, headers=MEAL_HEADERS)
    _remember(request, redirect, token, response_token)
    return redirect


@public_router.get("/{token}/r/{response_token}", response_class=HTMLResponse, include_in_schema=False)
def my_answer(token: str, response_token: str, request: Request, modifier: str | None = None,
              apport: str | None = Query(default=None, max_length=12), conn=Depends(get_db)) -> Response:
    """Lien personnel : la réponse et ses apports, à changer depuis n'importe quel appareil."""
    if _throttled(request):
        return _busy(request, conn)
    found = _meal_link(request, conn, token)
    mine = found and meals.response_by_token(conn, found[1]["id"], response_token)
    if not mine:
        return _gone(request, conn)
    row, meal, t = found
    view = meals.public_view(conn, meal, mine["id"])
    editing = modifier is not None and not view["cancelled"]
    contribution = meals.public_contribution(conn, mine, apport) if apport else None
    html = public_page.meal_mine(t, view, mine, _personal_url(request, token, response_token), editing=editing, contribution=contribution)
    page = HTMLResponse(html, headers=MEAL_HEADERS)
    _remember(request, page, token, response_token)
    return page


@public_router.post("/{token}/r/{response_token}", response_class=HTMLResponse, include_in_schema=False)
async def change_answer(token: str, response_token: str, request: Request, conn=Depends(get_db)) -> Response:
    """Changer sa réponse, ou la retirer."""
    if _throttled(request):
        return _busy(request, conn)
    found = _meal_link(request, conn, token)
    mine = found and meals.response_by_token(conn, found[1]["id"], response_token)
    if not mine:
        return _gone(request, conn)
    row, meal, t = found
    values = await _form(request)
    if values is None:
        return _gone(request, conn, 413)
    action = values.get("action")
    if action in ("contribution_add", "contribution_save", "contribution_delete"):
        return _bring(request, conn, token, response_token, meal, mine, t, action, values)
    if action == "delete":
        meals.delete_public_response(conn, mine["id"])
        redirect = RedirectResponse(f"/p/{token}", status_code=303, headers=MEAL_HEADERS)
        _forget(request, redirect, token)
        return redirect
    try:
        if meal["cancelled_at"]:
            raise MealError("meal_cancelled", 409)
        meals.update_public_response(conn, mine["id"], values)
    except MealError as error:
        view = meals.public_view(conn, meal, mine["id"])
        html = public_page.meal_mine(t, view, mine, _personal_url(request, token, response_token), editing=True, values=values, error=_error(t, error))
        return HTMLResponse(html, status_code=422, headers=MEAL_HEADERS)
    return RedirectResponse(f"/p/{token}/r/{response_token}", status_code=303, headers=MEAL_HEADERS)


def _bring(request: Request, conn, token: str, response_token: str, meal, mine, t, action: str, values: dict) -> Response:
    """Ajouter, changer ou retirer un de ses apports, par le lien personnel."""
    back = RedirectResponse(f"/p/{token}/r/{response_token}#apport", status_code=303, headers=MEAL_HEADERS)
    if action == "contribution_delete":
        meals.delete_public_contribution(conn, mine, values.get("id"))
        return back
    try:
        if action == "contribution_save":
            meals.update_public_contribution(conn, meal, mine, values.get("id"), values)
        else:
            meals.add_public_contribution(conn, meal, mine, values)
    except MealError as error:
        view = meals.public_view(conn, meal, mine["id"])
        contribution = meals.public_contribution(conn, mine, values.get("id")) if action == "contribution_save" else None
        html = public_page.meal_mine(
            t, view, mine, _personal_url(request, token, response_token), editing=False,
            contribution=contribution, bring=values, bring_error=_error(t, error),
        )
        return HTMLResponse(html, status_code=422, headers=MEAL_HEADERS)
    return back
