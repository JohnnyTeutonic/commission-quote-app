"""A mock of the vendor's Commission Quote API, to build against until the real one exists.

    POST /quotes   with header  api-key: <key>
    request   {"loanAmount": number, "loanTermInMonths": integer, "riskBand": "LOW" | "MEDIUM" | "HIGH"}
    response  {"quoteId": string, "commissionRate": number, "totalCommission": number}

    401  the api key is missing or wrong (checked before anything else)
    422  the request does not match the contract
    503  at random, to imitate an unreliable network (VENDOR_FAILURE_RATE, default 0.2)
"""

import os
import random
import secrets
import uuid
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt


class RiskBand(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


# Made-up pricing: the real vendor's rules are unknown.
RATES = {RiskBand.LOW: Decimal("0.010"), RiskBand.MEDIUM: Decimal("0.015"), RiskBand.HIGH: Decimal("0.020")}
LONG_LOAN_MONTHS = 60
LONG_LOAN_EXTRA = Decimal("0.0025")


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    loanAmount: Decimal = Field(gt=0, le=100_000_000, decimal_places=2)
    loanTermInMonths: StrictInt = Field(ge=1, le=480)
    riskBand: RiskBand


class QuoteResponse(BaseModel):
    quoteId: str
    commissionRate: float
    totalCommission: float


def price(request: QuoteRequest) -> QuoteResponse:
    rate = RATES[request.riskBand]
    if request.loanTermInMonths > LONG_LOAN_MONTHS:
        rate += LONG_LOAN_EXTRA
    # Money is worked out in Decimal and rounded once, to the cent.
    total = (request.loanAmount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return QuoteResponse(quoteId=str(uuid.uuid4()), commissionRate=float(rate), totalCommission=float(total))


def create_app(api_key: str | None = None, failure_rate: float | None = None, rng: random.Random | None = None) -> FastAPI:
    """Build the mock. Tests pass the settings in; otherwise they come from .env."""
    load_dotenv()
    if api_key is None:
        api_key = os.environ.get("VENDOR_API_KEY", "")
    if failure_rate is None:
        failure_rate = float(os.environ.get("VENDOR_FAILURE_RATE", "0.2"))
    if not api_key:
        # An empty key would let a request with an empty header through.
        raise ValueError("VENDOR_API_KEY must be set")
    rng = rng or random.Random()

    app = FastAPI(title="Mock Commission Quote API", docs_url=None, redoc_url=None)

    def check_api_key(supplied: str = Header(default="", alias="api-key")) -> None:
        # compare_digest takes the same time however close a guess is, so timing cannot leak the key.
        if not secrets.compare_digest(supplied.encode(), api_key.encode()):
            raise HTTPException(status_code=401, detail="Missing or invalid API key")

    @app.post("/quotes", dependencies=[Depends(check_api_key)])
    def create_quote(request: QuoteRequest) -> QuoteResponse:
        if rng.random() < failure_rate:
            raise HTTPException(status_code=503, detail="Simulated vendor outage")
        return price(request)

    return app


def app() -> FastAPI:
    """Entry point for: uvicorn vendor_api.main:app --factory"""
    return create_app()
