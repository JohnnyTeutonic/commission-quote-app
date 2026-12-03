"""The web application's API: input validation, error reporting and the full path to the vendor."""

import httpx
import pytest
from fastapi.testclient import TestClient

from quote_app.main import create_app
from quote_app.schemas import Quote
from quote_app.vendor_client import (
    VendorAuthError,
    VendorBadResponse,
    VendorClient,
    VendorRejected,
    VendorTimeout,
    VendorUnavailable,
)
from vendor_api.config import VendorSettings
from vendor_api.main import create_app as create_vendor_app

VALID = {"loanAmount": 250000, "loanTermInMonths": 36, "riskBand": "MEDIUM"}
VENDOR_KEY = "integration-key"


class StubVendor:
    """Stands in for VendorClient: returns a quote, or raises the given error."""

    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls = 0

    async def get_quote(self, loan):
        self.calls += 1
        if self.error:
            raise self.error
        return Quote(quoteId="q-1", commissionRate=0.015, totalCommission=3750.0)


def app_with(vendor) -> TestClient:
    return TestClient(create_app(vendor_client=vendor))


def test_valid_loan_returns_the_quote():
    with app_with(StubVendor()) as client:
        response = client.post("/api/quotes", json=VALID)
    assert response.status_code == 200
    assert response.json() == {"quoteId": "q-1", "commissionRate": 0.015, "totalCommission": 3750.0}


@pytest.mark.parametrize(
    "change, field",
    [
        ({"loanAmount": 0}, "loanAmount"),
        ({"loanAmount": -1}, "loanAmount"),
        ({"loanAmount": "lots"}, "loanAmount"),
        ({"loanAmount": 10.001}, "loanAmount"),
        ({"loanAmount": 1e12}, "loanAmount"),
        ({"loanTermInMonths": 0}, "loanTermInMonths"),
        ({"loanTermInMonths": 1.5}, "loanTermInMonths"),
        ({"loanTermInMonths": 9999}, "loanTermInMonths"),
        ({"riskBand": "EXTREME"}, "riskBand"),
        ({"riskBand": None}, "riskBand"),
    ],
)
def test_invalid_input_is_rejected_without_calling_the_vendor(change, field):
    vendor = StubVendor()
    with app_with(vendor) as client:
        response = client.post("/api/quotes", json={**VALID, **change})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "invalid_request"
    assert field in error["fields"]
    assert vendor.calls == 0


def test_missing_body_is_rejected():
    with app_with(StubVendor()) as client:
        response = client.post("/api/quotes")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_request"


@pytest.mark.parametrize(
    "error, status, code",
    [
        (VendorTimeout("slow"), 504, "vendor_timeout"),
        (VendorUnavailable("HTTP 503"), 502, "vendor_unavailable"),
        (VendorAuthError("HTTP 401 for key abc"), 502, "vendor_error"),
        (VendorRejected("HTTP 422"), 502, "vendor_error"),
        (VendorBadResponse("contract"), 502, "vendor_error"),
    ],
)
def test_vendor_failures_are_reported_without_leaking_details(error, status, code):
    with app_with(StubVendor(error)) as client:
        response = client.post("/api/quotes", json=VALID)
    assert response.status_code == status
    body = response.json()
    assert body["error"]["code"] == code
    # The browser gets a plain message, never the vendor's status or our key.
    assert str(error) not in response.text
    assert "401" not in response.text and "api-key" not in response.text.lower()


def test_health_check_and_front_end_are_served():
    with app_with(StubVendor()) as client:
        assert client.get("/healthz").json() == {"status": "ok"}
        page = client.get("/")
        assert page.status_code == 200 and "Generate Quote" in page.text
        assert client.get("/app.js").status_code == 200


# --- Integration: the real VendorClient talking to the real mock vendor, in memory. ---


def app_wired_to_vendor(failure_rate: float, client_key: str = VENDOR_KEY, max_attempts: int = 3) -> TestClient:
    vendor_app = create_vendor_app(VendorSettings(api_key=VENDOR_KEY, failure_rate=failure_rate))
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=vendor_app), base_url="http://vendor")

    async def no_sleep(seconds: float) -> None:
        return None

    vendor_client = VendorClient(http, api_key=client_key, max_attempts=max_attempts, sleep=no_sleep)
    return TestClient(create_app(vendor_client=vendor_client))


def test_end_to_end_quote():
    with app_wired_to_vendor(failure_rate=0.0) as client:
        response = client.post("/api/quotes", json={"loanAmount": 100000.50, "loanTermInMonths": 72, "riskBand": "HIGH"})
    assert response.status_code == 200
    body = response.json()
    assert body["commissionRate"] == 0.0225
    assert body["totalCommission"] == 2250.01
    assert body["quoteId"]


def test_end_to_end_when_the_vendor_is_down():
    with app_wired_to_vendor(failure_rate=1.0) as client:
        response = client.post("/api/quotes", json=VALID)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "vendor_unavailable"


def test_end_to_end_with_a_wrong_api_key():
    with app_wired_to_vendor(failure_rate=0.0, client_key="wrong-key") as client:
        response = client.post("/api/quotes", json=VALID)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "vendor_error"


def test_retries_ride_out_an_unreliable_vendor():
    # Each attempt fails 20% of the time; six attempts all fail about 6 times in 100,000.
    with app_wired_to_vendor(failure_rate=0.2, max_attempts=6) as client:
        statuses = [client.post("/api/quotes", json=VALID).status_code for _ in range(50)]
    assert statuses.count(200) >= 49
