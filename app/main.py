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

from . import __version__, api, api_export, api_home, api_import, api_recipes, auth, photos
from .config import Settings
from .db import connect, get_db, migrate

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
SESSION_MAX_AGE = 60 * 60 * 24 * 30  # 30 jours
log = logging.getLogger("popote")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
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
        if settings.auth_mode == "dev":
            log.warning("Mode développement : connexion automatique de « %s », sans OIDC.", settings.auth_dev_user)
        elif settings.auth_mode == "none":
            log.warning("Aucun fournisseur d'identité configuré : personne ne peut se connecter.")
        yield

    app = FastAPI(title="Popote & Cellier", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        """Refuse les requêtes qui modifient des données depuis un autre site."""
        origin = request.headers.get("origin")
        if request.method in UNSAFE_METHODS and origin:
            expected = urlsplit(settings.app_url).netloc if settings.app_url else request.headers.get("host", "")
            if urlsplit(origin).netloc != expected:
                return JSONResponse({"detail": "Origine refusée"}, status_code=403)
        return await call_next(request)

    # Ajouté après le contrôle d'origine, donc exécuté avant lui : la session est prête partout.
    app.add_middleware(
        SessionMiddleware,
        secret_key=settings.resolve_session_secret(),
        session_cookie="popote_session",
        max_age=SESSION_MAX_AGE,
        same_site="lax",
        https_only=settings.secure_cookies,
    )

    @app.get("/api/health")
    def health(conn=Depends(get_db)) -> dict[str, str]:
        conn.execute("SELECT 1")
        return {"status": "ok", "version": __version__, "auth": settings.auth_mode}

    app.include_router(auth.router(settings, auth.build_oauth(settings)))
    app.include_router(api.router)
    app.include_router(api_recipes.router)
    app.include_router(api_import.router)
    app.include_router(api_home.router)
    app.include_router(api_export.router)

    # Les pages statiques en dernier : l'API reste prioritaire.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app

