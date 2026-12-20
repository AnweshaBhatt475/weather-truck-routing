"""HTTP client helpers with retry/backoff and safe error handling."""

import time
from typing import Any

import requests

BASE_BACKOFF_SECONDS = 0.5


class ExternalAPIError(Exception):
    """Raised when an upstream HTTP API call fails or returns an error status."""


def get_json(
    url: str,
    params: dict[str, Any] | None = None,
    timeout: float = 10,
    retries: int = 3,
) -> Any:
    """Fetch JSON from `url`, retrying on network errors, 429, and 5xx responses."""
    for attempt in range(retries + 1):
        try:
            response = requests.get(url, params=params, timeout=timeout)
        except (requests.Timeout, requests.ConnectionError) as exc:
            if attempt < retries:
                time.sleep(BASE_BACKOFF_SECONDS * (2**attempt))
                continue
            raise ExternalAPIError(
                f"External API request failed after {retries + 1} attempts ({type(exc).__name__})"
            ) from None
        except requests.RequestException as exc:
            raise ExternalAPIError(
                f"External API request failed ({type(exc).__name__})"
            ) from None

        status = response.status_code
        if status == 429 or status >= 500:
            if attempt < retries:
                time.sleep(BASE_BACKOFF_SECONDS * (2**attempt))
                continue
            raise ExternalAPIError(f"External API error: HTTP {status}")

        if 400 <= status < 500:
            raise ExternalAPIError(f"External API client error: HTTP {status}")

        if not response.ok:
            raise ExternalAPIError(f"External API unexpected status: HTTP {status}")

        try:
            return response.json()
        except ValueError:
            raise ExternalAPIError("External API returned invalid JSON") from None

    raise ExternalAPIError("External API request failed")
