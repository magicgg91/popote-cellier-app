"""Connexion : OpenID Connect (OIDC), ou utilisateur de
développement quand aucun fournisseur n'est configuré.
"""

from __future__ import annotations

import logging

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response

from . import users
from .config import Settings
from .db import connect, get_db

log = logging.getLogger("popote.auth")
SESSION_KEY = "uid"


def build_oauth(settings: Settings) -> OAuth | None:
    if settings.auth_mode != "oidc":
        return None
    oauth = OAuth()
    oauth.register(
        name="oidc",
        server_metadata_url=f"{settings.oidc_issuer}/.well-known/openid-configuration",
        client_id=settings.oidc_client_id,
        client_secret=settings.oidc_client_secret,
        # PKCE S256 ; secret du client envoyé en HTTP Basic (client_secret_basic).
        client_kwargs={
            "scope": settings.oidc_scopes,
            "code_challenge_method": "S256",
            "token_endpoint_auth_method": "client_secret_basic",
        },
    )
    return oauth


def identity_from_claims(claims: dict) -> users.Identity:
    groups = claims.get("groups") or []
    if isinstance(groups, str):
        groups = [groups]
    return users.Identity(
        subject=str(claims["sub"]),
        username=claims.get("preferred_username", "") or "",
        display_name=claims.get("name", "") or "",
        email=claims.get("email", "") or "",
        groups=tuple(str(g) for g in groups),
    )


def current_user_id(request: Request, conn=Depends(get_db)) -> int:
    """Dépendance FastAPI : l'id de la personne connectée, sinon 401."""
    user_id = request.session.get(SESSION_KEY)
    if not isinstance(user_id, int) or not users.exists(conn, user_id):
        request.session.pop(SESSION_KEY, None)
        raise HTTPException(status_code=401, detail="Connexion requise")
    return user_id


def router(settings: Settings, oauth: OAuth | None) -> APIRouter:
    r = APIRouter(prefix="/auth")

    def open_session(request: Request, identity: users.Identity) -> RedirectResponse:
        conn = connect(settings.db_path)
        try:
            user_id = users.login(conn, identity, settings.oidc_admin_group)
        finally:
            conn.close()
        request.session.clear()
        request.session[SESSION_KEY] = user_id
        return RedirectResponse("/", status_code=303)

    @r.get("/login")
    async def login(request: Request):
        if settings.auth_mode == "dev":
            name = settings.auth_dev_user
            groups = (settings.oidc_admin_group,) if settings.oidc_admin_group else ()
            return open_session(request, users.Identity(subject=f"dev:{name}", username=name, display_name=name, groups=groups))
        if oauth is None:
            return PlainTextResponse(
                "Connexion impossible : aucun fournisseur d'identité n'est configuré (OIDC_ISSUER).", status_code=503
            )
        return await oauth.oidc.authorize_redirect(request, f"{settings.app_url}/auth/callback")

    @r.get("/callback")
    async def callback(request: Request):
        if oauth is None:
            raise HTTPException(status_code=404)
        try:
            token = await oauth.oidc.authorize_access_token(request)
            claims = dict(token.get("userinfo") or {})
            # Certains fournisseurs ne mettent les groupes que dans userinfo.
            claims.update(await oauth.oidc.userinfo(token=token))
        except OAuthError as error:
            log.warning("Échec de la connexion OIDC : %s", error.error)
            return PlainTextResponse("La connexion a échoué. Réessayez depuis la page d'accueil.", status_code=400)
        identity = identity_from_claims(claims)
        if settings.oidc_allowed_groups and not set(identity.groups) & set(settings.oidc_allowed_groups):
            return PlainTextResponse("Votre compte n'a pas accès à cette application.", status_code=403)
        return open_session(request, identity)

    @r.post("/logout", status_code=204)
    async def logout(request: Request):
        request.session.clear()
        return Response(status_code=204)

    return r
