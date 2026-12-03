"""Settings for the web application, read from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class AppSettings:
    vendor_base_url: str
    vendor_api_key: str
    # Time allowed for one call to the vendor, in seconds.
    vendor_timeout_seconds: float = 5.0
    # Total tries per quote, counting the first one.
    vendor_max_attempts: int = 3

    def __post_init__(self) -> None:
        if not self.vendor_base_url:
            raise ValueError("VENDOR_BASE_URL must be set")
        if not self.vendor_api_key:
            raise ValueError("VENDOR_API_KEY must be set")
        if self.vendor_max_attempts < 1:
            raise ValueError("VENDOR_MAX_ATTEMPTS must be at least 1")

    @classmethod
    def from_env(cls) -> "AppSettings":
        load_dotenv()
        return cls(
            vendor_base_url=os.environ.get("VENDOR_BASE_URL", ""),
            vendor_api_key=os.environ.get("VENDOR_API_KEY", ""),
            vendor_timeout_seconds=float(os.environ.get("VENDOR_TIMEOUT_SECONDS", "5")),
            vendor_max_attempts=int(os.environ.get("VENDOR_MAX_ATTEMPTS", "3")),
        )
