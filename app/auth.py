"""Connexion : identifiant et mot de passe, fournisseur OpenID Connect (OIDC)
facultatif, double authentification facultative ; utilisateur de développement.

La session (cookie signé) garde le compte, la méthode de connexion et
l'« époque » du compte : un changement sensible (mot de passe, compte
désactivé, liaison OIDC retirée) l'augmente et ferme les sessions plus
anciennes. Une session par mot de passe tombe aussi quand la connexion par
mot de passe est retirée (POPOTE_LOCAL_LOGIN=off ou compte « OIDC seulement »).
"""

from __future__ import annotations

import logging
import time

from authlib.integrations.starlette_client import OAuth, OAuthError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from . import accounts, keys, twofactor, users
from .accounts import AccountError
from .config import Settings
from .db import connect, get_db

log = logging.getLogger("popote.auth")
PENDING_SECONDS = 5 * 60


class OidcClient:
    """Client OIDC construit à la demande, avec le secret rangé en base (reconstruit s'il change)."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self._secret = ""
        self._oauth: OAuth | None = None

    def get(self, conn, sealer) -> OAuth | None:
        if not self.settings.oidc:
            return None
        secret = keys.oidc_secret(conn, sealer)
        if not secret:
            return None
        if self._oauth is None or secret != self._secret:
            oauth = OAuth()
            oauth.register(
                name="oidc",
                server_metadata_url=f"{self.settings.oidc_issuer}/.well-known/openid-configuration",
                client_id=self.settings.oidc_client_id,
                client_secret=secret,
                # PKCE S256 ; secret du client envoyé en HTTP Basic (client_secret_basic).
                client_kwargs={
                    "scope": "openid profile",
                    "code_challenge_method": "S256",
                    "token_endpoint_auth_method": "client_secret_basic",
                },
            )
            self._oauth, self._secret = oauth, secret
        return self._oauth


def refuse(code: str, status: int = 400, **values):
    """Refus expliqué par un code, avec ses précisions éventuelles (nom d'un modèle, délai…)."""
    raise HTTPException(status_code=status, detail={"code": code, **values})


def method_allowed(settings: Settings, row, method: str) -> bool:
    if method == "password":
        return settings.local_login and not row["oidc_only"]
    if method == "oidc":
        return settings.oidc
    if method == "dev":
        return settings.dev
    return False


def current_user_id(request: Request, conn=Depends(get_db)) -> int:
    """Dépendance FastAPI : l'id de la personne connectée, sinon 401."""
    session = request.session
    user_id = session.get("uid")
    row = accounts.get(conn, user_id) if isinstance(user_id, int) else None
    if (
        row is None
        or not row["active"]
        or session.get("epoch") != row["auth_epoch"]
        or not method_allowed(request.app.state.settings, row, session.get("method", ""))
    ):
        session.pop("uid", None)
        raise HTTPException(status_code=401, detail="Connexion requise")
    return user_id


def module_user(module: str):
    """Dépendance FastAPI : la personne connectée, si l'admin lui autorise ce module (sinon 403)."""

    def check(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> int:
        if not users.module_allowed(conn, user_id, module):
            refuse("module_forbidden", 403)
        return user_id

    return check


def open_session(request: Request, conn, user_id: int, method: str) -> None:
    row = accounts.get(conn, user_id)
    request.session.clear()
    # « at » : heure de la connexion (l'accord donné à un assistant IA peut demander une connexion récente).
    request.session.update({"uid": user_id, "method": method, "epoch": row["auth_epoch"], "at": int(time.time())})
    accounts.touch_login(conn, user_id)


def set_pending(request: Request, user_id: int, step: str, method: str) -> None:
    request.session.clear()
    request.session["pending"] = {"uid": user_id, "step": step, "method": method, "exp": int(time.time()) + PENDING_SECONDS}


def get_pending(request: Request, step: str) -> dict:
    pending = request.session.get("pending")
    if not isinstance(pending, dict) or pending.get("step") != step or pending.get("exp", 0) < time.time():
        request.session.pop("pending", None)
        refuse("expired", 401)
    return pending


def next_step(request: Request, conn, row, method: str) -> str | None:
    """Après un premier facteur juste : code de double authentification, nouveau
    mot de passe, ou session ouverte (None)."""
    if row["totp_enabled"]:
        set_pending(request, row["id"], "code", method)
        return "code"
    if row["must_change_password"] and method == "password":
        set_pending(request, row["id"], "password", method)
        return "password"
    open_session(request, conn, row["id"], method)
    return None


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


class SetupIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=50)
    name: str = Field(default="", max_length=200)
    password: str = Field(max_length=500)


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=200)
    password: str = Field(max_length=500)


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=40)


class NewPasswordIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(max_length=500)


def router(settings: Settings) -> APIRouter:
    r = APIRouter()
    client = OidcClient(settings)

    def oidc(request: Request, conn) -> OAuth | None:
        return client.get(conn, request.app.state.sealer)

    def limiter(request: Request):
        return request.app.state.limiter

    @r.get("/api/auth/status")
    def status(request: Request, conn=Depends(get_db)) -> dict:
        pending = request.session.get("pending")
        step = pending.get("step") if isinstance(pending, dict) and pending.get("exp", 0) >= time.time() else None
        return {
            "setup": accounts.count(conn) == 0,
            "local_login": settings.local_login,
            "oidc": {"name": settings.oidc_name} if oidc(request, conn) else None,
            "dev": settings.dev,
            "step": step,
        }

    @r.post("/api/auth/setup")
    def setup(body: SetupIn, request: Request, conn=Depends(get_db)) -> dict:
        try:
            user_id = accounts.setup_first_admin(conn, body.username, body.name, body.password)
        except AccountError as error:
            refuse(error.code, error.status)
        log.info("Premier compte admin créé : %s", body.username.strip().lower())
        open_session(request, conn, user_id, "password")
        return {"next": None}

    @r.post("/api/auth/login")
    def login(body: LoginIn, request: Request, conn=Depends(get_db)) -> dict:
        if not settings.local_login:
            refuse("local_login_off", 403)
        username = body.username.strip().lower()
        keys = [f"u:{username}", f"ip:{client_ip(request)}"]
        if limiter(request).blocked(keys):
            refuse("blocked", 429)
        row = accounts.password_login(conn, username, body.password)
        if row is None:
            limiter(request).fail(keys)
            log.info("Échec de connexion pour « %s » depuis %s", username, client_ip(request))
            refuse("credentials")
        limiter(request).reset(keys)
        if row["oidc_only"]:
            refuse("oidc_only", 403)
        if not row["active"]:
            refuse("disabled", 403)
        return {"next": next_step(request, conn, row, "password")}

    @r.post("/api/auth/code")
    def second_factor(body: CodeIn, request: Request, conn=Depends(get_db)) -> dict:
        pending = get_pending(request, "code")
        keys = [f"2fa:{pending['uid']}", f"ip:{client_ip(request)}"]
        if limiter(request).blocked(keys):
            refuse("blocked", 429)
        if not twofactor.check(conn, request.app.state.sealer, pending["uid"], body.code):
            limiter(request).fail(keys)
            refuse("code_invalid")
        limiter(request).reset(keys[:1])
        row = accounts.get(conn, pending["uid"])
        if row["must_change_password"] and pending["method"] == "password":
            set_pending(request, row["id"], "password", "password")
            return {"next": "password"}
        open_session(request, conn, row["id"], pending["method"])
        return {"next": None}

    @r.post("/api/auth/new-password")
    def new_password(body: NewPasswordIn, request: Request, conn=Depends(get_db)) -> dict:
        pending = get_pending(request, "password")
        try:
            accounts.set_password(conn, pending["uid"], body.password)
        except AccountError as error:
            refuse(error.code, error.status)
        open_session(request, conn, pending["uid"], "password")
        return {"next": None}

    @r.get("/auth/login")
    def dev_login(request: Request):
        """Développement : connexion directe de POPOTE_DEV_USER. Sinon, l'écran de connexion."""
        if not settings.dev:
            return RedirectResponse("/#/connexion", status_code=303)
        conn = connect(settings.db_path)
        try:
            open_session(request, conn, accounts.ensure_dev_user(conn, settings.dev_user), "dev")
        finally:
            conn.close()
        return RedirectResponse("/", status_code=303)

    @r.get("/auth/oidc")
    async def oidc_start(request: Request, conn=Depends(get_db)):
        oauth = oidc(request, conn)
        if oauth is None:
            raise HTTPException(status_code=404)
        return await oauth.oidc.authorize_redirect(request, f"{settings.public_url}/auth/callback")

    @r.get("/auth/callback")
    async def oidc_callback(request: Request, conn=Depends(get_db)):
        oauth = oidc(request, conn)
        if oauth is None:
            raise HTTPException(status_code=404)
        back = lambda outcome: RedirectResponse(f"/#/connexion?oidc={outcome}", status_code=303)  # noqa: E731
        try:
            token = await oauth.oidc.authorize_access_token(request)
            claims = dict(token.get("userinfo") or {})
            info = await oauth.oidc.userinfo(token=token)
        except OAuthError as error:
            log.warning("Échec de la connexion OIDC : %s", error.error)
            return back("error")
        amr = claims.get("amr") or []
        claims.update({k: v for k, v in dict(info).items() if k != "sub"})
        sub = str(claims.get("sub") or "")
        if not sub or (info.get("sub") and str(info["sub"]) != sub):
            return back("error")
        conn = connect(settings.db_path)
        try:
            outcome, user_id = accounts.resolve_oidc(
                conn, sub, str(claims.get("preferred_username") or ""), str(claims.get("name") or "")
            )
            if outcome != "ok":
                log.info("Connexion OIDC sans compte ouvert (%s) pour « %s »", outcome, claims.get("preferred_username"))
                return back(outcome)
            row = accounts.get(conn, user_id)
            # Double authentification déjà faite chez le fournisseur : pas de second code.
            if row["totp_enabled"] and "mfa" not in amr:
                set_pending(request, user_id, "code", "oidc")
                return RedirectResponse("/#/connexion?step=code", status_code=303)
            open_session(request, conn, user_id, "oidc")
        finally:
            conn.close()
        return RedirectResponse("/", status_code=303)

    @r.post("/auth/logout", status_code=204)
    async def logout(request: Request):
        request.session.clear()
        return Response(status_code=204)

    return r
