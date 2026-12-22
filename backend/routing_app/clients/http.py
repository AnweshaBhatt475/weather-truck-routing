"""HTTP client helpers with retry/backoff and safe error handling."""

import time
from typing import Any
from urllib.parse import urlparse

import requests

BASE_BACKOFF_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 5.0


class ExternalAPIError(Exception):
    """Raised when an upstream HTTP API call fails or returns an error status."""


def _retry_delay(attempt: int, response: requests.Response | None = None) -> float:
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return min(MAX_RETRY_AFTER_SECONDS, max(0.0, float(retry_after)))
            except ValueError:
                pass
    return BASE_BACKOFF_SECONDS * (2**attempt)


def get_json(
    url: str,
    params: dict[str, Any] | None = None,
    timeout: float = 10,
    retries: int = 3,
    retry_on_429: bool = True,
) -> Any:
    """Fetch JSON from `url`, retrying on network errors, 429, and 5xx responses."""
    host = urlparse(url).netloc or "external API"
    for attempt in range(retries + 1):
        try:
            response = requests.get(url, params=params, timeout=timeout)
        except (requests.Timeout, requests.ConnectionError) as exc:
            if attempt < retries:
                time.sleep(BASE_BACKOFF_SECONDS * (2**attempt))
                continue
            raise ExternalAPIError(
                f"{host} request failed after {retries + 1} attempts ({type(exc).__name__})"
            ) from None
        except requests.RequestException as exc:
            raise ExternalAPIError(
                f"{host} request failed ({type(exc).__name__})"
            ) from None

        status = response.status_code
        if status == 429 and not retry_on_429:
            raise ExternalAPIError(f"External API error ({host}): HTTP 429")
        if status == 429 or status >= 500:
            if attempt < retries:
                time.sleep(_retry_delay(attempt, response))
                continue
            raise ExternalAPIError(f"External API error ({host}): HTTP {status}")

        if 400 <= status < 500:
            raise ExternalAPIError(f"External API client error ({host}): HTTP {status}")

        if not response.ok:
            raise ExternalAPIError(f"External API unexpected status ({host}): HTTP {status}")

        try:
            return response.json()
        except ValueError:
            raise ExternalAPIError(f"{host} returned invalid JSON") from None

    raise ExternalAPIError(f"{host} request failed")
