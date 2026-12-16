from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi_offline import FastAPIOffline
from starlette.concurrency import run_in_threadpool

from src import auth, comments, feed, members, projects, tasks, users
from src.config import Settings
from src.db import DB, make_pool
from src.errors import ERRORS, ErrorBody, install_handlers
from src.http import RequestMiddleware
from src.migrate import migrate


def create_app(settings: Settings | None = None) -> FastAPI:
    config = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await run_in_threadpool(migrate, config.dsn)
        with make_pool(config) as pool:
            app.state.pool = pool
            yield

    app = FastAPIOffline(
        title="TaskFlow",
        version="1.0.0",
        lifespan=lifespan,
        redoc_url=None,
        description="Командный трекер задач. Получите access_token через /auth/login и вставьте его в Authorize.",
    )
    app.state.config = config
    install_handlers(app)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.origins),
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID", "Retry-After"],
    )
    app.add_middleware(RequestMiddleware, limit=config.max_body)

    @app.get("/health", tags=["Сервис"], summary="Проверить процесс")
    def health():
        return {"status": "ok"}

    @app.get(
        "/health/ready",
        tags=["Сервис"],
        summary="Проверить соединение с БД",
        responses={503: {"model": ErrorBody}},
    )
    def ready(db: DB):
        db.execute("SELECT 1")
        return {"status": "ok"}

    router = APIRouter(
        prefix="/api/v1",
        responses={
            code: {"model": ErrorBody, "description": msg}
            for code, (_, msg) in ERRORS.items()
            if code != 405
        },
    )
    router.include_router(auth.router)
    router.include_router(users.router)
    router.include_router(projects.router)
    router.include_router(members.router)
    router.include_router(tasks.router)
    router.include_router(feed.router)
    router.include_router(comments.router)
    app.include_router(router)
    return app
