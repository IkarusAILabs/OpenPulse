"""A GET-only GitHub REST client for Community Watch.

Phase 1 never writes to GitHub (``docs/community-watch/THREAT_MODEL.md``).
This client is the only GitHub client the package uses for its own reads
(repository metadata, issue and pull-request search, published repository
advisories), and it has no way to send anything but GET: there is no
``post``/``patch``/``put``/``delete`` method, and the request method is
fixed inside :meth:`ReadOnlyGitHub.get_json`.

Rate limits are honoured, never retried hot: once GitHub says the budget is
spent, every later call fails at once with :class:`RateLimited`, so the
callers record ``insufficient_evidence`` instead of hammering the API.
Search is paced to GitHub's 30 requests per minute for an authenticated
client.

A run can also carry a request budget (``max_requests``, THREAT_MODEL T7
and T13). Once this client has sent that many requests, every later call
fails at once with :class:`BudgetExhausted`, exactly as after a rate
limit. The budget counts this client's requests only: the engine's own
reads (``core.github_reader``, ``core.discovery``) are bounded by their
existing file, byte and target caps.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import httpx

from collectors.errors import redact
from core.github_reader import GITHUB_API

#: Seconds between search requests: GitHub allows 30 a minute with a token.
SEARCH_INTERVAL = 2.1
DEFAULT_TIMEOUT = 20.0
#: Default per-run request budget for ``community-watch assess``.
DEFAULT_MAX_REQUESTS = 1000
MAX_RESPONSE_BYTES = 5 * 1024 * 1024

#: Classic-token scopes that can write. A fine-grained token sends no
#: X-OAuth-Scopes header, so its permissions cannot be read here: the
#: operations guide asks for a token with no write permission either way.
WRITE_SCOPES = ("repo", "public_repo", "workflow", "write:", "admin:", "delete_repo")


class GitHubReadError(Exception):
    """A read failed. ``str(exc)`` is redacted and safe to record."""


class RateLimited(GitHubReadError):
    """GitHub's rate limit is spent; no further request is sent this run."""


class BudgetExhausted(GitHubReadError):
    """The run's request budget is spent; no further request is sent this run."""


class ReadOnlyGitHub:
    """GitHub REST reads, GET only, with pacing and a request count."""

    def __init__(
        self,
        token: str | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        search_interval: float = SEARCH_INTERVAL,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
        max_requests: int | None = None,
    ) -> None:
        headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.Client(
            base_url=GITHUB_API, headers=headers, timeout=timeout, transport=transport
        )
        self._search_interval = search_interval
        self._sleep = sleep
        self._clock = clock
        self._last_search: float | None = None
        self.requests = 0
        self.rate_limited = False
        #: The most requests this client sends (None: no budget of its own).
        self.max_requests = max_requests
        self.budget_exhausted = False
        #: Scopes of a classic token, from the first response that names them.
        self.token_scopes: list[str] | None = None

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> ReadOnlyGitHub:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def write_scopes(self) -> list[str]:
        """The classic-token scopes that could write, if any were seen."""
        return [
            scope
            for scope in self.token_scopes or []
            if any(scope == w or (w.endswith(":") and scope.startswith(w)) for w in WRITE_SCOPES)
        ]

    def _pace(self) -> None:
        now = self._clock()
        if self._last_search is not None:
            wait = self._search_interval - (now - self._last_search)
            if wait > 0:
                self._sleep(wait)
        self._last_search = self._clock()

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        """GET ``path`` (relative to the API root) and return the parsed body.

        Raises :class:`RateLimited` or :class:`GitHubReadError`; never
        returns a partial or guessed answer.
        """
        if not path.startswith("/") or "://" in path or ".." in path:
            raise GitHubReadError(f"refused path {path!r}: API-relative paths only")
        if self.rate_limited:
            raise RateLimited("GitHub rate limit reached earlier in this run")
        if self.max_requests is not None and self.requests >= self.max_requests:
            self.budget_exhausted = True
            raise BudgetExhausted(f"request budget of {self.max_requests} spent in this run")
        if path.startswith("/search/"):
            self._pace()
        self.requests += 1
        try:
            response = self._client.request("GET", path, params=params)
        except httpx.HTTPError as exc:
            raise GitHubReadError(redact(f"{type(exc).__name__}: {exc}")) from exc
        scopes = response.headers.get("x-oauth-scopes")
        if scopes is not None and self.token_scopes is None:
            self.token_scopes = [s.strip() for s in scopes.split(",") if s.strip()]
        status = response.status_code
        if status in (403, 429) and (
            response.headers.get("x-ratelimit-remaining") == "0"
            or "rate limit" in response.text[:2000].lower()
        ):
            self.rate_limited = True
            raise RateLimited(f"GitHub rate limit reached ({status})")
        if status != 200:
            raise GitHubReadError(f"GitHub answered {status} for {path}")
        if len(response.content) > MAX_RESPONSE_BYTES:
            raise GitHubReadError(f"response for {path} is larger than {MAX_RESPONSE_BYTES} bytes")
        try:
            return response.json()
        except ValueError as exc:
            raise GitHubReadError(f"response for {path} is not JSON") from exc
