"""The vendor client: the api-key header, retries, timeouts and error translation.

The vendor is replaced by ``httpx.MockTransport``, so each test scripts exactly
what the "vendor" does and no network is involved.
"""

import asyncio
import json
from decimal import Decimal

import httpx
import pytest

from quote_app.schemas import LoanDetails, RiskBand
from quote_app.vendor_client import (
    VendorAuthError,
    VendorBadResponse,
    VendorClient,
    VendorRejected,
    VendorTimeout,
    VendorUnavailable,
)

LOAN = LoanDetails(loanAmount=Decimal("250000"), loanTermInMonths=36, riskBand=RiskBand.MEDIUM)
QUOTE = {"quoteId": "q-1", "commissionRate": 0.015, "totalCommission": 3750.0}


class ScriptedVendor:
    """Answers each call with the next scripted item: a Response, or an exception to raise."""

    def __init__(self, *script):
        self.script = list(script)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def get_quote(vendor: ScriptedVendor, max_attempts: int = 3):
    pauses: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        pauses.append(seconds)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(vendor), base_url="http://vendor") as http:
            client = VendorClient(http, api_key="secret-key", max_attempts=max_attempts, sleep=fake_sleep)
            return await client.get_quote(LOAN)

    return asyncio.run(run()), pauses


def test_success_sends_the_api_key_and_the_contract_payload():
    vendor = ScriptedVendor(httpx.Response(200, json=QUOTE))
    quote, pauses = get_quote(vendor)
    assert quote.quoteId == "q-1" and quote.totalCommission == 3750.0
    request = vendor.requests[0]
    assert request.headers["api-key"] == "secret-key"
    assert request.url.path == "/quotes"
    assert json.loads(request.content) == {"loanAmount": 250000.0, "loanTermInMonths": 36, "riskBand": "MEDIUM"}
    assert pauses == []


def test_a_temporary_failure_is_retried_and_then_succeeds():
    vendor = ScriptedVendor(httpx.Response(503), httpx.ReadTimeout("slow"), httpx.Response(200, json=QUOTE))
    quote, pauses = get_quote(vendor)
    assert quote.quoteId == "q-1"
    assert len(vendor.requests) == 3
    assert pauses == [0.2, 0.4]  # the pause doubles between attempts


def test_repeated_server_errors_give_up_as_unavailable():
    vendor = ScriptedVendor(httpx.Response(503), httpx.Response(500), httpx.Response(503))
    with pytest.raises(VendorUnavailable):
        get_quote(vendor)
    assert len(vendor.requests) == 3


def test_repeated_timeouts_give_up_as_timeout():
    vendor = ScriptedVendor(httpx.ReadTimeout("slow"), httpx.ConnectTimeout("slow"))
    with pytest.raises(VendorTimeout):
        get_quote(vendor, max_attempts=2)
    assert len(vendor.requests) == 2


def test_connection_failure_is_unavailable():
    vendor = ScriptedVendor(httpx.ConnectError("refused"))
    with pytest.raises(VendorUnavailable):
        get_quote(vendor, max_attempts=1)


@pytest.mark.parametrize(
    "status, expected", [(401, VendorAuthError), (403, VendorAuthError), (422, VendorRejected), (400, VendorRejected)]
)
def test_client_errors_are_not_retried(status, expected):
    vendor = ScriptedVendor(httpx.Response(status))
    with pytest.raises(expected):
        get_quote(vendor)
    assert len(vendor.requests) == 1


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"quoteId": "q-1"}),
        httpx.Response(200, json={**QUOTE, "totalCommission": -1}),
        httpx.Response(200, json={**QUOTE, "commissionRate": "high"}),
    ],
)
def test_a_response_outside_the_contract_is_a_bad_response(response):
    vendor = ScriptedVendor(response)
    with pytest.raises(VendorBadResponse):
        get_quote(vendor)
    assert len(vendor.requests) == 1
