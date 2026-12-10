"""FastAPI application factory."""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import __version__
from .context import AppContext, build_context
from .core.errors import AppError
from .services.engine import Engine
from .services.tts_engines.edge_client import EdgeClient

log = logging.getLogger("vcs")

DEFAULT_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8000", "http://127.0.0.1:8000"]
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def allowed_origins() -> list[str]:
    extra = os.environ.get("VCS_FRONTEND_ORIGIN", "").strip()
    return DEFAULT_ORIGINS + ([extra] if extra else [])


def _is_same_loopback_origin(origin: str, host_header: str) -> bool:
    """True when the page was served by this very server on a loopback address (works for any port, so a custom
    ``--port`` keeps working). A page on another website can never produce this: its Origin would be its own site."""
    host = host_header.strip().lower()
    name = host.rsplit(":", 1)[0] if ":" in host else host
    return name in ("localhost", "127.0.0.1") and origin.lower() == f"http://{host}"


def create_app(root: Path | None = None, engine: Engine | None = None, edge_client: EdgeClient | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
        app.state.ctx = build_context(root, engine, edge_client)
        yield
        ctx: AppContext = app.state.ctx
        ctx.shutdown()

    # Newer FastAPI versions have built-in OpenTelemetry hooks. This app has no telemetry, so they are switched off
    # (older versions ignore the argument).
    app = FastAPI(title="Voice Cloning Studio", version=__version__, lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None,
                  telemetry={"tracing": False, "metrics": False, "logs": False, "auto_configure": False})
    origins = allowed_origins()

    app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                       allow_headers=["Content-Type"], allow_credentials=False)
    # Reject requests whose Host header is not a loopback name (DNS-rebinding protection).
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])

    @app.middleware("http")
    async def origin_guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        # A web page on another origin must not be able to make this local app change data.
        if request.method not in SAFE_METHODS:
            origin = request.headers.get("origin")
            if origin and origin not in origins and not _is_same_loopback_origin(origin, request.headers.get("host", "")):
                return JSONResponse({"error": {"code": "forbidden_origin", "message": "Requests from this origin are not allowed.",
                                               "hint": None, "details": {}}}, status_code=403)
        return await call_next(request)

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(exc.to_dict(), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", []) if p not in ("body", "query"))
        msg = f"{loc}: {first.get('msg', 'invalid value')}" if loc else str(first.get("msg", "Invalid request"))
        return JSONResponse({"error": {"code": "invalid_request", "message": msg,
                                       "hint": "Check the highlighted field and try again.", "details": {}}}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse({"error": {"code": f"http_{exc.status_code}", "message": str(exc.detail), "hint": None,
                                       "details": {}}}, status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("Unhandled error", exc_info=exc)
        return JSONResponse({"error": {"code": "internal_error", "message": "Something went wrong inside the app.",
                                       "hint": "The details were written to the backend log.", "details": {}}},
                            status_code=500)

    from .routers import engines, narration, projects, system, training, voice
    for r in (system.router, engines.router, voice.router, projects.router, narration.router, training.router):
        app.include_router(r, prefix="/api")

    dist = Path(os.environ.get("VCS_FRONTEND_DIST") or Path(__file__).resolve().parents[2] / "frontend" / "dist")
    if dist.exists():
        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            # Unknown API URLs must stay a JSON 404, never the web page (clients would mistake HTML for a result).
            if path == "api" or path.startswith("api/"):
                raise StarletteHTTPException(status_code=404, detail="No such API endpoint.")
            candidate = (dist / path).resolve()
            if path and dist.resolve() in candidate.parents and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")
    return app


app = create_app()
