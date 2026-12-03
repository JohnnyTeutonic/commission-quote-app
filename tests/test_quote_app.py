"""Our backend: input checks, error messages, and the whole path to the mock vendor."""

import random

import httpx
import pytest
from fastapi.testclient import TestClient

from quote_app.main import create_app
from quote_app.vendor_client import VendorClient
from vendor_api.main import create_app as create_vendor

KEY = "test-key"
LOAN = {"loanAmount": 250000, "loanTermInMonths": 36, "riskBand": "MEDIUM"}


def app_with_vendor(failure_rate: float = 0.0, key: str = KEY) -> TestClient:
    """Our app wired to the real mock vendor, in memory: no servers, no network."""
    vendor = create_vendor(api_key=KEY, failure_rate=failure_rate, rng=random.Random(0))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=vendor), base_url="http://vendor")
    return TestClient(create_app(VendorClient(http, api_key=key, retry_pause_seconds=0)))


class UncalledVendor:
    """Fails the test if the app calls the vendor."""

    async def get_quote(self, loan):
        raise AssertionError("the vendor should not have been called")


def test_a_valid_loan_gets_a_quote():
    with app_with_vendor() as client:
        response = client.post("/api/quotes", json=LOAN)
    assert response.status_code == 200
    assert response.json()["totalCommission"] == 3750.0


@pytest.mark.parametrize(
    "change, field",
    [
        ({"loanAmount": 0}, "loanAmount"),
        ({"loanAmount": "lots"}, "loanAmount"),
        ({"loanAmount": 10.001}, "loanAmount"),
        ({"loanTermInMonths": 1.5}, "loanTermInMonths"),
        ({"loanTermInMonths": 9999}, "loanTermInMonths"),
        ({"riskBand": "EXTREME"}, "riskBand"),
    ],
)
def test_invalid_input_is_rejected_before_the_vendor_is_called(change, field):
    with TestClient(create_app(UncalledVendor())) as client:
        response = client.post("/api/quotes", json={**LOAN, **change})
    assert response.status_code == 422
    assert field in response.json()["error"]["fields"]


def test_vendor_down_asks_the_user_to_try_again():
    with app_with_vendor(failure_rate=1.0) as client:
        response = client.post("/api/quotes", json=LOAN)
    assert response.status_code == 503
    assert "try again" in response.json()["error"]["message"]


def test_wrong_api_key_gives_a_generic_message_that_leaks_nothing():
    with app_with_vendor(key="wrong-key") as client:
        response = client.post("/api/quotes", json=LOAN)
    assert response.status_code == 502
    assert "contact support" in response.json()["error"]["message"]
    assert "401" not in response.text and "api-key" not in response.text.lower()


def test_retries_ride_out_an_unreliable_vendor():
    # Each call fails 20% of the time; with three attempts a quote fails under 1% of the time.
    with app_with_vendor(failure_rate=0.2) as client:
        statuses = [client.post("/api/quotes", json=LOAN).status_code for _ in range(50)]
    assert statuses.count(200) >= 48


def test_the_page_is_served():
    with TestClient(create_app(UncalledVendor())) as client:
        assert "Generate Quote" in client.get("/").text
