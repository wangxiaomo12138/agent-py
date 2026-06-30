from pathlib import Path
import logging

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.routing import Mount

from agent_demo.api.routes import router
from agent_demo.app_state import get_app_state
from agent_demo.config import settings

WEBUI_DIR = Path(__file__).resolve().parent / "static" / "webui"


def configure_logging() -> None:
    level_name = settings.log_level.upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        force=True,
    )


configure_logging()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Agent Demo",
        description="OpenAI-compatible agent server with tool calling, skills, and MCP",
        version="0.2.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    if WEBUI_DIR.exists():
        app.mount("/static/webui", StaticFiles(directory=WEBUI_DIR), name="webui")

        @app.get("/")
        async def root() -> RedirectResponse:
            return RedirectResponse(url="/ui")

        @app.get("/ui")
        async def webui() -> FileResponse:
            return FileResponse(
                WEBUI_DIR / "index.html",
                headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
            )

    if settings.enable_mcp_server:
        from agent_demo.core.mcp.server import create_mcp_server_app

        mcp_path = settings.mcp_server_path.rstrip("/") or "/mcp"
        app.router.routes.append(Mount(mcp_path, app=create_mcp_server_app()))

    @app.on_event("startup")
    async def startup() -> None:
        state = get_app_state()
        await state.startup()

    @app.on_event("shutdown")
    async def shutdown() -> None:
        state = get_app_state()
        await state.shutdown()

    return app


app = create_app()


def run() -> None:
    uvicorn.run(
        "agent_demo.main:app",
        host=settings.host,
        port=settings.port,
        reload=False,
    )


if __name__ == "__main__":
    run()
