"""Mock vendor Commission Quote API.

Contract:
    POST /quotes
    header   api-key: <key>
    request  {"loanAmount": number, "loanTermInMonths": integer, "riskBand": "LOW"|"MEDIUM"|"HIGH"}
    response {"quoteId": string, "commissionRate": number, "totalCommission": number}

Behaviour:
    401  missing or wrong api-key (checked before anything else)
    422  payload does not match the contract
    503  simulated outage, at random, with probability ``failure_rate``
"""

from __future__ import annotations

import random
import secrets
import uuid
from decimal import Decimal

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictInt

from vendor_api.config import VendorSettings
from vendor_api.pricing import RiskBand, commission_rate, total_commission


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    loanAmount: Decimal = Field(gt=0, le=Decimal("100000000"), decimal_places=2)
    loanTermInMonths: StrictInt = Field(ge=1, le=480)
    riskBand: RiskBand


class QuoteResponse(BaseModel):
    quoteId: str
    commissionRate: float
    totalCommission: float


def create_app(settings: VendorSettings | None = None, rng: random.Random | None = None) -> FastAPI:
    """Build the app. ``settings`` and ``rng`` can be injected by tests."""
    settings = settings or VendorSettings.from_env()
    rng = rng or random.Random()
    app = FastAPI(title="Mock Commission Quote API", docs_url=None, redoc_url=None)

    def require_api_key(api_key: str | None = Header(default=None, alias="api-key")) -> None:
        # compare_digest takes the same time whether the key is nearly right or
        # completely wrong, so response timing does not leak the key.
        supplied = (api_key or "").encode()
        if not secrets.compare_digest(supplied, settings.api_key.encode()):
            raise HTTPException(status_code=401, detail="Missing or invalid API key")

    @app.post("/quotes", response_model=QuoteResponse, dependencies=[Depends(require_api_key)])
    def create_quote(request: QuoteRequest) -> QuoteResponse:
        if rng.random() < settings.failure_rate:
            raise HTTPException(status_code=503, detail="Simulated vendor outage")
        rate = commission_rate(request.riskBand, request.loanTermInMonths)
        return QuoteResponse(
            quoteId=str(uuid.uuid4()),
            commissionRate=float(rate),
            totalCommission=float(total_commission(request.loanAmount, rate)),
        )

    return app


def app() -> FastAPI:
    """Factory for ``uvicorn vendor_api.main:app --factory``."""
    return create_app()
