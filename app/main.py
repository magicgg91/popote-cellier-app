"""Point d'entrée : application FastAPI qui sert l'API et les pages."""

from __future__ import annotations

import hashlib
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.sessions import SessionMiddleware

from . import (
    __version__,
    api,
    api_account,
    api_admin,
    api_cellar,
    api_export,
    api_home,
    api_households,
    api_import,
    api_links,
    api_listo,
    api_mcp,
    api_meals,
    api_notifications,
    api_nutrition,
    api_offline,
    api_planning,
    api_recipes,
    api_restore,
    api_stats,
    api_stock,
    auth,
    beer_styles,
    browser,
    changelog,
    keys,
    listo,
    meals,
    netguard,
    notifications,
    photos,
    translation,
    vision,
)
from .config import Settings
from .db import connect, get_db, migrate
from .limiter import Limiter, Throttle
from .sealing import Sealer

WEB_DIR = Path(__file__).resolve().parent.parent / "web"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# Défense en profondeur pour toutes les réponses ; une route qui pose les siens (pages /p/) les garde.
# Les styles en ligne restent permis (attributs style posés par les scripts) ; le lecteur de
# codes-barres compile un module WebAssembly (wasm-unsafe-eval).
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; worker-src 'self'; "
        "object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(self), microphone=(), geolocation=(), payment=(), usb=()",
}
HSTS = "max-age=31536000"
# Le service worker reçoit l'empreinte des pages à la place de cette ligne.
SW_VERSION_LINE = 'const VERSION = "dev";'
LONG_CACHE = ("/icons/", "/vendor/", "/guide/fr/images/", "/guide/en/images/")
log = logging.getLogger("popote")
# Ping des connexions à Listo : une première fois peu après le démarrage, puis toutes les heures.
KEEP_ALIVE_FIRST = 60
KEEP_ALIVE_EVERY = 3600
# Envois à Listo en attente : un nouvel essai toutes les 5 minutes.
OUTBOX_FIRST = 30
OUTBOX_EVERY = 300
# Résumé du jour des notifications du téléphone : on regarde toutes les 5 minutes qui l'attend.
DIGEST_FIRST = 90
DIGEST_EVERY = 300


class HideListoReturn(logging.Filter):
    """Journal des requêtes : l'adresse de retour de Listo porte un code et un state, jamais écrits."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                api_listo.RETURN_PATH if isinstance(arg, str) and arg.startswith(api_listo.RETURN_PATH + "?") else arg for arg in record.args
            )
        return True


def setup_logging(level: str) -> None:
    """Journal de Popote (connexions, migrations) dans la sortie du conteneur."""
    if not log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)-9s %(name)s : %(message)s"))
        log.addHandler(handler)
        log.propagate = False
    log.setLevel(getattr(logging, level.upper(), logging.INFO))
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, HideListoReturn) for f in access.filters):
        access.addFilter(HideListoReturn())


def web_version(web_dir: Path = WEB_DIR) -> str:
    """Empreinte de tous les fichiers des pages : elle change dès qu'un fichier change."""
    digest = hashlib.sha256()
    for path in sorted(p for p in web_dir.rglob("*") if p.is_file()):
        digest.update(path.relative_to(web_dir).as_posix().encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    setup_logging(settings.log_level)
    errors = settings.check()
    if errors:
        # Message lisible dans le journal du conteneur, sans pile d'appels Python.
        raise SystemExit("Configuration invalide :\n" + "\n".join(f"- {error}" for error in errors))
    sealer = Sealer(settings.master_key())
    # Secrets en base, avant les middlewares qui en ont besoin (clé des sessions).
    conn = connect(settings.db_path)
    try:
        migrate(conn)
        adopted = keys.adopt_files(conn, settings, sealer)
        session_secret = keys.session_key(conn, sealer)
        oidc_ready = bool(keys.oidc_secret(conn, sealer))
    finally:
        conn.close()
    if adopted:
        log.info("Secrets repris en base, fichiers supprimés : %s", ", ".join(adopted))
    if not settings.secret_key and not settings.dev:
        log.warning(
            "POPOTE_SECRET_KEY absente : la clé est encore lue dans DATA_DIR/secret.key. "
            "Copiez son contenu dans POPOTE_SECRET_KEY ; le fichier sera alors supprimé."
        )
    if settings.oidc and not oidc_ready and not settings.local_login:
        raise SystemExit(
            "Configuration invalide :\n- Le secret du client OIDC n'est pas enregistré. Démarrez une fois avec "
            "POPOTE_LOCAL_LOGIN=on et saisissez-le dans Administration › Réglages."
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        conn = connect(settings.db_path)
        try:
            applied = migrate(conn)
            if vision.adopt_legacy(conn, app.state.sealer):
                log.info("Lecture des étiquettes : anciens réglages de l'administrateur repris sur son compte.")
            photos.collect_garbage(conn, settings.data_dir)
            meals.archive_due(conn)
            netguard.load(conn)
            browser.load(conn)
            if beer_styles.normalize(conn):
                log.info("Cave : styles de bière rapprochés de la liste.")
            if filled := translation.fill_languages(conn):
                log.info("Traduction : langue du texte déduite pour %d recettes et fiches.", filled)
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
        stop = threading.Event()

        def keep_listo_alive() -> None:
            delay = KEEP_ALIVE_FIRST
            while not stop.wait(delay):
                delay = KEEP_ALIVE_EVERY
                conn = connect(settings.db_path)
                try:
                    listo.keep_alive(conn, app.state.sealer)
                except Exception:  # noqa: BLE001 — la tâche ne doit jamais s'arrêter
                    log.warning("Maintien des connexions à Listo impossible pour l'instant.")
                finally:
                    conn.close()

        def flush_listo_outbox() -> None:
            delay = OUTBOX_FIRST
            while not stop.wait(delay):
                delay = OUTBOX_EVERY
                conn = connect(settings.db_path)
                try:
                    listo.flush(conn, app.state.sealer)
                except Exception:  # noqa: BLE001 — la tâche ne doit jamais s'arrêter
                    log.warning("Envois à Listo en attente : nouvel essai impossible pour l'instant.")
                finally:
                    conn.close()

        def send_digests() -> None:
            delay = DIGEST_FIRST
            while not stop.wait(delay):
                delay = DIGEST_EVERY
                conn = connect(settings.db_path)
                try:
                    notifications.send_digests(conn, app.state.sealer, settings)
                except Exception:  # noqa: BLE001 — la tâche ne doit jamais s'arrêter
                    log.warning("Résumé des notifications : envoi impossible pour l'instant.", exc_info=settings.log_level.upper() == "DEBUG")
                finally:
                    conn.close()

        workers = [
            threading.Thread(target=keep_listo_alive, name="listo-keep-alive", daemon=True),
            threading.Thread(target=flush_listo_outbox, name="listo-outbox", daemon=True),
            threading.Thread(target=send_digests, name="notification-digests", daemon=True),
        ]
        for worker in workers:
            worker.start()
        yield
        stop.set()
        for worker in workers:
            worker.join(timeout=5)

    app = FastAPI(title="Popote & Cellier", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.state.sealer = sealer
    app.state.limiter = Limiter()
    app.state.public_throttle = Throttle()
    # Porte MCP : 120 appels par minute et par connexion d'assistant.
    app.state.mcp_throttle = Throttle()
    app.state.build = web_version()
    # Journal « Quoi de neuf » : un fichier abîmé est une erreur de développement, le serveur ne démarre pas.
    try:
        changelog.installed()
    except changelog.ChangelogError as error:
        raise SystemExit(f"web/changelog.json refusé : {error}") from None

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        """Refuse les requêtes qui modifient des données depuis un autre site, ou sans origine connue."""
        # La porte MCP et ses jetons sont appelés par l'assistant : /mcp contrôle l'origine lui-même.
        if request.method in UNSAFE_METHODS and request.url.path not in api_mcp.CROSS_ORIGIN_PATHS:
            origin = request.headers.get("origin")
            expected = urlsplit(settings.public_url).netloc if settings.public_url else request.headers.get("host", "")
            if origin:
                allowed = urlsplit(origin).netloc == expected
            else:
                # Sans Origin (navigateur ancien, extension) : seul un appel du site lui-même passe.
                allowed = request.headers.get("sec-fetch-site") == "same-origin"
            if not allowed:
                return JSONResponse({"detail": "Origine refusée"}, status_code=403)
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if settings.secure_cookies:
            response.headers.setdefault("Strict-Transport-Security", HSTS)
        return response

    @app.middleware("http")
    async def revalidate_pages(request: Request, call_next):
        """Pages, scripts et styles : toujours revérifiés auprès du serveur (réponse 304 si rien
        n'a changé) ; une fois l'application installée, le service worker les sert de son cache,
        propre à chaque version. Icônes, images du guide et bibliothèques tierces changent
        rarement : gardées un jour."""
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/api/") or "cache-control" in response.headers:
            return response
        if response.status_code == 200 and path.startswith(LONG_CACHE):
            response.headers["Cache-Control"] = "public, max-age=86400"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response

    # Textes compressés (scripts, styles, JSON) : environ quatre fois moins à transférer.
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    # Ajouté après le contrôle d'origine, donc exécuté avant lui : la session est prête partout.
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_secret,
        session_cookie="popote_session",
        max_age=settings.session_max_age,
        same_site="lax",
        https_only=settings.secure_cookies,
    )

    @app.get("/api/health")
    def health(conn=Depends(get_db)) -> dict[str, str]:
        conn.execute("SELECT 1")
        return {"status": "ok", "version": __version__}

    @app.get("/robots.txt", include_in_schema=False)
    def robots() -> PlainTextResponse:
        """Application privée : aucun moteur de recherche n'a à l'indexer."""
        return PlainTextResponse("User-agent: *\nDisallow: /\n")

    app.include_router(auth.router(settings))
    app.include_router(api.router)
    app.include_router(api_account.router)
    app.include_router(api_admin.router)
    app.include_router(api_recipes.router)
    app.include_router(api_recipes.photo_router)
    app.include_router(api_nutrition.router)
    app.include_router(api_import.router)
    app.include_router(api_home.router)
    app.include_router(api_export.router)
    app.include_router(api_restore.router)
    app.include_router(api_households.router)
    app.include_router(api_stock.router)
    app.include_router(api_cellar.router)
    app.include_router(api_cellar.keys_router)
    app.include_router(api_cellar.ai_router)
    app.include_router(api_cellar.pairing_router)
    app.include_router(api_listo.router)
    app.include_router(api_notifications.router)
    app.include_router(api_offline.router)
    app.include_router(api_planning.router)
    app.include_router(api_meals.router)
    app.include_router(api_stats.cellar_router)
    app.include_router(api_stats.recipes_router)
    app.include_router(api_links.router)
    app.include_router(api_mcp.router)
    app.include_router(api_links.admin_router)
    # Pages publiques (/p/<jeton>) : lues sans session.
    app.include_router(api_links.public_router)

    # Service worker : ses caches portent l'empreinte des pages, donc une nouvelle
    # version remplace d'elle-même l'ancienne copie gardée sur les appareils.
    def build_worker(version: str) -> str:
        worker = (WEB_DIR / "sw.js").read_text(encoding="utf-8")
        if SW_VERSION_LINE not in worker:
            raise RuntimeError(f"web/sw.js doit contenir : {SW_VERSION_LINE}")
        return worker.replace(SW_VERSION_LINE, f'const VERSION = "{version}";')

    worker = build_worker(app.state.build)

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> Response:
        # En développement (POPOTE_DEV_USER), l'empreinte est recalculée à chaque fois : un
        # fichier modifié sans redémarrer le serveur arrive quand même dans le navigateur.
        body = build_worker(web_version()) if settings.dev_user else worker
        return Response(body, media_type="text/javascript", headers={"Cache-Control": "no-cache"})

    # Les pages statiques en dernier : l'API reste prioritaire.
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app

