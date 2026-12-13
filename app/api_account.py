"""API « Mon compte » : mot de passe, double authentification, liaison au
fournisseur OIDC et sessions de la personne connectée.

Les changements sensibles (activer la double authentification, relier le
compte au fournisseur) demandent de redonner le mot de passe ; un compte sans
mot de passe Popote demande une connexion récente au fournisseur.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import accounts, audit, passwords, sessions, twofactor
from .accounts import AccountError
from .auth import LINK_SECONDS, client_ip, current_user_id, refuse
from .db import get_db

router = APIRouter(prefix="/api/me")
FRESH_SECONDS = 10 * 60


class ConfirmIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field("", max_length=500)


class PasswordChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current: str = Field(max_length=500)
    password: str = Field(max_length=500)


class CodeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=40)


def summary(request: Request, conn, user_id: int) -> dict:
    row = accounts.get(conn, user_id)
    settings = request.app.state.settings
    return {
        "username": row["username"],
        "method": request.session.get("method"),
        "oidc": {"name": settings.oidc_name} if settings.oidc else None,
        "oidc_linked": row["oidc_sub"] is not None,
        # Le mot de passe se change dans Popote seulement s'il sert à se connecter.
        "password": settings.local_login and not row["oidc_only"] and row["password_hash"] is not None,
        "totp": bool(row["totp_enabled"]),
        "recovery_left": twofactor.recovery_left(conn, user_id) if row["totp_enabled"] else 0,
        "sessions": sessions.count(conn, user_id),
    }


def confirm_identity(request: Request, conn, user_id: int, password: str) -> None:
    """Mot de passe redonné ; sans mot de passe Popote, une connexion de moins de dix minutes."""
    settings = request.app.state.settings
    if summary(request, conn, user_id)["password"]:
        keys = [f"pw:{user_id}"]
        if not request.app.state.limiter.try_acquire(keys):
            refuse("blocked", 429)
        if not passwords.verify(password, accounts.get(conn, user_id)["password_hash"]):
            refuse("current_invalid")
        request.app.state.limiter.reset(keys)
    elif request.session.get("method") == "dev" and settings.dev:
        return
    elif time.time() - request.session.get("at", 0) > FRESH_SECONDS:
        refuse("reauthenticate", 409)


def keep_session(request: Request, conn, user_id: int) -> None:
    """Après un changement qui ferme les autres sessions, garde celle-ci ouverte."""
    request.session["epoch"] = accounts.get(conn, user_id)["auth_epoch"]


@router.get("/account")
def account(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    return summary(request, conn, user_id)


@router.post("/password")
def change_password(body: PasswordChange, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    if not summary(request, conn, user_id)["password"]:
        refuse("password_unavailable", 409)
    keys = [f"pw:{user_id}"]
    if not request.app.state.limiter.try_acquire(keys):
        refuse("blocked", 429)
    if not passwords.verify(body.current, accounts.get(conn, user_id)["password_hash"]):
        refuse("current_invalid")
    request.app.state.limiter.reset(keys)
    try:
        accounts.set_password(conn, user_id, body.password)
    except AccountError as error:
        refuse(error.code, error.status)
    keep_session(request, conn, user_id)
    sessions.delete_all(conn, user_id, keep=request.session.get("sid"))
    audit.record(conn, "password_changed", actor=user_id, target=user_id, ip=client_ip(request))
    return summary(request, conn, user_id)


@router.post("/sessions/close-others")
def close_other_sessions(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """« Se déconnecter des autres appareils » : garde seulement cette session."""
    closed = sessions.delete_all(conn, user_id, keep=request.session.get("sid"))
    audit.record(conn, "logout_others", actor=user_id, target=user_id, ip=client_ip(request), detail=str(closed))
    return summary(request, conn, user_id)


@router.post("/oidc/link")
def oidc_link(body: ConfirmIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Prépare la liaison au fournisseur : mot de passe redonné, puis passage chez le fournisseur."""
    settings = request.app.state.settings
    if not settings.oidc:
        refuse("oidc_off", 409)
    account = summary(request, conn, user_id)
    if account["oidc_linked"]:
        refuse("oidc_linked", 409)
    if not account["password"]:
        refuse("password_unavailable", 409)
    confirm_identity(request, conn, user_id, body.password)
    request.session["oidc_link"] = {"uid": user_id, "exp": int(time.time()) + LINK_SECONDS}
    return {"url": "/auth/oidc"}


@router.post("/totp/setup")
def totp_setup(body: ConfirmIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    confirm_identity(request, conn, user_id, body.password)
    try:
        return twofactor.start(conn, request.app.state.sealer, user_id)
    except AccountError as error:
        refuse(error.code, error.status)


@router.post("/totp/enable")
def totp_enable(body: CodeIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    try:
        codes = twofactor.enable(conn, request.app.state.sealer, user_id, body.code)
    except AccountError as error:
        refuse(error.code, error.status)
    audit.record(conn, "totp_enabled", actor=user_id, target=user_id, ip=client_ip(request))
    return {"recovery_codes": codes, "account": summary(request, conn, user_id)}


def _require_code(request: Request, conn, user_id: int, code: str) -> None:
    keys = [f"2fa:{user_id}"]
    if not request.app.state.limiter.try_acquire(keys):
        refuse("blocked", 429)
    if not twofactor.check(conn, request.app.state.sealer, user_id, code):
        refuse("code_invalid")
    request.app.state.limiter.reset(keys)


@router.post("/totp/disable")
def totp_disable(body: CodeIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Désactiver demande un code juste (application ou code de secours)."""
    _require_code(request, conn, user_id, body.code)
    twofactor.disable(conn, user_id)
    audit.record(conn, "totp_disabled", actor=user_id, target=user_id, ip=client_ip(request))
    return summary(request, conn, user_id)


@router.post("/totp/recovery")
def totp_recovery(body: CodeIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Nouveaux codes de secours (les anciens ne marchent plus)."""
    _require_code(request, conn, user_id, body.code)
    with accounts.transaction(conn):
        codes = twofactor.new_recovery_codes(conn, request.app.state.sealer, user_id)
    audit.record(conn, "recovery_codes", actor=user_id, target=user_id, ip=client_ip(request))
    return {"recovery_codes": codes, "account": summary(request, conn, user_id)}
