"""
Rate-limit backoff for library callers (CMA loader / sync).

request(client, method, endpoint, params=None, json_data=None) wraps
JiraClient._request and retries on 429 (any method) and 503 (not POST: a POST
that got 503 may have been applied), honouring Retry-After. The read-only POST
searches (/search/jql, /search/approximate-count) are retried on 503 as well.
JiraClient._request itself is unchanged (SITE-A path untouched).

Lives in its own module per the repo pattern (new capability = new file).
"""

import time
from typing import Any, Optional

from jira_mcp.jira_client import JiraClient

MAX_RETRIES = 6
MAX_WAIT = 60.0

_sleep = time.sleep  # patched in tests
_READ_ONLY_POST = ("/rest/api/3/search/jql", "/rest/api/3/search/approximate-count")


def _wait_seconds(response, attempt: int) -> float:
    ra = response.headers.get("Retry-After") if getattr(response, "headers", None) else None
    try:
        wait = float(ra) if ra is not None else 2.0 ** attempt
    except ValueError:
        wait = 2.0 ** attempt
    return max(1.0, min(wait, MAX_WAIT))


def request(client: JiraClient, method: str, endpoint: str,
            params: Optional[dict[str, Any]] = None,
            json_data: Any = None,
            max_retries: int = MAX_RETRIES):
    """client._request with 429/503 backoff. Returns the last response."""
    attempt = 0
    while True:
        r = client._request(method, endpoint, params=params, json_data=json_data)
        retryable = r.status_code == 429 or (r.status_code == 503 and (
            method.upper() != "POST" or endpoint.split("?")[0] in _READ_ONLY_POST))
        if not retryable or attempt >= max_retries:
            return r
        _sleep(_wait_seconds(r, attempt))
        attempt += 1
