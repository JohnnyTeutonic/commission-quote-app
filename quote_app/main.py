"""The web application's backend.

    POST /api/quotes   check the loan details, then get a quote from the vendor
    GET  /             the web page (quote_app/static)

Errors go back to the browser as {"error": {"message": ..., "fields": ...}}.
Vendor details (status codes, the api key) go to the log, never to the browser.
"""

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from quote_app.schemas import LoanDetails, Quote
from quote_app.vendor_client import TIMEOUT_SECONDS, VendorClient, VendorError, VendorUnavailable

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).parent / "static"


def create_app(vendor_client: VendorClient | None = None) -> FastAPI:
    """Build the app. Tests pass in their own vendor client; otherwise one is built from .env."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if vendor_client is not None:
            app.state.vendor_client = vendor_client
            yield
            return
        load_dotenv()
        # os.environ[...] stops the app at start-up if a setting is missing.
        base_url = os.environ["VENDOR_BASE_URL"]
        api_key = os.environ["VENDOR_API_KEY"]
        async with httpx.AsyncClient(base_url=base_url, timeout=TIMEOUT_SECONDS) as http:
            app.state.vendor_client = VendorClient(http, api_key)
            yield

    app = FastAPI(title="Commission Quote App", lifespan=lifespan, docs_url=None, redoc_url=None)

    @app.post("/api/quotes")
    async def create_quote(loan: LoanDetails, request: Request) -> Quote:
        return await request.app.state.vendor_client.get_quote(loan)

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request: Request, error: RequestValidationError) -> JSONResponse:
        # One message per field, so the page can show it beside the right input.
        fields = {str(problem["loc"][-1]): problem["msg"] for problem in error.errors()}
        return error_response(422, "Please check the loan details and try again.", fields)

    @app.exception_handler(VendorError)
    async def vendor_failed(request: Request, error: VendorError) -> JSONResponse:
        if isinstance(error, VendorUnavailable):
            logger.warning("Vendor unavailable after every attempt: %s", error)
            return error_response(503, "The quote service is not responding right now. Please try again.")
        # A wrong api key or a broken contract needs an engineer, not another try.
        logger.error("Vendor error: %s", error)
        return error_response(502, "We could not generate a quote. Please contact support.")

    # Mounted last, so the /api route above takes precedence.
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


def error_response(status: int, message: str, fields: dict | None = None) -> JSONResponse:
    error = {"message": message}
    if fields:
        error["fields"] = fields
    return JSONResponse(status_code=status, content={"error": error})


def app() -> FastAPI:
    """Entry point for: uvicorn quote_app.main:app --factory"""
    return create_app()
