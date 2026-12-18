"""Fetch the pinned maven-artifact jar from Maven Central and verify it.

Run from the repository root:

    python evaluation/comparators/maven/fetch.py

The jar goes to ``evaluation/comparators/maven/lib/`` (git-ignored). Its
SHA-256 was computed on 2026-10-30 from the Central artefact, whose
published SHA-1 matched. A mismatch removes the download and fails:
nothing unverified is ever left in place to run. A jar already present
(for example restored from a CI cache) is used only if it verifies.

Maven Central rate-limits busy CI runners (HTTP 429). A rate limit, a
server error or a dropped connection is retried a few times, waiting what
the server's ``Retry-After`` asks (bounded) or a doubling delay. The hash
check makes a retry safe: whatever arrives is verified the same way.
"""

from __future__ import annotations

import hashlib
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

GROUP, ARTIFACT, VERSION = "org/apache/maven", "maven-artifact", "3.9.16"
SHA256 = "54cc1c1ef932e3d4a903352111b42b4d3c3ed8e7a1d0de73b625309d9c3ad3e8"
URL = f"https://repo1.maven.org/maven2/{GROUP}/{ARTIFACT}/{VERSION}/{ARTIFACT}-{VERSION}.jar"
JAR = Path(__file__).resolve().parent / "lib" / f"{ARTIFACT}-{VERSION}.jar"

ATTEMPTS = 5
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})
MAX_WAIT = 60  # seconds; a longer Retry-After is capped, never followed blindly


def verified(path: Path) -> bool:
    return path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == SHA256


def _retry_after(value: str | None) -> int | None:
    """Seconds from a ``Retry-After`` header in seconds form; None otherwise."""
    text = (value or "").strip()
    return int(text) if text.isdigit() else None


def download(
    url: str = URL,
    *,
    opener: Callable[..., Any] = urllib.request.urlopen,
    sleep: Callable[[float], None] = time.sleep,
) -> bytes:
    """The response body, retrying rate limits, server errors and dropped connections.

    Any other HTTP error (404, 403) is raised at once: retrying would not help.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with opener(url, timeout=60) as response:  # noqa: S310 (pinned https URL)
                return response.read()
        except urllib.error.HTTPError as e:
            if e.code not in RETRY_STATUSES or attempt == ATTEMPTS:
                raise
            asked = _retry_after(e.headers.get("Retry-After") if e.headers else None)
            wait = asked if asked is not None else 2**attempt
            why = f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt == ATTEMPTS:
                raise
            wait = 2**attempt
            why = type(e).__name__
        wait = min(wait, MAX_WAIT)
        print(
            f"{JAR.name}: {why} from Maven Central, retry {attempt}/{ATTEMPTS - 1} in {wait}s",
            file=sys.stderr,
        )
        sleep(wait)
    raise AssertionError("unreachable")  # pragma: no cover


def main() -> int:
    if verified(JAR):
        print(f"{JAR.name}: present and verified")
        return 0
    JAR.parent.mkdir(exist_ok=True)
    partial = JAR.with_suffix(".part")
    partial.write_bytes(download())
    if not verified(partial):
        partial.unlink()
        print(f"{JAR.name}: SHA-256 mismatch, download removed", file=sys.stderr)
        return 1
    partial.replace(JAR)
    print(f"{JAR.name}: downloaded and verified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
