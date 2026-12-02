"""
Issue Link Tools

list_link_types, link_issues, get_issue_links, delete_issue_link.
Needed for the CMA design's link types (Blocks, Relates, Duplicate, Implements,
Causes, Follow-up, Supersedes, Mitigates).

Lives in its own module per ~/dev/_claude/rules/mcp-source.md
(new capability = new file).
"""

from typing import Any, Optional

from jira_mcp.jira_client import JiraClient


def _check(response, what: str) -> None:
    if response.status_code == 404:
        raise ValueError(f"{what}: not found")
    if response.status_code == 400:
        raise ValueError(f"{what} failed: {response.json()}")
    response.raise_for_status()


def _list_link_types(client: JiraClient) -> list[dict[str, Any]]:
    r = client._request("GET", "/rest/api/3/issueLinkType")
    _check(r, "list link types")
    return [{"id": t["id"], "name": t["name"], "outward": t["outward"], "inward": t["inward"]}
            for t in r.json().get("issueLinkTypes", [])]


def _link_issues(client: JiraClient, link_type: str, outward_issue: str, inward_issue: str,
                 comment: Optional[str]) -> dict[str, Any]:
    # POST /issueLink treats payload "inwardIssue" as the issue that reads with the OUTWARD phrase
    # (verified live on ZTEST 2026-10-30: outwardIssue=A, inwardIssue=B gave "A is blocked by B").
    # Swap so the tool keeps its documented meaning: outward_issue <outward phrase> inward_issue.
    payload: dict[str, Any] = {
        "type": {"name": link_type},
        "outwardIssue": {"key": inward_issue},
        "inwardIssue": {"key": outward_issue},
    }
    if comment:
        payload["comment"] = {"body": client._to_adf(comment)}
    r = client._request("POST", "/rest/api/3/issueLink", json_data=payload)
    _check(r, f"link {outward_issue} -> {inward_issue}")
    return {"linked": True, "type": link_type, "outward": outward_issue, "inward": inward_issue}


def _get_issue_links(client: JiraClient, issue_key: str) -> list[dict[str, Any]]:
    r = client._request("GET", f"/rest/api/3/issue/{issue_key}", params={"fields": "issuelinks"})
    _check(r, f"issue {issue_key}")
    out = []
    for l in r.json()["fields"].get("issuelinks", []):
        if "outwardIssue" in l:
            out.append({"link_id": l["id"], "type": l["type"]["name"], "direction": "outward",
                        "phrase": l["type"]["outward"], "issue": l["outwardIssue"]["key"],
                        "summary": l["outwardIssue"]["fields"].get("summary")})
        if "inwardIssue" in l:
            out.append({"link_id": l["id"], "type": l["type"]["name"], "direction": "inward",
                        "phrase": l["type"]["inward"], "issue": l["inwardIssue"]["key"],
                        "summary": l["inwardIssue"]["fields"].get("summary")})
    return out


def _delete_issue_link(client: JiraClient, link_id: str) -> dict[str, Any]:
    r = client._request("DELETE", f"/rest/api/3/issueLink/{link_id}")
    _check(r, f"link {link_id}")
    return {"deleted": True, "link_id": link_id}


def register(mcp: Any, get_client) -> None:
    """Register the issue-link tools with the FastMCP app."""

    @mcp.tool()
    def list_link_types() -> list[dict[str, Any]]:
        """
        List the issue link types on the site (name, outward and inward phrases).
        Use the name with link_issues.
        """
        return _list_link_types(get_client())

    @mcp.tool()
    def link_issues(link_type: str, outward_issue: str, inward_issue: str,
                    comment: Optional[str] = None) -> dict[str, Any]:
        """
        Link two issues. The outward issue reads with the type's outward phrase:
        link_issues("Blocks", "IT-1", "IT-2") means IT-1 blocks IT-2.

        Args:
            link_type: link type name from list_link_types (e.g. "Blocks", "Relates", "Implements")
            outward_issue: key of the issue on the outward side
            inward_issue: key of the issue on the inward side
            comment: optional comment added to the outward issue
        """
        return _link_issues(get_client(), link_type, outward_issue, inward_issue, comment)

    @mcp.tool()
    def get_issue_links(issue_key: str) -> list[dict[str, Any]]:
        """
        List an issue's links: link_id, type, direction, phrase, linked issue key and summary.
        """
        return _get_issue_links(get_client(), issue_key)

    @mcp.tool()
    def delete_issue_link(link_id: str, confirm_delete: bool = False) -> dict[str, Any]:
        """
        Remove one issue link by link_id (from get_issue_links). The issues are not touched.
        Requires confirm_delete=True; confirm with the user first.
        """
        if not confirm_delete:
            raise ValueError("Set confirm_delete=True to remove the link (confirm with the user first).")
        return _delete_issue_link(get_client(), link_id)
