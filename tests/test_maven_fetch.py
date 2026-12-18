"""The pinned Maven comparator jar download retries rate limits, offline.

Maven Central answers busy CI runners with HTTP 429, which failed the
comparators job on unrelated pull requests. The fetch retries only what a
retry can fix, waits what the server asks (capped), and still verifies the
jar by SHA-256 whatever arrives.
"""

from __future__ import annotations

import importlib.util
import io
import urllib.error
from email.message import Message
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "maven_fetch", ROOT / "evaluation/comparators/maven/fetch.py"
)
fetch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetch)


def _http_error(code: int, retry_after: str | None = None) -> urllib.error.HTTPError:
    headers = Message()
    if retry_after is not None:
        headers["Retry-After"] = retry_after
    return urllib.error.HTTPError(fetch.URL, code, "error", headers, io.BytesIO(b""))


class Opener:
    """Raises the queued errors in order, then answers ``body``."""

    def __init__(self, *errors, body=b"jar"):
        self.errors = list(errors)
        self.body = body
        self.calls = 0

    def __call__(self, url, timeout):
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return io.BytesIO(self.body)


def test_a_rate_limit_is_retried_waiting_what_the_server_asks():
    waits = []
    opener = Opener(_http_error(429, "7"), _http_error(503))
    assert fetch.download(opener=opener, sleep=waits.append) == b"jar"
    assert opener.calls == 3
    assert waits == [7, 4]  # Retry-After first, then the doubling delay for attempt 2


def test_a_long_retry_after_is_capped():
    waits = []
    fetch.download(opener=Opener(_http_error(429, "3600")), sleep=waits.append)
    assert waits == [fetch.MAX_WAIT]


def test_a_dropped_connection_is_retried():
    waits = []
    opener = Opener(urllib.error.URLError("reset"), TimeoutError())
    assert fetch.download(opener=opener, sleep=waits.append) == b"jar"
    assert waits == [2, 4]


def test_an_error_a_retry_cannot_fix_is_raised_at_once():
    opener = Opener(_http_error(404))
    with pytest.raises(urllib.error.HTTPError):
        fetch.download(opener=opener, sleep=lambda _s: None)
    assert opener.calls == 1


def test_retries_stop_after_the_last_attempt():
    opener = Opener(*[_http_error(429)] * fetch.ATTEMPTS)
    with pytest.raises(urllib.error.HTTPError):
        fetch.download(opener=opener, sleep=lambda _s: None)
    assert opener.calls == fetch.ATTEMPTS


def test_whatever_arrives_is_still_verified(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "JAR", tmp_path / "lib" / "maven-artifact.jar")
    monkeypatch.setattr(fetch, "download", lambda: b"not the pinned jar")
    assert fetch.main() == 1
    assert not list((tmp_path / "lib").iterdir())  # nothing unverified is left behind


@pytest.mark.parametrize("workflow", ["ci.yml", "retrospective.yml"])
def test_ci_caches_the_jar_by_its_hash_before_fetching(workflow):
    steps = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text(encoding="utf-8"))
    jobs = steps["jobs"].values()
    fetching = 0
    for job in jobs:
        runs = [s.get("run", "") for s in job.get("steps", [])]
        if "python evaluation/comparators/maven/fetch.py" not in runs:
            continue
        fetching += 1
        index = runs.index("python evaluation/comparators/maven/fetch.py")
        cache = [
            s for s in job["steps"][:index] if str(s.get("uses", "")).startswith("actions/cache@")
        ]
        assert cache, workflow
        assert fetch.SHA256 in cache[-1]["with"]["key"]
        assert cache[-1]["with"]["path"] == "evaluation/comparators/maven/lib"
    assert fetching, f"{workflow} no longer fetches the jar; update this test"
