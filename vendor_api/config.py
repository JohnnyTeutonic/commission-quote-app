"""Settings for the mock vendor API, read from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class VendorSettings:
    api_key: str
    # Probability (0 to 1) that a valid, authenticated request fails with a 503.
    failure_rate: float = 0.2

    def __post_init__(self) -> None:
        if not self.api_key:
            raise ValueError("VENDOR_API_KEY must be set")
        if not 0.0 <= self.failure_rate <= 1.0:
            raise ValueError("VENDOR_FAILURE_RATE must be between 0 and 1")

    @classmethod
    def from_env(cls) -> "VendorSettings":
        load_dotenv()
        return cls(
            api_key=os.environ.get("VENDOR_API_KEY", ""),
            failure_rate=float(os.environ.get("VENDOR_FAILURE_RATE", "0.2")),
        )
