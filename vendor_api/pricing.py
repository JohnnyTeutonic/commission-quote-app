"""Commission calculation for the mock vendor.

The real vendor's pricing rules are unknown, so these are placeholders. They are
deterministic, which keeps the mock predictable to develop and test against.
Money is calculated in ``Decimal`` and rounded once, to whole cents.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from enum import Enum


class RiskBand(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


BASE_RATES: dict[RiskBand, Decimal] = {
    RiskBand.LOW: Decimal("0.0100"),
    RiskBand.MEDIUM: Decimal("0.0150"),
    RiskBand.HIGH: Decimal("0.0200"),
}

# Loans longer than five years attract a small extra loading.
LONG_TERM_THRESHOLD_MONTHS = 60
LONG_TERM_LOADING = Decimal("0.0025")

CENT = Decimal("0.01")


def commission_rate(risk_band: RiskBand, loan_term_in_months: int) -> Decimal:
    rate = BASE_RATES[risk_band]
    if loan_term_in_months > LONG_TERM_THRESHOLD_MONTHS:
        rate += LONG_TERM_LOADING
    return rate


def total_commission(loan_amount: Decimal, rate: Decimal) -> Decimal:
    return (loan_amount * rate).quantize(CENT, rounding=ROUND_HALF_UP)
