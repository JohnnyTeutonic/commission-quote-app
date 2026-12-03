"""The mock vendor API: authentication, the contract, pricing and simulated failures."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from vendor_api.config import VendorSettings
from vendor_api.main import create_app
from vendor_api.pricing import RiskBand, commission_rate, total_commission

API_KEY = "test-key"
VALID = {"loanAmount": 250000, "loanTermInMonths": 36, "riskBand": "MEDIUM"}


def client(failure_rate: float = 0.0) -> TestClient:
    return TestClient(create_app(VendorSettings(api_key=API_KEY, failure_rate=failure_rate)))


def test_valid_request_returns_a_quote():
    response = client().post("/quotes", json=VALID, headers={"api-key": API_KEY})
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"quoteId", "commissionRate", "totalCommission"}
    assert body["commissionRate"] == 0.015
    assert body["totalCommission"] == 3750.00
    assert body["quoteId"]


def test_each_quote_gets_its_own_id():
    api = client()
    ids = {api.post("/quotes", json=VALID, headers={"api-key": API_KEY}).json()["quoteId"] for _ in range(5)}
    assert len(ids) == 5


@pytest.mark.parametrize("headers", [{}, {"api-key": ""}, {"api-key": "wrong-key"}, {"api-key": API_KEY + "x"}])
def test_missing_or_wrong_api_key_is_rejected(headers):
    response = client().post("/quotes", json=VALID, headers=headers)
    assert response.status_code == 401


def test_api_key_is_checked_before_the_payload():
    # An unauthenticated caller learns nothing about the contract from validation errors.
    response = client().post("/quotes", json={"nonsense": True})
    assert response.status_code == 401


@pytest.mark.parametrize(
    "change",
    [
        {"loanAmount": 0},
        {"loanAmount": -5},
        {"loanAmount": "abc"},
        {"loanAmount": 100.999},
        {"loanTermInMonths": 0},
        {"loanTermInMonths": 12.5},
        {"loanTermInMonths": 481},
        {"riskBand": "EXTREME"},
        {"riskBand": "low"},
        {"unexpected": 1},
    ],
)
def test_payload_outside_the_contract_is_rejected(change):
    response = client().post("/quotes", json={**VALID, **change}, headers={"api-key": API_KEY})
    assert response.status_code == 422


def test_missing_field_is_rejected():
    payload = {k: v for k, v in VALID.items() if k != "riskBand"}
    response = client().post("/quotes", json=payload, headers={"api-key": API_KEY})
    assert response.status_code == 422


def test_simulated_failure_returns_503():
    response = client(failure_rate=1.0).post("/quotes", json=VALID, headers={"api-key": API_KEY})
    assert response.status_code == 503


def test_failures_are_occasional_at_the_default_rate():
    api = TestClient(create_app(VendorSettings(api_key=API_KEY)))
    statuses = [api.post("/quotes", json=VALID, headers={"api-key": API_KEY}).status_code for _ in range(200)]
    assert set(statuses) == {200, 503}
    assert statuses.count(503) < statuses.count(200)


def test_settings_reject_a_missing_key_and_a_bad_failure_rate():
    with pytest.raises(ValueError):
        VendorSettings(api_key="")
    with pytest.raises(ValueError):
        VendorSettings(api_key=API_KEY, failure_rate=1.5)


@pytest.mark.parametrize(
    "band, term, expected",
    [
        (RiskBand.LOW, 12, Decimal("0.0100")),
        (RiskBand.MEDIUM, 60, Decimal("0.0150")),
        (RiskBand.HIGH, 60, Decimal("0.0200")),
        (RiskBand.HIGH, 61, Decimal("0.0225")),
    ],
)
def test_commission_rate(band, term, expected):
    assert commission_rate(band, term) == expected


def test_total_commission_rounds_half_up_to_the_cent():
    assert total_commission(Decimal("100.50"), Decimal("0.0150")) == Decimal("1.51")  # 1.5075
    assert total_commission(Decimal("33.00"), Decimal("0.0150")) == Decimal("0.50")  # 0.495
