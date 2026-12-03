"""Our vendor client, against a scripted fake vendor (httpx.MockTransport): no network, no waiting."""

import asyncio
import json
from decimal import Decimal

import httpx
import pytest

from quote_app.schemas import LoanDetails, RiskBand
from quote_app.vendor_client import VendorClient, VendorError, VendorUnavailable

LOAN = LoanDetails(loanAmount=Decimal("250000"), loanTermInMonths=36, riskBand=RiskBand.MEDIUM)
QUOTE = {"quoteId": "q-1", "commissionRate": 0.015, "totalCommission": 3750.0}


class FakeVendor:
    """Answers each request with the next reply: a response, or an exception to raise."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def get_quote(vendor: FakeVendor):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(vendor), base_url="http://vendor") as http:
            return await VendorClient(http, api_key="secret", retry_pause_seconds=0).get_quote(LOAN)

    return asyncio.run(run())


def test_sends_the_api_key_and_the_loan():
    vendor = FakeVendor(httpx.Response(200, json=QUOTE))
    assert get_quote(vendor).quoteId == "q-1"
    request = vendor.requests[0]
    assert request.headers["api-key"] == "secret"
    assert json.loads(request.content) == {"loanAmount": 250000.0, "loanTermInMonths": 36, "riskBand": "MEDIUM"}


def test_temporary_failures_are_retried():
    vendor = FakeVendor(httpx.Response(503), httpx.ReadTimeout("slow"), httpx.Response(200, json=QUOTE))
    assert get_quote(vendor).quoteId == "q-1"
    assert len(vendor.requests) == 3


def test_gives_up_after_three_attempts():
    vendor = FakeVendor(httpx.Response(503), httpx.ConnectError("refused"), httpx.ReadTimeout("slow"))
    with pytest.raises(VendorUnavailable):
        get_quote(vendor)
    assert len(vendor.requests) == 3


@pytest.mark.parametrize("status", [401, 422])
def test_client_errors_are_not_retried(status):
    vendor = FakeVendor(httpx.Response(status))
    with pytest.raises(VendorError) as error:
        get_quote(vendor)
    assert not isinstance(error.value, VendorUnavailable)
    assert len(vendor.requests) == 1


@pytest.mark.parametrize("reply", [httpx.Response(200, text="not json"), httpx.Response(200, json={"quoteId": "q-1"})])
def test_a_reply_that_breaks_the_contract_is_an_error(reply):
    with pytest.raises(VendorError):
        get_quote(FakeVendor(reply))
