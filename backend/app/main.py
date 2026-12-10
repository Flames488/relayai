from __future__ import annotations

import logging
import time
import uuid

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.health import router as root_health_router
from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.integrations.deps import init_repository
from app.integrations.repository import (
    ConflictError,
    DuplicateLeadError,
    NotFoundError,
    RepositoryError,
)
from app.security.rate_limit import api_rate_limiter

logger = logging.getLogger(__name__)


def _apply_security_headers(response: Response, settings: Settings, path: str) -> None:
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["Cache-Control"] = "no-store"
    if path.startswith("/api/") or path == "/health":
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        )
    if settings.cookie_secure:
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )


def create_app(settings_override: Settings | None = None) -> FastAPI:
    settings = settings_override or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="0.2.0",
        docs_url="/docs" if settings.environment == "development" else None,
        redoc_url="/redoc" if settings.environment == "development" else None,
        openapi_url="/openapi.json" if settings.environment == "development" else None,
    )
    app.state.settings = settings
    app.state.repository = init_repository(settings)

    if settings_override is not None:
        app.dependency_overrides[get_settings] = lambda: settings_override

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
    )

    @app.exception_handler(DuplicateLeadError)
    async def duplicate_lead_handler(_request: Request, exc: DuplicateLeadError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "detail": str(exc),
                "existing_lead_id": exc.existing_lead_id,
                "match_reason": exc.match_reason,
            },
        )

    @app.exception_handler(NotFoundError)
    async def not_found_handler(_request: Request, exc: NotFoundError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"detail": str(exc)})

    @app.exception_handler(ConflictError)
    async def conflict_handler(_request: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": str(exc)})

    @app.exception_handler(RepositoryError)
    async def repo_error_handler(_request: Request, exc: RepositoryError) -> JSONResponse:
        logger.error("Storage error: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_502_BAD_GATEWAY,
            content={"detail": "Database operation failed."},
        )

    @app.middleware("http")
    async def request_context_and_headers(request: Request, call_next) -> Response:
        request_id = str(uuid.uuid4())
        start = time.perf_counter()
        path = request.url.path

        rate_limited = (
            path.startswith("/api/")
            and path != "/api/v1/health"
            and not path.startswith("/api/v1/webhooks/")
            and not path.startswith("/api/v1/telegram/")
        )
        if rate_limited:
            client_ip = request.client.host if request.client else "unknown"
            allowed, retry_after = api_rate_limiter.check(
                client_ip, limit=settings.api_rate_limit_per_minute
            )
            if not allowed:
                response = JSONResponse(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    content={"detail": "Too many requests. Try again shortly."},
                    headers={"Retry-After": str(retry_after), "X-Request-ID": request_id},
                )
                _apply_security_headers(response, settings, path)
                return response

        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)

        response.headers["X-Request-ID"] = request_id
        _apply_security_headers(response, settings, path)

        if path != "/health":
            logger.info(
                "HTTP request completed (%sms)",
                duration_ms,
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "event": "http.request",
                },
            )
        return response

    app.include_router(root_health_router)
    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
