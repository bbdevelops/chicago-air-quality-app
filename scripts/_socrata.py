"""
scripts/_socrata.py — Shared Socrata API client setup and token loading.

Provides the common infrastructure used by both Socrata extractors:
  - Token validation (catches placeholder values from .env.example)
  - Client creation with optional HTTP Basic Auth
  - Config loading for the [socrata] section
  - Retrying transient API failures (``get_with_retry``)
"""

from __future__ import annotations

import logging
import os
import random
import time
from collections.abc import Callable
from typing import Any

import requests
from _common import PROJECT_ROOT, get_config_section
from dotenv import load_dotenv
from sodapy import Socrata

log = logging.getLogger(__name__)

# Statuses worth retrying: rate limiting and server-side/gateway failures.
# Anything else (400 bad $select column, 401/403 auth, 404) is permanent and must
# surface immediately so the extractors' column/auth fallbacks can handle it.
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})


def load_socrata_config() -> dict[str, str | int]:
    """Read the [socrata] section from config.ini and return a plain dict."""
    cfg = get_config_section("socrata")
    return {
        "domain": cfg["domain"],
        "complaints_dataset_id": cfg["complaints_dataset_id"],
        "openair_dataset_id": cfg["openair_dataset_id"],
        "batch_size": int(cfg["batch_size"]),
        "cache_max_age_hours": int(cfg["cache_max_age_hours"]),
        "start_date": cfg["start_date"],
        "app_token_env_var": cfg["app_token_env_var"],
        "app_secret_env_var": cfg["app_secret_env_var"],
    }


def load_token(
    token_env_var: str,
    secret_env_var: str,
) -> tuple[str | None, str | None]:
    """Load and validate a Socrata API token from .env.

    Returns (app_token, app_secret).  Both are None if the token is missing
    or is a placeholder value from .env.example.
    """
    load_dotenv(PROJECT_ROOT / ".env")
    app_token = os.getenv(token_env_var)
    app_secret = os.getenv(secret_env_var)

    if not app_token or app_token.startswith(("PASTE", "YOUR")):
        log.warning(
            "No valid %s found in .env — API requests will be throttled to "
            "1 000/hr.  Register a free token at:\n"
            "  https://data.cityofchicago.org/profile/edit/developer",
            token_env_var,
        )
        return None, None

    return app_token, app_secret


def make_client(
    domain: str,
    app_token: str | None,
    app_secret: str | None,
    timeout: int = 60,
) -> Socrata:
    """Create a Socrata client with optional HTTP Basic Auth.

    Per the Socrata docs:
      - app_token  → sent as X-App-Token header (Key ID / public)
      - app_secret → used with app_token for HTTP Basic Auth (Key Secret)
    """
    if app_token and app_secret:
        return Socrata(
            domain, app_token,
            username=app_token, password=app_secret,
            timeout=timeout,
        )
    return Socrata(domain, app_token, timeout=timeout)


def _retry_reason(exc: Exception) -> tuple[bool, float | None]:
    """(is the failure transient?, server-requested delay from Retry-After in seconds)."""
    if isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
        return True, None
    if isinstance(exc, requests.exceptions.HTTPError):
        response = exc.response
        if response is None or response.status_code not in RETRYABLE_STATUS:
            return False, None
        retry_after = response.headers.get("Retry-After")
        try:
            return True, float(retry_after) if retry_after is not None else None
        except ValueError:  # an HTTP-date instead of seconds: fall back to backoff
            return True, None
    return False, None


def get_with_retry(
    client: Socrata,
    dataset_id: str,
    *,
    attempts: int = 5,
    base_delay: float = 2.0,
    max_delay: float = 60.0,
    sleep: Callable[[float], None] | None = None,
    **params: Any,
) -> list[dict]:
    """``client.get(dataset_id, **params)``, retrying transient failures with exponential backoff.

    Retries HTTP 429/500/502/503/504, connection errors and timeouts. Waits
    ``base_delay * 2**(n-1)`` seconds (plus up to 1 s jitter, capped at ``max_delay``) before
    retry n, or the server's ``Retry-After`` when it sends one. Permanent errors (e.g. 400, 401)
    and the last transient failure are re-raised unchanged.
    """
    for attempt in range(1, attempts + 1):
        try:
            return client.get(dataset_id, **params)
        except Exception as exc:  # noqa: BLE001 - classified below; non-transient errors re-raise
            transient, retry_after = _retry_reason(exc)
            if not transient or attempt == attempts:
                raise
            if retry_after is not None:
                delay = min(max_delay, max(0.0, retry_after))
            else:
                delay = min(max_delay, base_delay * 2 ** (attempt - 1) + random.uniform(0, 1))
            log.warning(
                "Socrata request failed (%s); retry %d/%d in %.1f s",
                exc, attempt, attempts - 1, delay,
            )
            (sleep or time.sleep)(delay)
    raise AssertionError("unreachable")  # pragma: no cover - the loop always returns or raises
