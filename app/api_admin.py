"""API d'administration des comptes (administrateurs seulement)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from . import accounts, audit, browser, importer, keys, mcp_auth, netguard, passwords, preparations, translation, twofactor, users, vision
from .accounts import AccountError
from .auth import client_ip, current_user_id, refuse
from .db import get_db

router = APIRouter(prefix="/api/admin")


def admin_id(user_id: int = Depends(current_user_id), conn=Depends(get_db)) -> int:
    if not accounts.get(conn, user_id)["is_admin"]:
        refuse("admin_only", 403)
    return user_id


class AccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=50)
    name: str = Field(default="", max_length=200)
    is_admin: bool = False
    oidc_only: bool = False


class AccountChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, max_length=200)
    is_admin: bool | None = None
    active: bool | None = None
    oidc_only: bool | None = None


class AccountDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirm: str = Field(max_length=100)


class ModuleGrant(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allowed: bool


class RequestAccept(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=50)
    name: str = Field(default="", max_length=200)
    is_admin: bool = False


def overview(request: Request, conn) -> dict:
    settings = request.app.state.settings
    return {
        # Fonctions autorisées : seulement les modules livrés (un admin les a toutes).
        "accounts": [
            {
                **account,
                "modules": {
                    **{m: ok for m, ok in users.allowed(conn, account["id"]).items() if users.MODULES[m]},
                    # Assistants IA (porte MCP ouverte) : réglé comme un module.
                    **({mcp_auth.GRANT_MODULE: mcp_auth.assistants_granted(conn, account["id"])} if settings.mcp else {}),
                },
            }
            for account in accounts.list_accounts(conn)
        ],
        "requests": accounts.list_requests(conn) if settings.oidc else [],
        "oidc": {"name": settings.oidc_name} if settings.oidc else None,
        "local_login": settings.local_login,
    }


def _audit(request: Request, conn, action: str, actor: int, target: int | None = None, detail: str = "") -> None:
    audit.record(conn, action, actor=actor, target=target, ip=client_ip(request), detail=detail)


def _run(action):
    try:
        return action()
    except AccountError as error:
        refuse(error.code, error.status)


@router.get("/accounts")
def list_accounts(request: Request, _: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    return overview(request, conn)


@router.post("/accounts", status_code=201)
def create_account(body: AccountIn, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    """Compte à mot de passe provisoire (renvoyé une seule fois), ou « OIDC seulement »."""
    settings = request.app.state.settings
    oidc_only = body.oidc_only or not settings.local_login
    if oidc_only and not settings.oidc:
        refuse("oidc_off", 409)
    temporary = None if oidc_only else passwords.random_password()
    user_id = _run(lambda: accounts.create(
        conn, body.username, body.name, is_admin=body.is_admin, password=temporary, must_change=True, oidc_only=oidc_only,
    ))
    _audit(request, conn, "account_created", me, user_id, "admin" if body.is_admin else "")
    return {"account": accounts.public(accounts.get(conn, user_id)), "temporary_password": temporary}


@router.patch("/accounts/{account_id}")
def change_account(account_id: int, body: AccountChange, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    if body.oidc_only and not request.app.state.settings.oidc:
        refuse("oidc_off", 409)
    if account_id == me and body.active is False:
        refuse("self", 409)
    _run(lambda: accounts.update(
        conn, account_id, display_name=body.name, is_admin=body.is_admin, active=body.active, oidc_only=body.oidc_only,
    ))
    changes = {"is_admin": body.is_admin, "active": body.active, "oidc_only": body.oidc_only}
    detail = " ".join(f"{key}={int(value)}" for key, value in changes.items() if value is not None)
    if detail:
        _audit(request, conn, "account_updated", me, account_id, detail)
    return overview(request, conn)


@router.put("/accounts/{account_id}/modules/{module}")
def grant_module(account_id: int, module: str, body: ModuleGrant, request: Request, _: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    """Autoriser ou retirer un module à un compte : il disparaît de ses écrans, rien n'est effacé."""
    if accounts.get(conn, account_id) is None:
        refuse("not_found", 404)
    if module == mcp_auth.GRANT_MODULE and request.app.state.settings.mcp:
        mcp_auth.set_assistants_allowed(conn, account_id, body.allowed)
        return overview(request, conn)
    try:
        users.set_allowed(conn, account_id, module, body.allowed)
    except KeyError:
        refuse("not_found", 404)
    except ValueError:
        refuse("module_unavailable", 409)
    return overview(request, conn)


@router.post("/accounts/{account_id}/password")
def reset_password(account_id: int, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    if not request.app.state.settings.local_login:
        refuse("local_login_off", 409)
    temporary = _run(lambda: accounts.reset_password(conn, account_id))
    _audit(request, conn, "password_reset", me, account_id)
    return {"temporary_password": temporary, **overview(request, conn)}


@router.delete("/accounts/{account_id}/totp")
def disable_totp(account_id: int, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    if accounts.get(conn, account_id) is None:
        refuse("not_found", 404)
    twofactor.disable(conn, account_id)
    _audit(request, conn, "totp_disabled", me, account_id, "admin")
    return overview(request, conn)


@router.delete("/accounts/{account_id}/oidc")
def unlink_oidc(account_id: int, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    _run(lambda: accounts.unlink_oidc(conn, account_id))
    _audit(request, conn, "oidc_unlinked", me, account_id)
    return overview(request, conn)


@router.delete("/accounts/{account_id}")
def delete_account(account_id: int, body: AccountDelete, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    """Suppression définitive, confirmée en recopiant l'identifiant du compte."""
    if account_id == me:
        refuse("self", 409)
    row = accounts.get(conn, account_id)
    if row is None:
        refuse("not_found", 404)
    if body.confirm.strip().lower() != row["username"]:
        refuse("confirm_mismatch", 422)
    result = _run(lambda: accounts.delete(conn, account_id))
    # Le journal garde le numéro du compte, pas son nom.
    _audit(request, conn, "account_deleted", me, None, f"id={account_id}")
    return {**result, **overview(request, conn)}


@router.post("/requests/{request_id}/accept", status_code=201)
def accept_request(request_id: int, body: RequestAccept, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    user_id = _run(lambda: accounts.accept_request(conn, request_id, body.username, body.name, body.is_admin))
    _audit(request, conn, "request_accepted", me, user_id, "admin" if body.is_admin else "")
    return overview(request, conn)


@router.post("/requests/{request_id}/refuse")
def refuse_request(request_id: int, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    _run(lambda: accounts.refuse_request(conn, request_id))
    _audit(request, conn, "request_refused", me)
    return overview(request, conn)


# --- Modèle de la maison pour lire les étiquettes (serveur Ollama), proposé à tous.


class HouseModelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "" : plus de modèle de la maison.
    url: str | None = Field(default=None, max_length=300)
    model: str | None = Field(default=None, max_length=120)
    # Modèle de chaque usage ("" : le modèle par défaut).
    models: dict[Literal["label", "recipe", "translation"], Annotated[str, Field(max_length=120)]] | None = None


@router.get("/house-model")
def get_house_model(request: Request, _: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    return vision.house_status(conn, request.app.state.settings)


@router.put("/house-model")
def put_house_model(body: HouseModelIn, request: Request, _: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    try:
        vision.update_house(conn, body.model_dump(exclude_none=True))
    except vision.VisionError as error:
        refuse(error.code, error.status, **error.values)
    return vision.house_status(conn, request.app.state.settings)


@router.post("/house-model/test")
def check_house_model(request: Request, _: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    settings = request.app.state.settings
    try:
        result = vision.check_house(conn, settings)
    except vision.VisionError as error:
        refuse(error.code, error.status, **error.values)
    return {**vision.house_status(conn, settings), **{k: v for k, v in result.items() if k != "ok"}}


# --- Traduction du contenu : « Tout traduire ».


class TranslateAllIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target: Literal["all", "fr", "en"]


def _plan_out(planned: dict) -> dict:
    return {k: v for k, v in planned.items() if k != "items"}


@router.get("/translation")
def translation_status(_: int = Depends(admin_id)) -> dict:
    return translation.job_status()


# Durée d'un envoi, pour l'estimation affichée : le modèle de la maison est plus lent.
SECONDS_EACH = {"house": 20, "mine": 8}


@router.post("/translation/simulate")
def translation_simulate(body: TranslateAllIn, request: Request, user_id: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    """Ce que « Tout traduire » enverrait, compté par sorte et par langue : rien n'est envoyé.
    Dit aussi à quelle IA partiraient les textes (celle de l'administrateur) et le temps estimé."""
    state = request.app.state
    planned = _plan_out(translation.plan(conn, body.target))
    readers = vision.readers(conn, state.settings, state.sealer, user_id)
    first = readers[0] if readers else None
    planned["reader"] = {
        "available": bool(readers),
        "house": first == "house",
        "service": vision.service_short(vision.user_service(conn, user_id)) if first == "mine" else "",
    }
    planned["minutes"] = -(-planned["total"] * SECONDS_EACH.get(first, 8) // 60) if planned["total"] else 0
    return planned


@router.post("/translation/start")
def translation_start(body: TranslateAllIn, request: Request, user_id: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    """Après confirmation : traduit en arrière-plan avec l'IA de l'administrateur. Les traductions
    modifiées à la main ne sont jamais remplacées."""
    state = request.app.state
    if not vision.available(conn, state.settings, state.sealer, user_id)["available"]:
        refuse("vision_unavailable", 409)
    try:
        return translation.start(state.settings, state.sealer, user_id, body.target)
    except translation.TranslationError as error:
        refuse(error.code, error.status)


@router.post("/translation/stop")
def translation_stop(_: int = Depends(admin_id)) -> dict:
    return translation.stop()


# --- Journal de sécurité.


@router.get("/audit")
def audit_log(before: int | None = None, _: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    return audit.entries(conn, before)


# --- Noms du réseau local que les services de chacun (IA, Listo) peuvent joindre.


class LocalHostsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hosts: list[str] = Field(max_length=netguard.MAX_HOSTS * 2)


@router.get("/local-hosts")
def get_local_hosts(_: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    return {"hosts": netguard.load(conn), "max": netguard.MAX_HOSTS}


@router.put("/local-hosts")
def put_local_hosts(body: LocalHostsIn, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    try:
        hosts = netguard.save(conn, body.hosts)
    except ValueError as error:
        refuse("local_hosts_too_many" if str(error) == "too_many" else "local_host_invalid", 422)
    _audit(request, conn, "local_hosts", me, detail=" ".join(hosts))
    return {"hosts": hosts, "max": netguard.MAX_HOSTS}


# --- Nom de navigateur envoyé aux sites de recettes (recherche, import par lien).


class BrowserNameIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_agent: str = Field(max_length=browser.MAX_LENGTH * 2)


def _browser_name() -> dict:
    return {"user_agent": browser.custom(), "default": importer.USER_AGENT}


@router.get("/browser-name")
def get_browser_name(_: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    browser.load(conn)
    return _browser_name()


@router.put("/browser-name")
def put_browser_name(body: BrowserNameIn, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    try:
        chosen = browser.save(conn, body.user_agent)
    except ValueError:
        refuse("browser_name_invalid", 422)
    # Le journal note seulement le choix, jamais le nom.
    _audit(request, conn, "browser_name", me, detail="custom" if chosen else "default")
    return _browser_name()


class OidcSecretIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    secret: str = Field(max_length=500)


def secrets_status(request: Request, conn) -> dict:
    """Ce que l'admin voit des secrets : où est la clé maîtresse, si le secret OIDC est enregistré (jamais sa valeur)."""
    settings = request.app.state.settings
    source = "env" if settings.secret_key else ("dev" if settings.dev and not settings.legacy_master_path.exists() else "file")
    return {"master_key": source, "oidc": keys.oidc_status(conn, request.app.state.sealer, settings)}


@router.get("/secrets")
def get_secrets(request: Request, _: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    return secrets_status(request, conn)


@router.put("/secrets/oidc")
def put_oidc_secret(body: OidcSecretIn, request: Request, me: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    settings = request.app.state.settings
    if not body.secret.strip() and settings.oidc and not settings.local_login:
        refuse("oidc_secret_required", 409)  # sinon plus personne ne pourrait se connecter
    try:
        keys.set_oidc_secret(conn, request.app.state.sealer, body.secret)
    except keys.KeysError as error:
        refuse(error.code, error.status)
    _audit(request, conn, "oidc_secret", me, detail="set" if body.secret.strip() else "cleared")
    return secrets_status(request, conn)


class PreparationsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[int] = Field(max_length=preparations.MAX_IDS)


@router.get("/preparations")
def get_preparations(_: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    """Ingrédients dont le nom porte encore une préparation, avec l'aperçu avant → après."""
    return preparations.pending(conn)


@router.post("/preparations")
def apply_preparations(body: PreparationsIn, _: int = Depends(admin_id), conn=Depends(get_db)) -> dict:
    result = preparations.apply(conn, body.ids)
    return {**result, "left": preparations.pending(conn)["count"]}
