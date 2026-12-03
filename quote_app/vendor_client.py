"""Talks to the vendor's Commission Quote API.

Everything vendor-specific lives here: the api-key header, the timeout, the retries,
and turning vendor failures into two exceptions the rest of the app understands.
"""

import asyncio
import logging

import httpx
from pydantic import ValidationError

from quote_app.schemas import LoanDetails, Quote

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 5  # per attempt
MAX_ATTEMPTS = 3  # including the first
RETRY_PAUSE_SECONDS = 0.2  # 0.2 s before the second attempt, 0.4 s before the third


class VendorError(Exception):
    """The vendor could not give us a quote, and trying again will not help."""


class VendorUnavailable(VendorError):
    """The vendor timed out, could not be reached, or had a server error. Worth trying again."""


class VendorClient:
    def __init__(self, http: httpx.AsyncClient, api_key: str, retry_pause_seconds: float = RETRY_PAUSE_SECONDS):
        self.http = http
        self.api_key = api_key
        self.retry_pause_seconds = retry_pause_seconds

    async def get_quote(self, loan: LoanDetails) -> Quote:
        """Ask the vendor for a quote, retrying failures that are likely to be temporary.

        Retrying a POST is safe here only because asking for a quote changes nothing
        at the vendor. If the real vendor stores or charges for quotes, send an
        idempotency key with each request.
        """
        payload = loan.model_dump(mode="json")
        payload["loanAmount"] = float(loan.loanAmount)  # the contract sends the amount as a JSON number

        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                return await self._request(payload)
            except VendorUnavailable as error:
                logger.warning("Vendor attempt %d of %d failed: %s", attempt, MAX_ATTEMPTS, error)
                if attempt == MAX_ATTEMPTS:
                    raise
                await asyncio.sleep(self.retry_pause_seconds * attempt)

    async def _request(self, payload: dict) -> Quote:
        try:
            response = await self.http.post("/quotes", json=payload, headers={"api-key": self.api_key})
        except httpx.TimeoutException as error:
            raise VendorUnavailable("timed out") from error
        except httpx.TransportError as error:
            raise VendorUnavailable("could not connect") from error

        if response.status_code >= 500:
            raise VendorUnavailable(f"HTTP {response.status_code}")
        if response.status_code >= 400:
            # 401 or 403: our api key is wrong. Any other 4xx: we broke the contract.
            # Either way the same request would fail again, so there is no retry.
            raise VendorError(f"HTTP {response.status_code}")
        try:
            return Quote.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise VendorError("the response did not match the contract") from error
