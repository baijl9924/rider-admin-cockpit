"""FastAPI application factory for Rider Admin Cockpit & Configuration Center (Task 4/5)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from app.api import auth, cockpit, config_center, exports, webhooks
from app.config import Settings, get_settings
from app.db.models import RecruitmentEvent
from app.db.session import create_engine_and_sessionmaker, init_db
from app.middleware.zero_pii import ZeroPIIResponseGuardMiddleware
from app.security.auth import AppError
from app.services.config_service import ConfigService
from app.services.export_service import ExportService
from app.services.metrics_service import MetricsService
from app.services.outbox_service import OutboxService
from app.services.seed_service import seed_defaults_if_empty


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine, session_factory = create_engine_and_sessionmaker(cfg.database_url)
        await init_db(engine)

        app.state.settings = cfg
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.metrics_service = MetricsService()
        app.state.outbox_service = OutboxService(cfg)
        app.state.config_service = ConfigService(app.state.outbox_service)
        app.state.export_service = ExportService(app.state.metrics_service)

        if cfg.auto_seed_on_empty:
            async with session_factory() as session:
                await seed_defaults_if_empty(session)

        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title=cfg.app_name,
        version=cfg.app_version,
        description=(
            "骑手招聘 Agent 化信息收集平台 · 任务 4/5：管理驾驶舱与配置后台。"
            "严格遵循「共用接口契约 v1」：聚合接口零个人信息（Zero-PII Guardrail）、"
            "双人复核发布与一键回滚、禁止送大模型字段契约导出、带水印报表导出与审计留痕。"
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(ZeroPIIResponseGuardMiddleware)

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first_err = exc.errors()[0] if exc.errors() else {"msg": "Validation error"}
        loc = ".".join(str(x) for x in first_err.get("loc", []))
        msg = f"{loc}: {first_err.get('msg', 'Invalid request')}" if loc else str(first_err.get("msg"))
        return JSONResponse(
            status_code=422,
            content={"code": "VALIDATION_ERROR", "message": msg},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"code": "INTERNAL_ERROR", "message": "Unexpected internal server error."},
        )

    prefix = cfg.api_prefix
    app.include_router(auth.router, prefix=prefix)
    app.include_router(cockpit.router, prefix=prefix)
    app.include_router(config_center.router, prefix=prefix)
    app.include_router(exports.router, prefix=prefix)
    app.include_router(webhooks.router, prefix=prefix)

    @app.get("/healthz", tags=["System"])
    async def healthz(request: Request) -> dict:
        async with request.app.state.session_factory() as session:
            ev_count = (await session.execute(select(func.count()).select_from(RecruitmentEvent))).scalar_one()
        return {
            "status": "ok",
            "service": "rider-admin-cockpit",
            "version": cfg.app_version,
            "events_count": int(ev_count),
            "zero_pii_guardrail": "enabled",
        }

    # Serve built React + Ant Design PC Cockpit SPA when frontend/dist exists
    frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
    if frontend_dist.is_dir() and (frontend_dist / "index.html").is_file():
        assets_dir = frontend_dist / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/", include_in_schema=False)
        async def serve_spa_root():
            return FileResponse(str(frontend_dist / "index.html"))

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa_fallback(full_path: str):
            if full_path.startswith("api/") or full_path in ("docs", "redoc", "openapi.json", "healthz"):
                return JSONResponse(status_code=404, content={"code": "NOT_FOUND", "message": f"Path /{full_path} not found."})
            candidate = frontend_dist / full_path
            if candidate.is_file():
                return FileResponse(str(candidate))
            return FileResponse(str(frontend_dist / "index.html"))

    return app


app = create_app()
