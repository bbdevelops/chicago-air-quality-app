import os
from pathlib import Path
from unittest import mock

import pytest
import requests

from scripts._common import cache_is_fresh
from scripts._socrata import get_with_retry, load_token


def test_cache_is_fresh(tmp_path: Path) -> None:
    # Test that cache_is_fresh returns False for missing files
    test_file = tmp_path / "test.csv"
    assert not cache_is_fresh(test_file, max_age_hours=24)

    # Test that cache_is_fresh returns True for newly created files
    test_file.touch()
    assert cache_is_fresh(test_file, max_age_hours=24)


def test_load_token_detects_placeholders() -> None:
    # 1.5 fix regression: make sure we correctly detect 'PASTE_YOUR_APP_TOKEN_HERE'
    # and 'YOUR_APP_TOKEN_HERE' placeholders
    with mock.patch.dict(os.environ, {"SOCRATA_APP_TOKEN": "YOUR_APP_TOKEN_HERE"}, clear=True):
        assert load_token("SOCRATA_APP_TOKEN", "SOCRATA_APP_SECRET") == (None, None)

    with mock.patch.dict(os.environ, {"SOCRATA_APP_TOKEN": "PASTE_YOUR_APP_TOKEN_HERE"}, clear=True):
        assert load_token("SOCRATA_APP_TOKEN", "SOCRATA_APP_SECRET") == (None, None)

    with mock.patch.dict(os.environ, {"SOCRATA_APP_TOKEN": "REAL_TOKEN", "SOCRATA_APP_SECRET": "REAL_SECRET"}, clear=True):
        assert load_token("SOCRATA_APP_TOKEN", "SOCRATA_APP_SECRET") == ("REAL_TOKEN", "REAL_SECRET")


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
    monkeypatch.setattr(extract_openair, "make_client", lambda *_a, **_k: client)

    df = extract_openair.pull_openair("token", "secret")

    assert list(df["r"]) == [1, 2, 3]
    assert [params["offset"] for _, params in client.calls] == [0, 2, 2]  # page 2 retried, not skipped
