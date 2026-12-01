import json
import logging
import types
from pathlib import Path

import _socrata  # the module object the extractors import (scripts/ is on sys.path)
import pytest
import requests
from _socrata import SocrataCredentials, connect, fingerprint, get_with_retry, load_credentials, make_client

from scripts._common import cache_is_fresh

CFG = _socrata.load_socrata_config()
CREDENTIAL_VARS = ("SOCRATA_APP_TOKEN", "SOCRATA_API_KEY_ID", "SOCRATA_API_KEY_SECRET", "SOCRATA_APP_SECRET")


def test_cache_is_fresh(tmp_path: Path) -> None:
    # Test that cache_is_fresh returns False for missing files
    test_file = tmp_path / "test.csv"
    assert not cache_is_fresh(test_file, max_age_hours=24)

    # Test that cache_is_fresh returns True for newly created files
    test_file.touch()
    assert cache_is_fresh(test_file, max_age_hours=24)


# ── Credentials: app token (X-App-Token) + optional API key (HTTP Basic) ──
@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch):
    """Set exactly these credential variables; the real .env is never read."""
    monkeypatch.setattr(_socrata, "load_dotenv", lambda *_a, **_k: None)

    def set_env(**values: str) -> None:
        for name in (*CREDENTIAL_VARS, "GITHUB_ACTIONS"):
            monkeypatch.delenv(name, raising=False)
        for name, value in values.items():
            monkeypatch.setenv(name, value)

    return set_env


def test_load_credentials_reads_the_app_token_and_api_key(env) -> None:
    env(SOCRATA_APP_TOKEN="tok", SOCRATA_API_KEY_ID="kid", SOCRATA_API_KEY_SECRET="ksec")
    creds = load_credentials(CFG)
    assert creds == SocrataCredentials("tok", "kid", "ksec") and creds.has_api_key


def test_load_credentials_treats_placeholders_and_half_a_key_as_missing(env, caplog) -> None:
    env(SOCRATA_APP_TOKEN="PASTE_YOUR_APP_TOKEN_HERE", SOCRATA_API_KEY_ID="YOUR_API_KEY_ID_HERE",
        SOCRATA_API_KEY_SECRET="YOUR_API_KEY_SECRET_HERE")
    assert load_credentials(CFG) == SocrataCredentials()
    env(SOCRATA_APP_TOKEN="tok", SOCRATA_API_KEY_ID="kid")  # no secret
    assert load_credentials(CFG) == SocrataCredentials("tok")
    assert "ignoring the API key" in caplog.text


def test_the_old_app_secret_is_never_used_as_a_password(env, caplog) -> None:
    """SOCRATA_APP_SECRET is an app token's OAuth secret: Basic auth with it got 403 on every run."""
    caplog.set_level(logging.INFO)
    env(SOCRATA_APP_TOKEN="tok", SOCRATA_APP_SECRET="oauth-secret")
    creds = load_credentials(CFG)
    assert creds == SocrataCredentials("tok") and not creds.has_api_key
    assert "no longer used" in caplog.text and "oauth-secret" not in caplog.text
    assert make_client("example.org", creds).session.auth is None


def test_make_client_sends_the_api_key_as_basic_auth_and_the_token_as_a_header() -> None:
    client = make_client("example.org", SocrataCredentials("tok", "kid", "ksec"))
    assert client.session.headers["X-App-Token"] == "tok"
    assert client.session.auth == ("kid", "ksec")  # key ID = username, key secret = password
    assert make_client("example.org", SocrataCredentials("tok")).session.auth is None


def test_describe_shows_fingerprints_never_values() -> None:
    text = SocrataCredentials("tok-value", "kid-value", "secret-value").describe()
    assert fingerprint("kid-value") in text and fingerprint("tok-value") in text
    assert "tok-value" not in text and "kid-value" not in text and "secret-value" not in text
    assert "no API key configured" in SocrataCredentials("tok").describe()
    assert "anonymous" in SocrataCredentials().describe()


# ── get_with_retry: transient Socrata failures (e.g. the 503s that failed the daily job) ──
def _http_error(status: int, retry_after: str | None = None) -> requests.exceptions.HTTPError:
    """Build the HTTPError the way sodapy.utils.raise_for_status does (response attached)."""
    response = requests.Response()
    response.status_code = status
    if retry_after is not None:
        response.headers["Retry-After"] = retry_after
    return requests.exceptions.HTTPError(f"{status} Error", response=response)


class _ScriptedClient:
    """Fake sodapy client: each get() raises the next scripted exception or returns the rows."""

    def __init__(self, *outcomes: object) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[tuple[str, dict]] = []

    def get(self, dataset_id: str, **params: object) -> object:
        self.calls.append((dataset_id, params))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def test_retries_transient_503_then_returns_rows() -> None:
    rows = [{"a": 1}]
    client = _ScriptedClient(_http_error(503), _http_error(503), rows)
    slept: list[float] = []

    result = get_with_retry(client, "rtmx-vkjr", sleep=slept.append, limit=10, offset=0)

    assert result == rows
    assert len(client.calls) == 3
    assert client.calls[-1] == ("rtmx-vkjr", {"limit": 10, "offset": 0})  # params passed through
    assert len(slept) == 2 and 2 <= slept[0] < 3 and 4 <= slept[1] < 5  # exponential backoff + jitter


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_permanent_http_errors_raise_immediately(status: int) -> None:
    # The extractors rely on these surfacing at once: 400 -> retry without $select, 401/403 -> next auth mode.
    client = _ScriptedClient(_http_error(status), [{"never": "reached"}])
    slept: list[float] = []

    with pytest.raises(requests.exceptions.HTTPError) as excinfo:
        get_with_retry(client, "rtmx-vkjr", sleep=slept.append)

    assert excinfo.value.response.status_code == status
    assert len(client.calls) == 1 and slept == []


def test_gives_up_after_the_last_attempt_and_reraises() -> None:
    client = _ScriptedClient(*[_http_error(503) for _ in range(5)])
    slept: list[float] = []

    with pytest.raises(requests.exceptions.HTTPError) as excinfo:
        get_with_retry(client, "rtmx-vkjr", attempts=5, sleep=slept.append)

    assert excinfo.value.response.status_code == 503
    assert len(client.calls) == 5 and len(slept) == 4


def test_honors_retry_after_and_caps_it() -> None:
    client = _ScriptedClient(_http_error(429, retry_after="7"), _http_error(503, retry_after="600"), [])
    slept: list[float] = []

    get_with_retry(client, "fypr-ksnz", sleep=slept.append, max_delay=60)

    assert slept == [7.0, 60.0]


@pytest.mark.parametrize(
    "error",
    [requests.exceptions.ConnectionError("connection reset"), requests.exceptions.ReadTimeout("read timed out")],
)
def test_retries_connection_errors_and_timeouts(error: Exception) -> None:
    client = _ScriptedClient(error, [{"ok": True}])
    slept: list[float] = []

    assert get_with_retry(client, "fypr-ksnz", sleep=slept.append) == [{"ok": True}]
    assert len(slept) == 1


def test_non_http_errors_are_not_retried() -> None:
    client = _ScriptedClient(ValueError("bad JSON"))

    with pytest.raises(ValueError):
        get_with_retry(client, "fypr-ksnz", sleep=lambda _s: None)
    assert len(client.calls) == 1


def test_openair_download_survives_a_503_mid_pagination(monkeypatch: pytest.MonkeyPatch) -> None:
    """The production failure: a 503 on page 2 of the Open Air pull (extract_openair.py, pagination loop)."""
    import time

    import extract_openair

    monkeypatch.setattr(time, "sleep", lambda _seconds: None)  # page pacing + retry backoff
    monkeypatch.setattr(extract_openair, "BATCH_SIZE", 2)
    client = _ScriptedClient([{"r": 1}, {"r": 2}], _http_error(503), [{"r": 3}])
    client.close = lambda: None
    monkeypatch.setattr(_socrata, "make_client", lambda *_a, **_k: client)

    df = extract_openair.pull_openair(SocrataCredentials("token"))

    assert list(df["r"]) == [1, 2, 3]
    assert [params["offset"] for _, params in client.calls] == [0, 2, 2]  # page 2 retried, not skipped


# ── connect(): drop a credential only when Socrata rejects it ──
def _rejected(message: str, status: int = 403) -> requests.exceptions.HTTPError:
    """An auth error the way sodapy raises it (Socrata's JSON body, message in the exception text)."""
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps({"code": "permission_denied", "error": True, "message": message}).encode()
    return requests.exceptions.HTTPError(f"{status} Client Error: Forbidden.\n\t{message}", response=response)


class _FakePortal:
    """Stands in for make_client + the first request; rejects the credentials it is told to."""

    def __init__(self, *, bad_key: bool = False, bad_token: bool = False, other_error: Exception | None = None):
        self.bad_key, self.bad_token, self.other_error = bad_key, bad_token, other_error
        self.attempts: list[SocrataCredentials] = []

    def make_client(self, _domain: str, creds: SocrataCredentials, timeout: int = 60):
        self.attempts.append(creds)
        client = types.SimpleNamespace(creds=creds, closed=False)
        client.close = lambda: setattr(client, "closed", True)
        return client

    def first_page(self, client) -> list[dict]:
        if self.other_error is not None:
            raise self.other_error
        if client.creds.has_api_key and self.bad_key:
            raise _rejected("Invalid username or password")
        if client.creds.app_token and self.bad_token:
            raise _rejected("Invalid app_token specified")
        return [{"row": 1}]


FULL = SocrataCredentials("tok-value", "kid-value", "secret-value")


def _connect(monkeypatch, portal: _FakePortal, creds: SocrataCredentials):
    monkeypatch.setattr(_socrata, "make_client", portal.make_client)
    return connect("example.org", creds, portal.first_page)


def test_valid_credentials_make_exactly_one_first_request(monkeypatch, env, capsys) -> None:
    env(GITHUB_ACTIONS="true")
    portal = _FakePortal()
    client, rows = _connect(monkeypatch, portal, FULL)
    assert rows == [{"row": 1}] and portal.attempts == [FULL] and not client.closed
    assert "::warning" not in capsys.readouterr().out


def test_no_api_key_means_no_failing_basic_auth_attempt(monkeypatch) -> None:
    portal = _FakePortal()
    _connect(monkeypatch, portal, SocrataCredentials("tok-value"))
    assert portal.attempts == [SocrataCredentials("tok-value")]


def test_a_rejected_api_key_falls_back_to_the_app_token_and_warns_on_the_run(monkeypatch, env, capsys) -> None:
    env(GITHUB_ACTIONS="true")
    portal = _FakePortal(bad_key=True)
    _client, rows = _connect(monkeypatch, portal, FULL)
    assert rows == [{"row": 1}]
    assert portal.attempts == [FULL, SocrataCredentials("tok-value")]
    out = capsys.readouterr().out
    assert "::warning title=Socrata credentials::Socrata rejected the API key" in out
    assert fingerprint("kid-value") in out and "secret-value" not in out and "kid-value" not in out


def test_a_rejected_app_token_falls_back_to_anonymous(monkeypatch, env, capsys) -> None:
    env(GITHUB_ACTIONS="true")
    portal = _FakePortal(bad_token=True)
    _client, rows = _connect(monkeypatch, portal, SocrataCredentials("tok-value"))
    assert rows == [{"row": 1}] and portal.attempts == [SocrataCredentials("tok-value"), SocrataCredentials()]
    assert "Socrata rejected the app token" in capsys.readouterr().out


def test_other_errors_are_not_treated_as_bad_credentials(monkeypatch) -> None:
    portal = _FakePortal(other_error=_rejected("This dataset is private"))
    with pytest.raises(requests.exceptions.HTTPError):
        _connect(monkeypatch, portal, FULL)
    assert portal.attempts == [FULL]  # no credential dropped for an unrelated 403


def test_connect_keeps_retrying_transient_errors(monkeypatch) -> None:
    client = _ScriptedClient(_http_error(503), [{"row": 1}])
    client.close = lambda: None
    monkeypatch.setattr(_socrata, "make_client", lambda *_a, **_k: client)
    _client, rows = connect("example.org", FULL, lambda cl: get_with_retry(cl, "fypr-ksnz", sleep=lambda _s: None))
    assert rows == [{"row": 1}] and len(client.calls) == 2


# ── scripts/check_socrata_auth.py ──
def _fake_portal_get(rejections: dict):
    """requests.get stand-in: 403 with Socrata's message for the (token, auth) pairs in ``rejections``."""
    calls = []

    def get(url, params=None, headers=None, auth=None, timeout=None):
        calls.append(((headers or {}).get("X-App-Token"), auth))
        response = requests.Response()
        message = rejections.get(((headers or {}).get("X-App-Token"), auth))
        response.status_code = 403 if message else 200
        response._content = json.dumps({"message": message} if message else [{}]).encode()
        return response

    return get, calls


def test_check_script_reports_each_credential_without_printing_secrets(monkeypatch, env, capsys) -> None:
    import check_socrata_auth

    env(SOCRATA_APP_TOKEN="tokentokentoken123", SOCRATA_API_KEY_ID="keyidkeyidkeyid456",
        SOCRATA_API_KEY_SECRET="super-secret-value-789", SOCRATA_APP_SECRET="legacy-oauth-secret-000")
    legacy = (None, ("tokentokentoken123", "legacy-oauth-secret-000"))
    get, calls = _fake_portal_get({legacy: "Invalid username or password"})
    monkeypatch.setattr(check_socrata_auth.requests, "get", get)

    assert check_socrata_auth.main([]) == 0
    out = capsys.readouterr().out
    for secret in ("super-secret-value-789", "legacy-oauth-secret-000", "tokentokentoken123", "keyidkeyidkeyid456"):
        assert secret not in out
    assert "toke...n123" in out and fingerprint("keyidkeyidkeyid456") in out
    assert out.count("[ok]") == 3 and "[FAIL] legacy" in out
    assert ("tokentokentoken123", ("keyidkeyidkeyid456", "super-secret-value-789")) in calls  # both, as the pipeline


def test_check_script_in_ci_warns_but_never_fails(monkeypatch, env, capsys) -> None:
    import check_socrata_auth

    env(SOCRATA_APP_TOKEN="tokentokentoken123", GITHUB_ACTIONS="true")
    get, _calls = _fake_portal_get({("tokentokentoken123", None): "Invalid app_token specified"})
    monkeypatch.setattr(check_socrata_auth.requests, "get", get)

    assert check_socrata_auth.main(["--ci"]) == 0
    out = capsys.readouterr().out
    assert "::warning title=Socrata credentials::" in out and "toke...n123" not in out  # no partial values in CI
    assert check_socrata_auth.main([]) == 1  # locally a failing configuration is an error
