"""Web application backend.

Routes:
    POST /api/quotes   validate loan details, fetch a quote from the vendor
    GET  /healthz      liveness check
    GET  /             the static front end

Errors are always returned as ``{"error": {"code": ..., "message": ...}}`` so
the front end has one shape to handle. Vendor details (status codes, bodies,
the API key) are logged here and never passed on to the browser.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from quote_app.config import AppSettings
from quote_app.schemas import LoanDetails, Quote
from quote_app.vendor_client import (
    VendorAuthError,
    VendorBadResponse,
    VendorClient,
    VendorError,
    VendorRejected,
    VendorTimeout,
    VendorUnavailable,
)

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"

# How each vendor failure is reported to the browser: (HTTP status, code, message).
VENDOR_ERROR_RESPONSES: dict[type[VendorError], tuple[int, str, str]] = {
    VendorTimeout: (504, "vendor_timeout", "The quote service took too long to respond. Please try again."),
    VendorUnavailable: (502, "vendor_unavailable", "The quote service is temporarily unavailable. Please try again."),
    VendorAuthError: (502, "vendor_error", "We could not generate a quote. Please contact support."),
    VendorRejected: (502, "vendor_error", "We could not generate a quote. Please contact support."),
    VendorBadResponse: (502, "vendor_error", "We could not generate a quote. Please contact support."),
}


def error_body(code: str, message: str, fields: dict[str, str] | None = None) -> dict:
    error: dict = {"code": code, "message": message}
    if fields:
        error["fields"] = fields
    return {"error": error}


def create_app(settings: AppSettings | None = None, vendor_client: VendorClient | None = None) -> FastAPI:
    """Build the app. Tests inject ``vendor_client``; production builds one from settings."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if vendor_client is not None:
            app.state.vendor_client = vendor_client
            yield
            return
        config = settings or AppSettings.from_env()
        async with httpx.AsyncClient(
            base_url=config.vendor_base_url, timeout=config.vendor_timeout_seconds
        ) as http:
            app.state.vendor_client = VendorClient(
                http, api_key=config.vendor_api_key, max_attempts=config.vendor_max_attempts
            )
            yield

    app = FastAPI(title="Commission Quote App", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        fields = {}
        for item in error.errors():
            name = str(item["loc"][-1]) if item.get("loc") else "request"
            fields.setdefault(name, item["msg"])
        return JSONResponse(
            status_code=422,
            content=error_body("invalid_request", "Please check the loan details and try again.", fields),
        )

    @app.exception_handler(VendorError)
    async def vendor_failed(request: Request, error: VendorError) -> JSONResponse:
        status, code, message = VENDOR_ERROR_RESPONSES.get(
            type(error), (502, "vendor_error", "We could not generate a quote.")
        )
        # An auth failure or a broken contract needs an engineer, not a retry by the user.
        level = logging.WARNING if isinstance(error, (VendorTimeout, VendorUnavailable)) else logging.ERROR
        logger.log(level, "Quote request failed: %s: %s", type(error).__name__, error)
        return JSONResponse(status_code=status, content=error_body(code, message))

    @app.post("/api/quotes", response_model=Quote)
    async def create_quote(loan: LoanDetails, request: Request) -> Quote:
        client: VendorClient = request.app.state.vendor_client
        return await client.get_quote(loan)

    @app.get("/healthz")
    async def healthz() -> dict:
        return {"status": "ok"}

    # Mounted last so the API routes above take precedence.
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


def app() -> FastAPI:
    """Factory for ``uvicorn quote_app.main:app --factory``."""
    return create_app()
