"""Client for the vendor Commission Quote API.

Everything about talking to the vendor lives here: the api-key header, timeouts,
retries and the translation of vendor failures into a small set of exceptions.
The rest of the application never sees HTTP details of the vendor.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

import httpx
from pydantic import ValidationError

from quote_app.schemas import LoanDetails, Quote

logger = logging.getLogger(__name__)


class VendorError(Exception):
    """Base class for every failure to get a quote from the vendor."""


class VendorTimeout(VendorError):
    """The vendor did not answer in time, on every attempt."""


class VendorUnavailable(VendorError):
    """The vendor could not be reached or kept returning server errors."""


class VendorAuthError(VendorError):
    """The vendor rejected our API key. A configuration fault on our side."""


class VendorRejected(VendorError):
    """The vendor refused the request as invalid (a 4xx other than auth)."""


class VendorBadResponse(VendorError):
    """The vendor answered 200 with a body that does not match the contract."""


class VendorClient:
    def __init__(
        self,
        http: httpx.AsyncClient,
        api_key: str,
        max_attempts: int = 3,
        backoff_seconds: float = 0.2,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._http = http
        self._api_key = api_key
        self._max_attempts = max_attempts
        self._backoff_seconds = backoff_seconds
        self._sleep = sleep

    async def get_quote(self, loan: LoanDetails) -> Quote:
        """Request a quote, retrying failures that are likely to be temporary.

        Timeouts, connection errors and 5xx responses are retried with a short,
        doubling pause. 4xx responses are not: the same request would fail again.
        Retrying a POST is safe here because generating a quote changes nothing
        at the vendor; if that stops being true, send an idempotency key.
        """
        payload = loan.model_dump(mode="json")
        # JSON has no decimal type; send the amount as a number, as the contract shows.
        payload["loanAmount"] = float(loan.loanAmount)

        last_error: VendorError = VendorUnavailable("The vendor was not called")
        for attempt in range(1, self._max_attempts + 1):
            try:
                return await self._request_once(payload)
            except (VendorTimeout, VendorUnavailable) as error:
                last_error = error
                logger.warning("Vendor attempt %d of %d failed: %s", attempt, self._max_attempts, error)
                if attempt < self._max_attempts:
                    await self._sleep(self._backoff_seconds * 2 ** (attempt - 1))
        raise last_error

    async def _request_once(self, payload: dict) -> Quote:
        try:
            response = await self._http.post("/quotes", json=payload, headers={"api-key": self._api_key})
        except httpx.TimeoutException as error:
            raise VendorTimeout("The vendor did not respond in time") from error
        except httpx.TransportError as error:
            raise VendorUnavailable("The vendor could not be reached") from error

        status = response.status_code
        if status in (401, 403):
            raise VendorAuthError(f"The vendor rejected our credentials (HTTP {status})")
        if status >= 500:
            raise VendorUnavailable(f"The vendor returned HTTP {status}")
        if status >= 400:
            raise VendorRejected(f"The vendor rejected the request (HTTP {status})")
        try:
            return Quote.model_validate(response.json())
        except (ValueError, ValidationError) as error:
            raise VendorBadResponse("The vendor's response did not match the contract") from error
