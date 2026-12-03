"""Request and response models for the web application.

Field names follow the vendor contract, so a quote reads the same in the
browser, in this backend and at the vendor.
"""

from __future__ import annotations

from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, StrictInt

MAX_LOAN_AMOUNT = Decimal("100000000")
MAX_TERM_MONTHS = 480


class RiskBand(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class LoanDetails(BaseModel):
    """What the user enters. Validated here before anything is sent to the vendor."""

    model_config = ConfigDict(extra="forbid")

    loanAmount: Decimal = Field(gt=0, le=MAX_LOAN_AMOUNT, decimal_places=2)
    loanTermInMonths: StrictInt = Field(ge=1, le=MAX_TERM_MONTHS)
    riskBand: RiskBand


class Quote(BaseModel):
    """The vendor's answer. Also used to check that the vendor kept to the contract."""

    quoteId: str = Field(min_length=1)
    commissionRate: float = Field(ge=0)
    totalCommission: float = Field(ge=0)
