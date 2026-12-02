"""
Delete Comment Tool

Permanently deletes a comment from a Jira issue. Destructive — requires
confirm_delete=True to proceed, matching the delete_issue safety pattern.

Endpoint: DELETE /rest/api/3/issue/{key}/comment/{id}

Lives in its own module per ~/dev/_claude/rules/mcp-source.md
(new capability = new file).
"""

from typing import Any

from jira_mcp.jira_client import JiraClient


def _delete_comment(client: JiraClient, issue_key: str, comment_id: str) -> dict[str, Any]:
    response = client._request(
        "DELETE",
        f"/rest/api/3/issue/{issue_key}/comment/{comment_id}",
    )

    if response.status_code == 404:
        raise ValueError(f"Comment not found: {issue_key} / {comment_id}")

    if response.status_code == 405:
        raise ValueError(
            f"Comment {comment_id} on {issue_key} cannot be deleted "
            f"(may lack delete permission or be system-generated)"
        )

    response.raise_for_status()

    return {
        "issue_key": issue_key,
        "comment_id": comment_id,
        "deleted": True,
    }


def register(mcp: Any, get_client) -> None:
    """Register the delete_comment tool with the FastMCP app."""

    @mcp.tool()
    def delete_comment(
        issue_key: str,
        comment_id: str,
        confirm_delete: bool = False,
    ) -> dict[str, Any]:
        """
        ⚠️ PERMANENTLY delete a comment from a Jira issue. Cannot be undone.

        Use get_comments first to retrieve the comment_id. Deletion is
        irreversible — there is no soft-delete or undo in Jira.

        Args:
            issue_key: Issue key (e.g., "ITHELP-123")
            comment_id: Comment ID (string, from get_comments output)
            confirm_delete: Must be True to proceed (safety check)

        Returns:
            {'issue_key': str, 'comment_id': str, 'deleted': True}

        Raises:
            ValueError: If confirm_delete is not True, or if comment not found,
                       or if the caller lacks permission to delete.
        """
        if not confirm_delete:
            raise ValueError(
                f"delete_comment requires confirm_delete=True. "
                f"This will permanently delete comment {comment_id} on "
                f"{issue_key} and cannot be undone."
            )

        return _delete_comment(get_client(), issue_key=issue_key, comment_id=comment_id)
