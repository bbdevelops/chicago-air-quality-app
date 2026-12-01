"""
scripts/_socrata.py — Shared Socrata API client setup, credentials and retries.

Provides the common infrastructure used by both Socrata extractors:
  - Credentials (``load_credentials``): an **app token** and an optional **API key**.
  - Client creation (``make_client``) and the first request with fallbacks (``connect``)
  - Config loading for the [socrata] section
  - Retrying transient API failures (``get_with_retry``)

Two different credentials, per https://dev.socrata.com/docs/authentication.html:
  - App token (Developer Settings → App Tokens): sent as the ``X-App-Token`` header. It identifies
    the application and lifts the shared anonymous throttling pool. Its "secret token" is only for
    OAuth and is NOT a password.
  - API key (Developer Settings → API Keys): a key ID and key secret used as the HTTP Basic
    username and password. Socrata: "For non-interactive applications, we only support HTTP Basic
    Authentication" and "We recommend using API keys!". Its sample request sends both headers.
"""

from __future__ import annotations

import hashlib
import logging
import os
import random
import re
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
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
        "api_key_id_env_var": cfg["api_key_id_env_var"],
        "api_key_secret_env_var": cfg["api_key_secret_env_var"],
    }


# The old setting: an app token's OAuth "secret token", wrongly used as a Basic-auth password
# (every run got "403 Invalid username or password"). No longer read.
LEGACY_SECRET_ENV_VAR = "SOCRATA_APP_SECRET"
DEVELOPER_SETTINGS_URL = "https://data.cityofchicago.org/profile/edit/developer"


def fingerprint(value: str) -> str:
    """Short, non-reversible id for a credential (first 8 hex chars of SHA-256), safe to log."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


@dataclass(frozen=True)
class SocrataCredentials:
    """An app token (X-App-Token) and an optional API key (HTTP Basic). Any part may be missing."""

    app_token: str | None = None
    api_key_id: str | None = None
    api_key_secret: str | None = None

    @property
    def has_api_key(self) -> bool:
        return bool(self.api_key_id and self.api_key_secret)

    def without_api_key(self) -> SocrataCredentials:
        return replace(self, api_key_id=None, api_key_secret=None)

    def without_app_token(self) -> SocrataCredentials:
        return replace(self, app_token=None)

    def describe(self) -> str:
        """What will be sent, with fingerprints only (for logs, including public CI logs)."""
        parts = []
        if self.has_api_key:
            parts.append(f"API key #{fingerprint(self.api_key_id)} (Basic auth)")
        if self.app_token:
            parts.append(f"app token #{fingerprint(self.app_token)} (X-App-Token)")
        if not parts:
            return "no credentials (anonymous, shared throttling pool)"
        text = " + ".join(parts)
        return text if self.has_api_key else f"{text}; no API key configured"


def clean_credential(value: str | None) -> str | None:
    """None for missing, blank or .env.example placeholder values."""
    value = (value or "").strip()
    return value if value and not value.startswith(("PASTE", "YOUR")) else None


def load_credentials(cfg: dict | None = None) -> SocrataCredentials:
    """Load the app token and API key from the environment / .env (placeholders count as missing)."""
    cfg = cfg or load_socrata_config()
    load_dotenv(PROJECT_ROOT / ".env")
    token_var, id_var, secret_var = cfg["app_token_env_var"], cfg["api_key_id_env_var"], cfg["api_key_secret_env_var"]
    app_token = clean_credential(os.getenv(token_var))
    key_id = clean_credential(os.getenv(id_var))
    key_secret = clean_credential(os.getenv(secret_var))

    if not app_token:
        log.warning(
            "No valid %s found — requests without an app token share an IP-based throttling pool. "
            "Create one under App Tokens at %s", token_var, DEVELOPER_SETTINGS_URL,
        )
    if bool(key_id) != bool(key_secret):
        log.warning("Only one of %s / %s is set; ignoring the API key.", id_var, secret_var)
        key_id = key_secret = None
    if clean_credential(os.getenv(LEGACY_SECRET_ENV_VAR)):
        log.info(
            "%s is set but no longer used: it is an app token's OAuth secret, not a Basic-auth password. "
            "Set %s and %s (an API key from Developer Settings -> API Keys) instead.",
            LEGACY_SECRET_ENV_VAR, id_var, secret_var,
        )
    return SocrataCredentials(app_token, key_id, key_secret)


def make_client(domain: str, creds: SocrataCredentials, timeout: int = 60) -> Socrata:
    """A sodapy client sending the app token as X-App-Token and, when configured, the API key as Basic auth."""
    if creds.has_api_key:
        return Socrata(
            domain, creds.app_token,
            username=creds.api_key_id, password=creds.api_key_secret,
            timeout=timeout,
        )
    return Socrata(domain, creds.app_token, timeout=timeout)


def warn_on_run(message: str) -> None:
    """Log a warning; on GitHub Actions also add a warning annotation, so it shows on the run page."""
    log.warning(message)
    if os.getenv("GITHUB_ACTIONS") == "true":
        one_line = re.sub(r"\s+", " ", message)  # an annotation is a single workflow-command line
        print(f"::warning title=Socrata credentials::{one_line}", flush=True)


def _auth_rejection(exc: Exception) -> str | None:
    """Which credential Socrata rejected: "api_key" (Basic auth), "app_token", or None (not an auth error)."""
    if not isinstance(exc, requests.exceptions.HTTPError) or exc.response is None:
        return None
    if exc.response.status_code not in (401, 403):
        return None
    text = f"{exc} {exc.response.text or ''}".lower()
    if "app_token" in text or "app token" in text:
        return "app_token"
    if "username" in text or "password" in text or exc.response.status_code == 401:
        return "api_key"
    return None


def _one_line(exc: Exception) -> str:
    return re.sub(r"\s+", " ", str(exc)).strip()


def connect(
    domain: str,
    creds: SocrataCredentials,
    fetch_first_page: Callable[[Socrata], list[dict]],
) -> tuple[Socrata, list[dict]]:
    """Open a client and fetch the first page, dropping a credential only if Socrata rejects it.

    Tries everything configured first. If the API key is rejected, warns and continues with the app token;
    if the app token is rejected, warns and continues without it (the data still updates; the warning shows
    on the GitHub run). Combinations that were never configured are not tried, so a run with valid
    credentials makes exactly one first request. Other errors propagate (``get_with_retry`` already retried
    transient ones). Returns the open client (for pagination) and the first page.
    """
    log.info("Socrata auth: %s", creds.describe())
    current = creds
    while True:
        client = make_client(domain, current)
        try:
            return client, fetch_first_page(client)
        except Exception as exc:
            rejected = _auth_rejection(exc)
            client.close()
            if rejected == "api_key" and current.has_api_key:
                warn_on_run(
                    f"Socrata rejected the API key #{fingerprint(current.api_key_id)} ({_one_line(exc)}); "
                    "continuing with the app token only. Check SOCRATA_API_KEY_ID / SOCRATA_API_KEY_SECRET."
                )
                current = current.without_api_key()
            elif rejected == "app_token" and current.app_token:
                warn_on_run(
                    f"Socrata rejected the app token #{fingerprint(current.app_token)} ({_one_line(exc)}); "
                    "continuing without it (shared throttling pool). Check SOCRATA_APP_TOKEN."
                )
                current = current.without_app_token()
            else:
                raise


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
