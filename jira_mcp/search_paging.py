"""
JQL search with nextPageToken paging (spec §2.4) — library helpers

search_page / search_all use POST /rest/api/3/search/jql (no URL-length limit) and
return RAW issues ({id, key, fields}) for scripts. The search_issues MCP tool pages
through JiraClient.search_issues(next_page_token=...).

Lives in its own module per the repo pattern (new capability = new file).
"""

from typing import Any, Optional

from jira_mcp import retry
from jira_mcp.jira_client import JiraClient


def search_page(client: JiraClient, jql: str, fields: Optional[list[str]] = None,
                page_size: int = 100, next_page_token: Optional[str] = None) -> dict[str, Any]:
    """One page. Returns {"issues": [raw issue], "next_page_token": str | None}."""
    body: dict[str, Any] = {"jql": jql, "maxResults": min(max(page_size, 1), 5000),
                            "fields": fields or ["summary", "status"]}
    if next_page_token:
        body["nextPageToken"] = next_page_token
    r = retry.request(client, "POST", "/rest/api/3/search/jql", json_data=body)
    if r.status_code == 400:
        d = r.json()
        raise ValueError(f"Invalid JQL: {d.get('errorMessages', [])} {d.get('errors', {})}")
    r.raise_for_status()
    d = r.json()
    token = d.get("nextPageToken")
    if d.get("isLast", token is None):
        token = None
    return {"issues": d.get("issues", []), "next_page_token": token}


def search_all(client: JiraClient, jql: str, fields: Optional[list[str]] = None,
               page_size: int = 100, max_pages: int = 1000) -> list[dict[str, Any]]:
    """Every matching raw issue, following nextPageToken until isLast."""
    out: list[dict[str, Any]] = []
    token: Optional[str] = None
    seen: set[str] = set()
    for _ in range(max_pages):
        page = search_page(client, jql, fields, page_size, token)
        out.extend(page["issues"])
        token = page["next_page_token"]
        if not token:
            return out
        if token in seen:
            raise RuntimeError("search_all: nextPageToken repeated; aborting")
        seen.add(token)
    raise RuntimeError(f"search_all: more than {max_pages} pages")
