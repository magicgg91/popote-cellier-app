"""API « Mon compte » : mot de passe et double authentification de la personne connectée."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import accounts, passwords, twofactor
from .accounts import AccountError
from .auth import current_user_id, refuse
from .db import get_db

router = APIRouter(prefix="/api/me")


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
    }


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
    if request.app.state.limiter.blocked(keys):
        refuse("blocked", 429)
    if not passwords.verify(body.current, accounts.get(conn, user_id)["password_hash"]):
        request.app.state.limiter.fail(keys)
        refuse("current_invalid")
    try:
        accounts.set_password(conn, user_id, body.password)
    except AccountError as error:
        refuse(error.code, error.status)
    keep_session(request, conn, user_id)
    return summary(request, conn, user_id)


@router.post("/totp/setup")
def totp_setup(request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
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
    return {"recovery_codes": codes, "account": summary(request, conn, user_id)}


def _require_code(request: Request, conn, user_id: int, code: str) -> None:
    keys = [f"2fa:{user_id}"]
    if request.app.state.limiter.blocked(keys):
        refuse("blocked", 429)
    if not twofactor.check(conn, request.app.state.sealer, user_id, code):
        request.app.state.limiter.fail(keys)
        refuse("code_invalid")


@router.post("/totp/disable")
def totp_disable(body: CodeIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Désactiver demande un code juste (application ou code de secours)."""
    _require_code(request, conn, user_id, body.code)
    twofactor.disable(conn, user_id)
    return summary(request, conn, user_id)


@router.post("/totp/recovery")
def totp_recovery(body: CodeIn, request: Request, user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> dict:
    """Nouveaux codes de secours (les anciens ne marchent plus)."""
    _require_code(request, conn, user_id, body.code)
    with accounts.transaction(conn):
        codes = twofactor.new_recovery_codes(conn, request.app.state.sealer, user_id)
    return {"recovery_codes": codes, "account": summary(request, conn, user_id)}
