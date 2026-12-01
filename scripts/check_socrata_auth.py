"""
check_socrata_auth.py
---------------------
Check the Socrata credentials in .env (or the environment) against the live API.

Purpose: tell which credentials work, and which exact credentials a run uses, without ever
         printing a secret. Each check is a read-only, 1-row GET of the complaints dataset.
Inputs:  SOCRATA_APP_TOKEN, SOCRATA_API_KEY_ID, SOCRATA_API_KEY_SECRET (and the legacy
         SOCRATA_APP_SECRET, if still set) via scripts/_socrata.load_credentials.
Outputs: one line per check (HTTP status, Socrata's message) and fingerprints. Exit code 1
         if the configured combination fails (always 0 with --ci).
Used by: you (locally), and the Daily Data Update workflow (``--ci``) before the pipeline.

Usage:
  python scripts/check_socrata_auth.py        # also shows the first/last 4 characters of the
                                              # app token and key ID, to match Developer Settings
  python scripts/check_socrata_auth.py --ci   # fingerprints only; problems become run warnings

Fingerprints are the first 8 hex characters of SHA-256: equal fingerprints mean equal values,
so you can compare CI's line with your local one.
"""

from __future__ import annotations

import argparse
import os
import sys

import requests
from _common import setup_logging
from _socrata import (
    LEGACY_SECRET_ENV_VAR,
    SocrataCredentials,
    clean_credential,
    fingerprint,
    load_credentials,
    load_socrata_config,
    warn_on_run,
)

log = setup_logging(__name__)


def _peek(value: str) -> str:
    """First and last 4 characters (for app tokens and key IDs only, never for secrets)."""
    return f"{value[:4]}...{value[-4:]}" if len(value) > 8 else "(short)"


def _check(url: str, *, token: str | None = None, basic: tuple[str, str] | None = None) -> tuple[bool, str]:
    headers = {"X-App-Token": token} if token else {}
    try:
        response = requests.get(url, params={"$limit": 1}, headers=headers, auth=basic, timeout=30)
    except requests.RequestException as exc:
        return False, f"request failed: {type(exc).__name__}"
    if response.ok:
        return True, f"{response.status_code} OK"
    try:
        message = response.json().get("message", "")
    except ValueError:
        message = response.text[:120]
    return False, f"{response.status_code} {message}".strip()


def run_checks(creds: SocrataCredentials, legacy_secret: str | None, url: str) -> list[tuple[str, bool, str, bool]]:
    """(label, passed, detail, is_the_configured_combination) for each applicable check."""
    key = (creds.api_key_id, creds.api_key_secret) if creds.has_api_key else None
    checks: list[tuple[str, bool, str, bool]] = []
    if creds.app_token:
        checks.append(("app token only (X-App-Token)", *_check(url, token=creds.app_token), not key))
    if key:
        checks.append(("API key only (Basic auth)", *_check(url, basic=key), not creds.app_token))
    if key and creds.app_token:
        checks.append(("API key + app token (what the pipeline sends)", *_check(url, token=creds.app_token, basic=key), True))
    if not key and not creds.app_token:
        checks.append(("no credentials (anonymous)", *_check(url), True))
    if legacy_secret and creds.app_token:
        ok, detail = _check(url, basic=(creds.app_token, legacy_secret))
        checks.append((f"legacy: app token + {LEGACY_SECRET_ENV_VAR} as Basic auth (not used any more)", ok, detail, False))
    return checks


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check Socrata credentials against the live API (read-only).")
    parser.add_argument("--ci", action="store_true", help="fingerprints only; never fail (problems become warnings)")
    args = parser.parse_args(argv)

    cfg = load_socrata_config()
    creds = load_credentials(cfg)
    legacy_secret = clean_credential(os.getenv(LEGACY_SECRET_ENV_VAR))
    url = f"https://{cfg['domain']}/resource/{cfg['complaints_dataset_id']}.json"

    print(f"Credentials: {creds.describe()}")
    if creds.has_api_key:
        print(f"  API key secret #{fingerprint(creds.api_key_secret)}")
    if not args.ci:
        if creds.app_token:
            print(f"  app token {_peek(creds.app_token)}   (Developer Settings -> App Tokens)")
        if creds.api_key_id:
            print(f"  API key ID {_peek(creds.api_key_id)}  (Developer Settings -> API Keys)")

    configured_ok = True
    for label, ok, detail, configured in run_checks(creds, legacy_secret, url):
        print(f"  [{'ok' if ok else 'FAIL'}] {label}: {detail}")
        if configured and not ok:
            configured_ok = False
            warn_on_run(f"Socrata credential check failed: {label}: {detail}")
    if not creds.has_api_key:
        print(f"  (no API key configured: set {cfg['api_key_id_env_var']} and {cfg['api_key_secret_env_var']})")
    return 0 if (configured_ok or args.ci) else 1


if __name__ == "__main__":
    sys.exit(main())
