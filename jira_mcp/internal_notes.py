"""
JSM Internal Note Tool

Adds a comment marked as internal-only on Jira Service Management issues.
The comment is hidden from the customer portal but visible to agents.

Mechanism: POST to /rest/api/3/issue/{key}/comment with the property
sd.public.comment set to {"internal": true}.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md
(new capability = new file).
"""

from typing import Any

from jira_mcp.jira_client import JiraClient


def _post_internal_note(client: JiraClient, issue_key: str, body: str) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "body": client._to_adf(body),
        "properties": [
            {"key": "sd.public.comment", "value": {"internal": True}},
        ],
    }

    response = client._request(
        "POST",
        f"/rest/api/3/issue/{issue_key}/comment",
        json_data=payload,
    )

    if response.status_code == 404:
        raise ValueError(f"Issue not found: {issue_key}")

    if response.status_code == 400:
        raise ValueError(f"Internal note failed: {response.json()}")

    response.raise_for_status()

    data = response.json()
    return {
        "comment_id": data.get("id"),
        "created": data.get("created"),
        "internal": True,
    }


def register(mcp: Any, get_client) -> None:
    """Register the add_internal_note tool with the FastMCP app."""

    @mcp.tool()
    def add_internal_note(issue_key: str, body: str) -> dict[str, Any]:
        """
        Add an internal-only comment to a Jira Service Management issue.

        Internal notes are visible to agents but hidden from the customer
        portal. Use for JSM projects only (ITHELP on SITE-A; service desk
        equivalents on other vaults). For non-JSM projects use add_comment.

        Args:
            issue_key: JSM issue key (e.g., "ITHELP-123")
            body: Note text (plain text; converted to ADF)

        Returns:
            Dictionary with comment_id, created timestamp, internal=True
        """
        return _post_internal_note(get_client(), issue_key=issue_key, body=body)
