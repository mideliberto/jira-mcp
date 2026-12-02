"""
Get Comments Tool

Fetches comments on a Jira issue and returns them as plain-text records.
Flags JSM internal comments via the sd.public.comment property.

Endpoint: GET /rest/api/3/issue/{key}/comment (paginated).

Lives in its own module per ~/dev/_claude/rules/mcp-source.md
(new capability = new file).
"""

from typing import Any, Optional

from jira_mcp.jira_client import JiraClient


def _is_internal(properties: Any) -> bool:
    if not isinstance(properties, list):
        return False
    for prop in properties:
        if not isinstance(prop, dict):
            continue
        if prop.get("key") != "sd.public.comment":
            continue
        value = prop.get("value")
        if isinstance(value, dict) and value.get("internal") is True:
            return True
    return False


def _fetch_comments(
    client: JiraClient,
    issue_key: str,
    max_results: int,
    order_by: str,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "maxResults": max_results,
        "orderBy": order_by,
        "expand": "properties",   # comment properties (sd.public.comment) are only returned on request
    }
    response = client._request(
        "GET",
        f"/rest/api/3/issue/{issue_key}/comment",
        params=params,
    )

    if response.status_code == 404:
        raise ValueError(f"Issue not found: {issue_key}")

    response.raise_for_status()
    data = response.json()

    out: list[dict[str, Any]] = []
    for c in data.get("comments", []):
        author = c.get("author") or {}
        update_author = c.get("updateAuthor") or {}
        body_text = client._extract_description(c.get("body"))
        out.append({
            "id": c.get("id"),
            "author": author.get("displayName"),
            "author_account_id": author.get("accountId"),
            "body": body_text,
            "created": c.get("created"),
            "updated": c.get("updated"),
            "update_author": update_author.get("displayName"),
            # JSM returns jsdPublic on service-desk comments; fall back to the sd.public.comment property
            "internal": (c.get("jsdPublic") is False) or _is_internal(c.get("properties")),
        })

    return {
        "issue_key": issue_key,
        "total": data.get("total", len(out)),
        "returned": len(out),
        "comments": out,
    }


def register(mcp: Any, get_client) -> None:
    """Register the get_comments tool with the FastMCP app."""

    @mcp.tool()
    def get_comments(
        issue_key: str,
        max_results: int = 50,
        order_by: str = "created",
    ) -> dict[str, Any]:
        """
        Get comments on a Jira issue.

        ADF comment bodies are flattened to plain text. JSM internal
        comments are flagged via the `internal` field on each record.

        Args:
            issue_key: Issue key (e.g., "ITHELP-123")
            max_results: Max comments to return (default 50)
            order_by: Sort order — "created" (oldest first) or "-created" (newest first)

        Returns:
            {
                'issue_key': str,
                'total': int,
                'returned': int,
                'comments': [
                    {
                        'id': str,
                        'author': str,
                        'author_account_id': str,
                        'body': str,
                        'created': str,
                        'updated': str,
                        'update_author': str,
                        'internal': bool,
                    },
                    ...
                ]
            }
        """
        return _fetch_comments(
            get_client(),
            issue_key=issue_key,
            max_results=max_results,
            order_by=order_by,
        )
