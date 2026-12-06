"""PartsPilot API entrypoint. Run locally with `make dev` (binds 127.0.0.1)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api import (
    routes_agent,
    routes_agents,
    routes_governance,
    routes_impact,
    routes_insights,
    routes_intake,
    routes_lot,
    routes_meta,
    routes_plan,
    routes_public,
    routes_search,
    routes_sessions,
    routes_shop,
    routes_sim,
    routes_sourcing,
    routes_status,
    routes_tech,
    routes_voice,
    routes_world,
    ws,
)
from app.config import get_settings
from app.mcp_server import build as build_mcp
from app.ratelimit import RateLimit
from app.sessions import SessionManager, room_for
from app.web import SecurityHeaders, SinglePageApp


def create_app() -> FastAPI:
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.sessions.start()
        async with mcp.session_manager.run():
            yield
        await app.state.sessions.stop()

    app = FastAPI(
        title="PartsPilot API",
        version=__version__,
        description="Service parts shortage resolver: detect, source, re-sequence, act.",
        lifespan=lifespan,
    )
    app.state.sessions = SessionManager(settings.session_ttl_minutes, min(settings.max_sessions, room_for()))
    app.state.session_limit = RateLimit(settings.session_rate_per_client, settings.session_rate_total)
    mcp, mcp_app = build_mcp(app.state.sessions)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    for router in (
        routes_meta.router,
        routes_public.router,
        routes_sessions.router,
        routes_world.router,
        routes_shop.router,
        routes_sourcing.router,
        routes_plan.router,
        routes_governance.router,
        routes_sim.router,
        routes_impact.router,
        routes_agent.router,
        routes_voice.router,
        routes_tech.router,
        routes_status.router,
        routes_insights.router,
        routes_search.router,
        routes_intake.router,
        routes_agents.router,
        routes_lot.router,
        ws.router,
    ):
        app.include_router(router)
    app.mount("/mcp", mcp_app)  # PartsPilot's tools for other agents (app.mcp_server)
    if settings.static_dir:
        dist = Path(settings.static_dir)
        if not (dist / "index.html").is_file():
            raise RuntimeError(f"PP_STATIC_DIR={dist} has no index.html; build the frontend first")
        app.mount("/", SinglePageApp(dist, settings.cors_origins), name="frontend")  # last: API routes win
    app.add_middleware(SecurityHeaders)
    return app


app = create_app()


def run() -> None:
    import uvicorn

    s = get_settings()
    uvicorn.run("app.main:app", host=s.host, port=s.port, reload=True)


if __name__ == "__main__":
    run()
