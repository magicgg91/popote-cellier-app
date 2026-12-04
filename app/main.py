"""Point d'entrée : application FastAPI qui sert l'API et les pages."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import __version__, api, api_account, api_admin, api_export, api_home, api_import, api_recipes, auth, photos
from .config import Settings
from .db import connect, get_db, migrate
from .limiter import Limiter
from .sealing import Sealer

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
log = logging.getLogger("popote")


def setup_logging(level: str) -> None:
    """Journal de Popote (connexions, migrations) dans la sortie du conteneur."""
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)-9s %(name)s : %(message)s"))
        log.addHandler(handler)
        log.propagate = False
    log.setLevel(getattr(logging, level.upper(), logging.INFO))


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    setup_logging(settings.log_level)
    errors = settings.check()
    if errors:
        raise RuntimeError("Configuration invalide : " + " ; ".join(errors))

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        conn = connect(settings.db_path)
        try:
            applied = migrate(conn)
            photos.collect_garbage(conn, settings.data_dir)
        finally:
            conn.close()
        if applied:
            log.info("Migrations appliquées : %s", applied)
        if settings.dev:
            log.warning("Mode développement : connexion automatique de « %s ».", settings.dev_user)
        if settings.oidc:
            log.info("Connexion avec %s activée (%s).", settings.oidc_name, settings.oidc_issuer)
        if not settings.local_login:
            log.info("Connexion par mot de passe désactivée : fournisseur OIDC seulement.")
        yield

    app = FastAPI(title="Popote & Cellier", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.state.sealer = Sealer(settings.master_key())
    app.state.limiter = Limiter()

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        """Refuse les requêtes qui modifient des données depuis un autre site."""
        origin = request.headers.get("origin")
        if request.method in UNSAFE_METHODS and origin:
            expected = urlsplit(settings.public_url).netloc if settings.public_url else request.headers.get("host", "")
            if urlsplit(origin).netloc != expected:
                return JSONResponse({"detail": "Origine refusée"}, status_code=403)
        return await call_next(request)

    # Ajouté après le contrôle d'origine, donc exécuté avant lui : la session est prête partout.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.session_secret(),
        session_cookie="popote_session",
        max_age=settings.session_max_age,
        same_site="lax",
        https_only=settings.secure_cookies,
    )

    @app.get("/api/health")
    def health(conn=Depends(get_db)) -> dict[str, str]:
        conn.execute("SELECT 1")
        return {"status": "ok", "version": __version__}

    app.include_router(auth.router(settings, auth.build_oauth(settings)))
    app.include_router(api.router)
    app.include_router(api_account.router)
    app.include_router(api_admin.router)
    app.include_router(api_recipes.router)
    app.include_router(api_import.router)
    app.include_router(api_home.router)
    app.include_router(api_export.router)

    # Les pages statiques en dernier : l'API reste prioritaire.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app

