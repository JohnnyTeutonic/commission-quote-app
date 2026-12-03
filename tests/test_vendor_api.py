"""The mock vendor: the api key, the contract, pricing and random failures."""

import pytest
from fastapi.testclient import TestClient

from vendor_api.main import create_app

KEY = "test-key"
LOAN = {"loanAmount": 250000, "loanTermInMonths": 36, "riskBand": "MEDIUM"}


def vendor(failure_rate: float = 0.0) -> TestClient:
    return TestClient(create_app(api_key=KEY, failure_rate=failure_rate))


def quote(loan: dict) -> dict:
    response = vendor().post("/quotes", json=loan, headers={"api-key": KEY})
    assert response.status_code == 200
    return response.json()


def test_valid_request_returns_a_quote():
    body = quote(LOAN)
    assert body["commissionRate"] == 0.015
    assert body["totalCommission"] == 3750.0
    assert body["quoteId"]


@pytest.mark.parametrize("headers", [{}, {"api-key": "wrong-key"}])
def test_missing_or_wrong_api_key_is_rejected(headers):
    assert vendor().post("/quotes", json=LOAN, headers=headers).status_code == 401


def test_api_key_is_checked_before_the_request_body():
    # Someone without the key learns nothing about the contract from validation errors.
    assert vendor().post("/quotes", json={"nonsense": True}).status_code == 401


@pytest.mark.parametrize("change", [{"loanAmount": -5}, {"loanTermInMonths": 12.5}, {"riskBand": "EXTREME"}])
def test_request_outside_the_contract_is_rejected(change):
    response = vendor().post("/quotes", json={**LOAN, **change}, headers={"api-key": KEY})
    assert response.status_code == 422


def test_loans_over_five_years_cost_more():
    assert quote({**LOAN, "riskBand": "HIGH", "loanTermInMonths": 60})["commissionRate"] == 0.02
    assert quote({**LOAN, "riskBand": "HIGH", "loanTermInMonths": 61})["commissionRate"] == 0.0225


def test_total_is_rounded_to_the_cent():
    # 100.50 x 1.5% = 1.5075, which rounds up to 1.51.
    assert quote({**LOAN, "loanAmount": 100.50})["totalCommission"] == 1.51


def test_random_failures_return_503():
    response = vendor(failure_rate=1.0).post("/quotes", json=LOAN, headers={"api-key": KEY})
    assert response.status_code == 503


def test_an_empty_api_key_is_refused_at_start_up():
    with pytest.raises(ValueError):
        create_app(api_key="")
