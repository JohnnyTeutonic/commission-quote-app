"""The shape of a loan request and of a quote. Field names follow the vendor's contract."""

from decimal import Decimal
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, StrictInt


class RiskBand(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class LoanDetails(BaseModel):
    """What the user enters. Checked here before anything is sent to the vendor."""

    model_config = ConfigDict(extra="forbid")  # reject fields we do not expect

    loanAmount: Decimal = Field(gt=0, le=100_000_000, decimal_places=2)
    loanTermInMonths: StrictInt = Field(ge=1, le=480)  # StrictInt: 12.5 is rejected, not rounded
    riskBand: RiskBand


class Quote(BaseModel):
    """The vendor's answer. Parsing it also checks that the vendor kept to the contract."""

    quoteId: str
    commissionRate: float
    totalCommission: float
