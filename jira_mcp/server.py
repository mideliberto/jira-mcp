#!/usr/bin/env python3
"""
Jira MCP Server

MCP server for Jira Cloud integration, enabling Claude to manage work items.

Exposes 29 tools:
- search_issues: Search with JQL
- get_issue: Get full issue details
- create_issue: Create epic/task/subtask
- update_issue: Update issue fields
- add_comment: Add comments to issues
- add_internal_note: Add JSM internal-only comment (hidden from customer portal)
- get_comments: Fetch comments on an issue (flags JSM internal comments)
- delete_comment: Permanently delete a comment (with confirmation)
- transition_issue: Move through workflow states
- get_transitions: Discover available transitions
- delete_issue: Permanently delete (with confirmation)
- search_users: Find users by name/email for account IDs
- attach_file: Upload file attachments to issues
- list_link_types / link_issues / get_issue_links / delete_issue_link: issue links
- list_projects / list_issue_types / list_fields / get_create_fields: site metadata (read-only)
- list_filters / create_filter / list_boards / create_board / get_board_configuration: filters and boards
- list_statuses: statuses of a project per issue type
- validate_jql: strict JQL validation on the site
- find_by_vault_id: CMA only, issue(s) by Vault ID (exact match)
Library (no tools) for scripts: bulk.py, search_paging.py, vault_ids.vault_id_index, cma_fields.FieldResolver, retry.py,
adf.py (md_to_adf / adf_to_text / validate_adf; CMA rich text)
"""

import os
import sys
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

from jira_mcp.jira_client import JiraClient
from jira_mcp import internal_notes, comments, delete_comment as _delete_comment_mod
from jira_mcp import links, metadata, boards
from jira_mcp import statuses, jql, vault_ids
from jira_mcp.cma_fields import get_resolver, is_cma
from jira_mcp.adf import adf_to_text, md_to_adf
from jira_mcp import retry

# Create FastMCP application
mcp = FastMCP(
    name=os.getenv("MCP_SERVER_NAME", "Jira MCP"),
    instructions="""\
Jira Cloud MCP

Tools
search_issues: JQL-based issue search. Use /rest/api/3/search/jql endpoint.
get_issue: Fetch single issue with friendly field names (work_type, risk_level, etc.)
create_issue: Create issues with epic/parent linking and friendly field parameters.
update_issue: Modify existing issue fields.
add_comment: Add comments in Atlassian Document Format (ADF). Plain text is auto-wrapped.
add_internal_note: Add a JSM internal comment (jsdPublic=false). Hidden from customer portal, visible to agents. JSM projects only.
get_comments: Fetch comments on an issue. ADF bodies flattened to plain text; each record flags whether it is a JSM internal comment.
delete_comment: Permanently delete a comment by ID. Destructive — confirm with user first; requires confirm_delete=True.
transition_issue: Change issue status. Always call get_transitions first.
get_transitions: List available workflow transitions for an issue.
delete_issue: Remove an issue. Destructive — confirm with user first.
search_users: Find users by name or email to get account IDs for assignment/approval fields.
attach_file: Attach a file to an existing Jira issue.
list_link_types / link_issues / get_issue_links / delete_issue_link: issue links. link_issues(type, outward, inward): outward reads with the outward phrase (A blocks B). delete_issue_link needs confirm_delete=True.
list_projects / list_issue_types / list_fields / get_create_fields: read-only site metadata; use to find custom-field IDs and project style (classic = company-managed).
list_filters / create_filter / list_boards / create_board / get_board_configuration: saved filters and Kanban boards. Board columns/swimlanes/quick filters are set in the web UI.
list_statuses: statuses per issue type for a project (check every status is on a board column).
validate_jql: validate JQL queries on the site (strict); returns errors per query.
find_by_vault_id: CMA only. Find issues by Vault ID (exact match).
search_issues paging: pass next_page_token from the previous result; None means last page.

When to Use
Use get_transitions BEFORE transition_issue — transition IDs are workflow-specific.
Use search_users to resolve names to account IDs before setting assignee or approvers.
Use create_issue with friendly field names (work_type, risk_level) not raw customfield IDs.
Use the custom_fields escape hatch only for unmapped fields not in field_mappings.py.

Critical Behaviors
Descriptions and comments require ADF format, not plain text.
Use add_internal_note (not add_comment) for agent-only notes on JSM issues (ITHELP). add_comment posts are visible to the customer portal.
Epic linking uses customfield_10014 (passed as epic_key parameter).
Subtask parent requires object format: {"key": "PROJ-456"}, not string.
Custom field values need {"value": "Software"} wrapper.
ITHELP requires work_type at creation time.
This server is configured per-vault (SITE-A vs CMA) with different Jira instances.

SITE-A Projects
ITHELP (service desk), ITPROJ (development), ITPMO (project management), ITCM (change management)
CMA Projects
Site your-site.atlassian.net (new 2026-10-30; the old old-site.atlassian.net site is gone). Target design: IT (JSM), CHM, IMP, ITPROJECT, GRC, all company-managed. Check list_projects for what exists before creating issues.
CMA service desk closes via "Resolve this issue" transition, not "Done".
CMA fields: create_issue / update_issue take vault_id and cma_fields={friendly key or exact field name: plain value} (e.g. {"waiting_on": "Vendor", "systems": ["ERP"], "vault_created": "2026-10-01"}); IDs are resolved by name and values wrapped by type: user fields (approver) take an accountId, datetime fields (planned_start / planned_end) a full ISO datetime with offset (e.g. 2026-11-02T09:00:00.000-0600), dates YYYY-MM-DD. On CMA the SITE-A ITCM parameters (work_type, risk_level, approvers, affected_systems, implementation_window_*, rollback_plan) are refused: use cma_fields. get_issue on CMA adds cma_fields (decoded). CMA priorities are P1/P2/P3 (create_issue defaults to P3 on CMA).
CMA rich text: on the CMA site, create_issue / update_issue description, add_comment body and cma_fields textarea values (plain strings) are markdown, converted to ADF (headings, bold/italic/strike, code, lists, links, quotes, rules, tables; [[wikilinks]] as plain text; single newlines are line breaks). SITE-A keeps plain text.""",
)

# Lazy singleton client
_client: JiraClient | None = None


def _get_client() -> JiraClient:
    """Get authenticated JiraClient instance (cached singleton)."""
    global _client
    if _client is None:
        from jira_mcp.auth.credential_manager import get_credential_manager

        manager = get_credential_manager()
        credentials = manager.get_credentials()

        if not credentials:
            raise RuntimeError(
                "No Jira credentials found. Run: python scripts/setup_credentials.py"
            )

        _client = JiraClient(
            base_url=credentials["base_url"],
            email=credentials["email"],
            api_token=credentials["api_token"],
        )
    return _client


internal_notes.register(mcp, _get_client)
comments.register(mcp, _get_client)
_delete_comment_mod.register(mcp, _get_client)
links.register(mcp, _get_client)
metadata.register(mcp, _get_client)
boards.register(mcp, _get_client)
statuses.register(mcp, _get_client)
jql.register(mcp, _get_client)
vault_ids.register(mcp, _get_client)


@mcp.tool()
def search_issues(
    jql: str,
    max_results: int = 50,
    fields: Optional[list[str]] = None,
    next_page_token: Optional[str] = None,
) -> dict[str, Any]:
    """
    Search Jira issues using JQL (Jira Query Language).

    Args:
        jql: JQL query string. Examples:
            - "project = ITHELP AND status = Open"
            - "assignee = currentUser() AND resolution = Unresolved"
            - "text ~ 'email migration'"
            - "created >= -7d"
        max_results: Maximum results to return (default 50, max 100)
        fields: Fields to return (default: key, summary, status, assignee, created, updated)
        next_page_token: next_page_token from the previous call, to get the next page

    Returns:
        Dictionary with:
        - total: Number of issues on this page
        - issues: List of issue summaries with key, summary, status, assignee, created, updated
        - next_page_token: pass back for the next page; None on the last page
    """
    client = _get_client()
    return client.search_issues(jql=jql, max_results=max_results, fields=fields,
                                next_page_token=next_page_token)


def _cma_custom(client: JiraClient, vault_id: Optional[str], cma_fields: Optional[dict[str, Any]],
                custom_fields: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
    """Encode CMA friendly fields into raw custom_fields (CMA site only)."""
    if vault_id is None and not cma_fields:
        return custom_fields
    if not is_cma(client):
        raise ValueError("vault_id / cma_fields are only supported on the CMA site")
    values = dict(cma_fields or {})
    resolver = get_resolver(client)
    for k, v in values.items():  # CMA rich text: markdown strings -> ADF for textarea fields
        if isinstance(v, str) and resolver.has(k) and resolver.info(k)["custom_type"] == "textarea":
            values[k] = md_to_adf(v)
    if vault_id is not None:
        if not vault_id.strip():
            raise ValueError("vault_id is empty")
        values["vault_id"] = vault_id.strip()
    encoded = resolver.encode_many(values)
    return {**encoded, **(custom_fields or {})}


_LEGACY_ITCM = {"work_type": None, "risk_level": "chg_risk", "approvers": "approver", "affected_systems": "systems",
                 "implementation_window_start": "planned_start", "implementation_window_end": "planned_end",
                 "rollback_plan": "rollback_plan"}


def _cma_refuse_legacy(client: JiraClient, **given: Any) -> None:
    """The SITE-A ITCM parameters have no CMA mapping: refuse them on the CMA site and name the cma_fields key."""
    if not is_cma(client):
        return
    bad = [k for k, v in given.items() if v is not None]
    if bad:
        hints = ", ".join(f"{k} -> cma_fields['{_LEGACY_ITCM[k]}']" if _LEGACY_ITCM[k] else f"{k} (no CMA field)"
                          for k in bad)
        raise ValueError(f"SITE-A ITCM parameters are not used on the CMA site: {hints}")


@mcp.tool()
def get_issue(issue_key: str) -> dict[str, Any]:
    """
    Get full details for a specific Jira issue.

    Args:
        issue_key: Issue key like "ITHELP-123" or "ITPROJ-45"

    Returns:
        Dictionary with:
        - key: Issue key
        - summary: Issue title
        - description: Full description text
        - status: Current status (name and id)
        - issue_type: Type (Epic, Task, Sub-task, etc.)
        - priority: Priority level
        - assignee: Assigned user (if any)
        - reporter: User who created the issue
        - created/updated: Timestamps
        - labels: List of labels
        - components: List of components
        - resolution: Resolution status (if resolved)
        - cma_fields: CMA site only, CMA custom fields by friendly key (vault_id, waiting_on, ...)
    """
    client = _get_client()
    result = client.get_issue(issue_key=issue_key)
    if is_cma(client):
        result["cma_fields"] = get_resolver(client).decode(result.get("custom_fields", {}))
        r = retry.request(client, "GET", f"/rest/api/3/issue/{issue_key}", params={"fields": "description"})
        if r.status_code == 200:   # CMA rich text: keep line breaks, lists and tables (md_to_adf round trip)
            raw = (r.json().get("fields") or {}).get("description")
            result["description"] = adf_to_text(raw) if isinstance(raw, dict) else raw
    return result


@mcp.tool()
def create_issue(
    project: str,
    issue_type: str,
    summary: str,
    description: Optional[str] = None,
    priority: Optional[str] = None,
    assignee: Optional[str] = None,
    labels: Optional[list[str]] = None,
    components: Optional[list[str]] = None,
    parent_key: Optional[str] = None,
    epic_link: Optional[str] = None,
    work_type: Optional[str] = None,
    risk_level: Optional[str] = None,
    approvers: Optional[list[dict[str, Any]]] = None,
    affected_systems: Optional[list[str]] = None,
    implementation_window_start: Optional[str] = None,
    implementation_window_end: Optional[str] = None,
    rollback_plan: Optional[str] = None,
    custom_fields: Optional[dict[str, Any]] = None,
    vault_id: Optional[str] = None,
    cma_fields: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """
    Create a new Jira issue.

    Supports creating epics, tasks, and subtasks with proper hierarchy:
    - Epic: Use issue_type="Epic" in ITPROJ
    - Task under Epic: Use issue_type="Task" with epic_link="ITPROJ-XX"
    - Subtask: Use issue_type="Sub-task" with parent_key="ITPROJ-XX"

    Args:
        project: Project key (e.g., "ITPROJ", "ITHELP", "ITCM")
        issue_type: Issue type name:
            - ITPROJ: "Epic", "Task", "Sub-task"
            - ITHELP: "[System] Service request", "Question", etc.
            - ITCM: "Standard Change", "Normal Change", "Emergency Change"
        summary: Issue title (required)
        description: Issue description (plain text, will be formatted; markdown on CMA)
        priority: Priority name valid for the project's priority scheme (e.g. "P2" or "High").
            Omit to get the project's default (CMA site: "P3").
        assignee: Assignee email or account ID
        labels: List of label names
        components: List of component names
        parent_key: Parent issue key (required for Sub-task)
        epic_link: Epic issue key (for linking Task to Epic)
        work_type: ITHELP/ITCM Work Type (Hardware, Software, Access, Network, Security, Maintenance, Other)
        risk_level: ITCM Risk Level (Low, Medium, High)
        approvers: ITCM Approvers list [{"accountId": "..."}]
        affected_systems: ITCM Affected Systems list
        implementation_window_start: ITCM Implementation Window Start (ISO datetime)
        implementation_window_end: ITCM Implementation Window End (ISO datetime)
        rollback_plan: ITCM Rollback Plan (plain text)
        custom_fields: Raw custom field values (escape hatch for unmapped fields)
        vault_id: CMA only. Vault ID (e.g. "ISS-0001"); error if the field is missing on the site
        cma_fields: CMA only. {friendly key or exact field name: plain value}, e.g.
            {"waiting_on": "Vendor", "systems": ["ERP"], "vault_created": "2026-10-01"}.
            Selects/multi-selects/ADF/dates are wrapped by field type.

    Returns:
        Dictionary with:
        - key: Created issue key (e.g., "ITPROJ-123")
        - url: Direct link to the issue
    """
    client = _get_client()
    _cma_refuse_legacy(client, work_type=work_type, risk_level=risk_level, approvers=approvers,
                       affected_systems=affected_systems, implementation_window_start=implementation_window_start,
                       implementation_window_end=implementation_window_end, rollback_plan=rollback_plan)
    custom_fields = _cma_custom(client, vault_id, cma_fields, custom_fields)
    if priority is None and is_cma(client):
        priority = "P3"
    if is_cma(client):  # CMA rich text: markdown description (default: summary, as JiraClient does)
        custom_fields = {"description": md_to_adf(description or summary), **(custom_fields or {})}
    return client.create_issue(
        project=project,
        issue_type=issue_type,
        summary=summary,
        description=description,
        priority=priority,
        assignee=assignee,
        labels=labels,
        components=components,
        parent_key=parent_key,
        epic_link=epic_link,
        work_type=work_type,
        risk_level=risk_level,
        approvers=approvers,
        affected_systems=affected_systems,
        implementation_window_start=implementation_window_start,
        implementation_window_end=implementation_window_end,
        rollback_plan=rollback_plan,
        custom_fields=custom_fields,
    )


@mcp.tool()
def update_issue(
    issue_key: str,
    summary: Optional[str] = None,
    description: Optional[str] = None,
    priority: Optional[str] = None,
    assignee: Optional[str] = None,
    labels: Optional[list[str]] = None,
    components: Optional[list[str]] = None,
    work_type: Optional[str] = None,
    risk_level: Optional[str] = None,
    approvers: Optional[list[dict[str, Any]]] = None,
    affected_systems: Optional[list[str]] = None,
    implementation_window_start: Optional[str] = None,
    implementation_window_end: Optional[str] = None,
    rollback_plan: Optional[str] = None,
    custom_fields: Optional[dict[str, Any]] = None,
    vault_id: Optional[str] = None,
    cma_fields: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """
    Update fields on an existing Jira issue.

    Only provided fields will be updated. Arrays (labels, components) replace existing values.

    Args:
        issue_key: Issue key (e.g., "ITPROJ-123")
        summary: New summary/title
        description: New description (plain text; markdown on CMA)
        priority: New priority ("High", "Medium", "Low")
        assignee: New assignee (email or account ID)
        labels: New labels (replaces existing)
        components: New components (replaces existing)
        work_type: ITHELP/ITCM Work Type (Hardware, Software, Access, Network, Security, Maintenance, Other)
        risk_level: ITCM Risk Level (Low, Medium, High)
        approvers: ITCM Approvers list [{"accountId": "..."}]
        affected_systems: ITCM Affected Systems list
        implementation_window_start: ITCM Implementation Window Start (ISO datetime)
        implementation_window_end: ITCM Implementation Window End (ISO datetime)
        rollback_plan: ITCM Rollback Plan (plain text)
        custom_fields: Raw custom field values (escape hatch for unmapped fields)
        vault_id: CMA only. Set the Vault ID
        cma_fields: CMA only. {friendly key or exact field name: plain value}; None clears a field

    Returns:
        Dictionary with:
        - key: Issue key
        - updated: Timestamp of update
    """
    legacy = dict(work_type=work_type, risk_level=risk_level, approvers=approvers, affected_systems=affected_systems,
                  implementation_window_start=implementation_window_start,
                  implementation_window_end=implementation_window_end, rollback_plan=rollback_plan)
    if any(v is not None for v in legacy.values()):
        _cma_refuse_legacy(_get_client(), **legacy)
    # Build fields dict from provided arguments
    fields: dict[str, Any] = {}
    if summary is not None:
        fields["summary"] = summary
    if description is not None:
        fields["description"] = description
    if priority is not None:
        fields["priority"] = priority
    if assignee is not None:
        fields["assignee"] = assignee
    if labels is not None:
        fields["labels"] = labels
    if components is not None:
        fields["components"] = components
    if work_type is not None:
        fields["work_type"] = work_type
    if risk_level is not None:
        fields["risk_level"] = risk_level
    if approvers is not None:
        fields["approvers"] = approvers
    if affected_systems is not None:
        fields["affected_systems"] = affected_systems
    if implementation_window_start is not None:
        fields["implementation_window_start"] = implementation_window_start
    if implementation_window_end is not None:
        fields["implementation_window_end"] = implementation_window_end
    if rollback_plan is not None:
        fields["rollback_plan"] = rollback_plan

    if vault_id is not None or cma_fields:
        custom_fields = _cma_custom(_get_client(), vault_id, cma_fields, custom_fields)

    if not fields and not custom_fields:
        raise ValueError("At least one field must be provided to update")

    client = _get_client()
    if "description" in fields and is_cma(client):  # CMA rich text: markdown -> ADF
        custom_fields = {"description": md_to_adf(fields.pop("description")), **(custom_fields or {})}
    return client.update_issue(issue_key=issue_key, fields=fields, custom_fields=custom_fields)


@mcp.tool()
def add_comment(
    issue_key: str,
    body: str,
) -> dict[str, Any]:
    """
    Add a comment to a Jira issue.

    Args:
        issue_key: Issue key (e.g., "ITPROJ-123")
        body: Comment text (plain text, will be formatted; markdown on CMA)

    Returns:
        Dictionary with:
        - comment_id: ID of created comment
        - created: Timestamp of creation
    """
    client = _get_client()
    if not is_cma(client):
        return client.add_comment(issue_key=issue_key, body=body)
    # CMA rich text: markdown -> ADF (same request and error handling as JiraClient.add_comment)
    response = client._request("POST", f"/rest/api/3/issue/{issue_key}/comment",
                               json_data={"body": md_to_adf(body)})
    if response.status_code == 404:
        raise ValueError(f"Issue not found: {issue_key}")
    if response.status_code == 400:
        raise ValueError(f"Comment failed: {response.json()}")
    response.raise_for_status()
    data = response.json()
    return {"comment_id": data.get("id"), "created": data.get("created")}


@mcp.tool()
def transition_issue(
    issue_key: str,
    transition_name: str,
) -> dict[str, Any]:
    """
    Transition a Jira issue through its workflow.

    ITPROJ workflow: Backlog → To Do → In Progress → In Review → Done

    Args:
        issue_key: Issue key (e.g., "ITPROJ-123")
        transition_name: Target transition name (case-insensitive). Examples:
            - "To Do"
            - "In Progress"
            - "In Review"
            - "Done"

    Returns:
        Dictionary with:
        - key: Issue key
        - new_status: New status after transition
        - transitioned: Timestamp of transition

    Raises:
        ValueError: If transition not available (error includes valid transitions)
    """
    client = _get_client()
    return client.transition_issue(issue_key=issue_key, transition_name=transition_name)


@mcp.tool()
def get_transitions(issue_key: str) -> list[dict[str, Any]]:
    """
    Get available transitions for an issue.

    Use this to see what workflow transitions are available from the current status.

    Args:
        issue_key: Issue key (e.g., "ITPROJ-123")

    Returns:
        List of available transitions, each with:
        - id: Transition ID
        - name: Transition name (e.g., "In Progress", "Done")
    """
    client = _get_client()
    return client.get_transitions(issue_key=issue_key)


@mcp.tool()
def delete_issue(
    issue_key: str,
    confirm_delete: bool = False,
) -> dict[str, Any]:
    """
    ⚠️ PERMANENTLY delete a Jira issue. Cannot be undone.

    For normal workflow, use transition_issue to move to "Done" instead.
    This is for cleanup and testing only.

    Note: Subtasks must be deleted before their parent tasks.

    Args:
        issue_key: Issue key (e.g., "ITPROJ-123")
        confirm_delete: Must be True to proceed (safety check to prevent accidents)

    Returns:
        Dictionary with:
        - key: Deleted issue key
        - deleted: True
        - deleted_at: Timestamp of deletion

    Raises:
        ValueError: If confirm_delete is not True
    """
    if not confirm_delete:
        raise ValueError(
            f"delete_issue requires confirm_delete=True. "
            f"This will permanently delete {issue_key} and cannot be undone. "
            f"Consider transition_issue to 'Done' instead."
        )

    client = _get_client()
    return client.delete_issue(issue_key=issue_key)


@mcp.tool()
def search_users(
    query: str,
    max_results: int = 10,
) -> dict[str, Any]:
    """
    Search for Jira users by name or email to get their account IDs.

    Use this to find account IDs for user fields like approvers, assignee, etc.

    Args:
        query: Name or email to search for. Examples:
            - Full name: "Shari Clark"
            - Email: "user@example.com"
            - Partial: "Clark" (returns all matches)
        max_results: Maximum results to return (default 10)

    Returns:
        Dictionary with:
        - users: List of matching users with accountId, displayName, emailAddress, active
        - count: Number of results

    Example:
        result = search_users("Shari Clark")
        account_id = result['users'][0]['accountId']
        # Use in create_issue: approvers=[{'accountId': account_id}]
    """
    client = _get_client()
    users = client.search_users(query=query, max_results=max_results)

    return {
        "users": users,
        "count": len(users),
    }


@mcp.tool()
def attach_file(
    issue_key: str,
    file_path: str,
    filename: Optional[str] = None,
) -> dict[str, Any]:
    """
    Attach a file to a Jira issue.

    Args:
        issue_key: Issue key (e.g., "ITPROJ-123")
        file_path: Path to file to upload. Supports:
            - Absolute paths: "/Users/mike/report.pdf"
            - Home directory: "~/Documents/report.pdf"
            - Relative paths: "./report.pdf"
        filename: Override filename in Jira (default: basename of file_path)

    Returns:
        Dictionary with:
        - key: Issue key
        - filename: Filename as stored in Jira
        - id: Attachment ID
        - size: File size in bytes

    Raises:
        FileNotFoundError: If file does not exist
        ValueError: If issue not found or upload fails
    """
    from pathlib import Path

    # Expand ~ and resolve path
    resolved_path = Path(file_path).expanduser().resolve()

    client = _get_client()
    return client.attach_file(
        issue_key=issue_key,
        file_path=str(resolved_path),
        filename=filename,
    )


def main() -> None:
    """Run the Jira MCP server."""
    try:
        # Verify credentials exist before starting
        from jira_mcp.auth.credential_manager import get_credential_manager
        manager = get_credential_manager()
        if not manager.credentials_exist():
            print("Error: No Jira credentials found.", file=sys.stderr)
            print("Run: python scripts/setup_credentials.py", file=sys.stderr)
            sys.exit(1)

        # Run the MCP server
        mcp.run()
    except Exception as e:
        print(f"Error starting Jira MCP server: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
