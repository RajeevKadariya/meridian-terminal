"""FastAPI application factory and lifespan."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __app_name__, __version__
from .api import (
    routes_economics,
    routes_market,
    routes_news,
    routes_portfolio,
    routes_screener,
    routes_sources,
    routes_stocks,
    routes_system,
    routes_watchlists,
)
from .config import Settings, settings as default_settings
from .core.aggregator import StockAggregator
from .core.alerts import AlertService
from .core.cache import Cache
from .core.db import Database
from .core.errors import NotFound, ProviderDisabled, ProviderError
from .core.http import HttpClient
from .core.models import iso
from .core.normalize import SymbolError
from .core.portfolio import PortfolioService
from .providers.registry import ProviderRegistry

log = logging.getLogger("meridian")


async def _background_loop(app: FastAPI) -> None:
    while True:
        await asyncio.sleep(300)
        try:
            app.state.cache.purge_expired()
            await app.state.alert_service.evaluate()
        except asyncio.CancelledError:
            raise
        except Exception:  # never let a background task kill the server
            log.exception("Background task failed")


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or default_settings

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        cfg.ensure_dirs()
        logging.basicConfig(
            level=getattr(logging, cfg.log_level.upper(), logging.INFO),
            format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        )
        db = Database(cfg.db_path)
        cache = Cache(db)
        http = HttpClient(cfg, cache, db)
        registry = ProviderRegistry(cfg, http, db)
        registry.assert_no_prohibited_enabled()
        if not cfg.sec_contact and "MERIDIAN_CONTACT" in cfg.user_agent:
            log.warning(
                "MERIDIAN_CONTACT is not set. SEC EDGAR requires a descriptive User-Agent "
                "with a real contact; set MERIDIAN_CONTACT=you@example.com."
            )
        aggregator = StockAggregator(registry)
        app.state.settings = cfg
        app.state.db = db
        app.state.cache = cache
        app.state.http = http
        app.state.registry = registry
        app.state.aggregator = aggregator
        app.state.portfolio_service = PortfolioService(db, registry)
        app.state.alert_service = AlertService(db, registry)
        app.state.started_at = iso()
        task = None
        if cfg.enable_background:
            task = asyncio.create_task(_background_loop(app))
        log.info(
            "%s %s — configured bind http://%s:%s — %d providers enabled, price provider: %s",
            __app_name__,
            __version__,
            cfg.host,
            cfg.port,
            len(registry.enabled()),
            registry.price_provider().id if registry.price_provider() else "none",
        )
        try:
            yield
        finally:
            if task:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            await http.close()

    app = FastAPI(
        title=__app_name__,
        version=__version__,
        description="Self-hosted, open-source financial research terminal. Public data only, with provenance.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            cfg.cors_origin,
            "http://127.0.0.1:8420",
            "http://localhost:8420",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def token_guard(request: Request, call_next):
        if request.method == "OPTIONS":
            return await call_next(request)
        if cfg.api_token and request.url.path.startswith("/api/"):
            if request.url.path != "/api/v1/health":
                token = request.headers.get("x-api-token") or ""
                auth = request.headers.get("authorization", "")
                if auth.lower().startswith("bearer "):
                    token = auth[7:]
                if token != cfg.api_token:
                    return JSONResponse(
                        status_code=401,
                        content={"error": "unauthorized", "detail": "Missing or invalid API token."},
                    )
        return await call_next(request)

    @app.exception_handler(SymbolError)
    async def symbol_error(_request: Request, exc: SymbolError):
        return JSONResponse(status_code=400, content={"error": "invalid_symbol", "detail": str(exc)})

    @app.exception_handler(NotFound)
    async def not_found(_request: Request, exc: NotFound):
        return JSONResponse(status_code=404, content={"error": "not_found", "detail": str(exc)})

    @app.exception_handler(ProviderDisabled)
    async def provider_disabled(_request: Request, exc: ProviderDisabled):
        return JSONResponse(
            status_code=503,
            content={"error": "provider_disabled", "detail": str(exc), "provider": exc.provider},
        )

    @app.exception_handler(ProviderError)
    async def provider_error(_request: Request, exc: ProviderError):
        return JSONResponse(
            status_code=502,
            content={
                "error": "provider_error",
                "detail": str(exc),
                "provider": exc.provider,
                "retryable": exc.retryable,
            },
        )

    @app.exception_handler(ValueError)
    async def value_error(_request: Request, exc: ValueError):
        return JSONResponse(status_code=400, content={"error": "bad_request", "detail": str(exc)})

    for module in (
        routes_system,
        routes_market,
        routes_stocks,
        routes_economics,
        routes_news,
        routes_screener,
        routes_portfolio,
        routes_watchlists,
        routes_sources,
    ):
        app.include_router(module.router)

    if cfg.static_dir.exists():
        app.mount("/", StaticFiles(directory=cfg.static_dir, html=True), name="web")

    return app


app = create_app()
