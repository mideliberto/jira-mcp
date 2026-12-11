#!/usr/bin/env python3
"""
Jira MCP Server

MCP server for Jira Cloud integration, enabling Claude to manage work items.

Exposes 59 tools:
- describe_create: what a project / issue type accepts (fields, allowed values, priorities, parent types)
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
- add_worklog / get_worklogs / log_worklogs_csv: time logging (preview by default; refused on an Ask or any level 1+ issue (Epic, Engagement, Initiative); Billing chain)
- list_field_options / add_field_option / set_field_option / order_field_options / update_filter / delete_filter /
  list_screens / add_field_to_screen / set_field_description: site admin (admin.py; writes preview by default, confirm=True applies)
- bulk_update / move_issues: many issues, one preview, one apply (bulk_update.py, move_issues.py)
- worklog_report / get_tree / get_edit_fields: read-only views (reports.py)
- list_automation_rules / get_automation_rule / create_automation_rule / set_automation_rule_state /
  delete_automation_rule / run_automation_rule: Jira Automation (automation.py; created rules are always disabled)
- create_field / list_trashed_fields / restore_field / trash_field (fields_admin.py); create_version (versions.py);
  delete_project (projects_admin.py; trash with undo, export required)
- list_request_types / create_request / set_request_type: JSM requests with a request type (jsm.py);
  create_component / update_component (components.py); delete_worklog / update_worklog / move_worklog (worklog_edit.py);
  explain_field / set_field_visibility (field_explain.py)
Library (no tools) for scripts: bulk.py, search_paging.py, vault_ids.vault_id_index, cma_fields.FieldResolver, retry.py,
adf.py (md_to_adf / adf_to_text / validate_adf; CMA rich text)
"""

import os
import sys
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

from jira_mcp.jira_client import JiraClient, JiraFieldError
from jira_mcp import resolve
from jira_mcp import internal_notes, comments, delete_comment as _delete_comment_mod
from jira_mcp import links, metadata, boards
from jira_mcp import statuses, jql, vault_ids, worklogs, admin
from jira_mcp import bulk_update, move_issues, reports, automation
from jira_mcp import fields_admin, versions, projects_admin, jsm, components, worklog_edit, field_explain
from jira_mcp import transitions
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
add_worklog / get_worklogs / log_worklogs_csv: log time (preview by default, apply=True posts, users not notified). Refused on an Ask or any level 1+ issue (Epic, Engagement, Initiative); an MCF-* issue needs Billing on it or a parent; 0 < hours <= 12; start is HH:MM America/Chicago. Call get_worklogs before posting more; a worklog with the same start and duration is reported already_logged, not reposted. log_worklogs_csv(csv_path) takes columns key, action, hours, date, start, text, status (action=worklog rows not POSTED); posts nothing if any row is refused; does not edit the CSV.
search_issues paging: pass next_page_token from the previous result; None means last page. search_issues fields take ids or field names ("Billing").
Site admin (Jira administrator; every write previews by default, confirm=True applies; show Mike the preview first):
list_field_options(field): contexts and options (id, value, disabled, order). add_field_option(field, value, position=None|"last"|"<option to follow>"|"alpha", pin_last=[...]): refuses duplicates (case-insensitive); "alpha" puts it in its A-Z place before the pin_last values. set_field_option(field, value, disabled=, new_value=): disable/enable/rename; no option delete. order_field_options(field, order=[...] or sort="alpha", pin_last=[...]): Billing takes only an explicit order. A field with several contexts needs context=.
update_filter(filter_id, jql=, name=, description=): JQL validated first; old vs new shown. delete_filter(filter_id, confirm_delete=True): refused while a board uses it.
list_screens(project_key=, name_contains=): screens with the work types / operations using them, tabs and fields. add_field_to_screen(screen, field, tab=): refused if already there. set_field_description(field, text).
bulk_update(keys= or jql=, fields={name: value}, parent=): one preview table (key, field, old, new); every issue checked first, nothing written if any is refused; confirm=True writes without notifying. Max 200.
move_issues(keys, new_issue_type, target_parent=): change work type in the same project (Epic -> Story). Preview lists children that could not stay and whether the parent still fits; refused until they are re-parented. confirm=True runs one bulk move and reads the types back.
worklog_report(since, until, jql= and/or client=): every worklog in the range with Billing, role, Client resolved up the chain and the Epic / Engagement / Initiative ancestors, to a CSV under C:\\data\\exports. Hours only.
get_tree(key, depth=3): the issue and descendants, one row each, with own / resolved Billing, Client, Budget, Rolled-up hours, logged hours (own and subtree). get_edit_fields(issue_key): the edit screen's fields.
list_automation_rules(project_key=, name_contains=): rules with state, scope, trigger (read-only; no last-run time in the API).
get_automation_rule(uuid): export a rule as JSON (the template shape). create_automation_rule(spec_json): always created DISABLED, duplicate names refused, preview first. set_automation_rule_state(uuid, enabled): enabling is Mike's call. delete_automation_rule(uuid, confirm_delete=True): disabled rules only. run_automation_rule(rule, issue_key): manual-trigger rules offered for that issue only (scheduled / event rules cannot be run from the API).
create_field(name, type=url|text|paragraph|number|select|multiselect|date|labels, description=): duplicate names (live or trashed) refused; then add_field_to_screen. list_trashed_fields / restore_field(field). trash_field(field, confirm_trash=True): preview shows issues holding a value; restorable 60 days.
create_version(project, name, release_date=): then bulk_update(fields={"Fix versions": name}) (replaces the list). move_issues(..., target_project=, drop_parent=): cross-project moves and Sub-task -> Task.
delete_project(key, export_path=, confirm_delete=True): Mike decides; needs an export under C:\\data\\exports; goes to Jira's trash (60 days).
JSM (DESK, INTAKE, MCF): create_request(project, request_type, summary, fields=) not create_issue, so Request Type is set (SLAs, JSM comments); list_request_types(project) shows each type's form. set_request_type(key, type) fixes an issue made with create_issue.
create_component(project, name) / update_component(project, component, new_name=): then update_issue(components=[...]) (replaces the list).
Re-homing hours: move_worklog(key, worklog_id, target_key) (deletes the original; if the target already has the same start + duration, only deletes). delete_worklog / update_worklog(key, id, hours=, date=, start=, text=) for the rest.
transition_issue(key, "Done", resolution="Won't Do" | "Duplicate" | "Done"): Done transitions set a resolution (default "Done"); an issue already Done takes "Done" again to set or fix it.
A field that won't edit ("not on the ... edit screen"): explain_field(issue_key, field) names the real edit screen, the field configuration, the contexts and the fix call. Screen and option changes are seen at once (no 10-minute cache).
Not possible through the API: board column mapping (board configuration is read-only), running scheduled rules.

When to Use
Use get_transitions BEFORE transition_issue — transition IDs are workflow-specific.
Use search_users to resolve names to account IDs before setting assignee or approvers.
Unsure what a project takes? describe_create(project, issue_type) lists its fields, allowed values, priorities and parent types.
Set custom fields by NAME with fields={"Client": "MCF"} (plain values; options matched case-insensitively or by unique prefix). custom_fields (raw ids, raw REST values) is the last resort.

Critical Behaviors
create_issue / update_issue check issue_type, priority and option values against the project's screen before calling Jira; a refusal (invalid_value / unknown_field / invalid_parent / missing_parent) lists what is allowed — retry with one of those, don't guess.
Priority: omit it for the project's default. Aliases work: high <-> P2, medium <-> P3, low <-> P4, highest <-> P1, urgent/critical -> the top priority.
Hierarchy: parent="KEY-1" (epic for a task, task for a sub-task); parent_key and epic_link are accepted as the same thing.
Estimates: get_issue returns timetracking (text + seconds; 8h reads "1d") and aggregatetimeoriginalestimate / aggregatetimespent; search_issues(fields=["timetracking"]) too. create_issue(original_estimate="3h"). update_issue(fields={"timetracking": "3h"}) sets, fields={"timetracking": {"originalEstimate": ""}} clears (remaining clears with it); the result carries timetracking read back, not_applied if it did not take.
This registration may set JIRA_DEFAULTS (e.g. Client); create_issue reports them as defaults_applied. Pass the field to override.
Use add_internal_note (not add_comment) for agent-only notes on JSM issues (ITHELP). add_comment posts are visible to the customer portal.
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
worklogs.register(mcp, _get_client)
admin.register(mcp, _get_client)
bulk_update.register(mcp, _get_client)
move_issues.register(mcp, _get_client)
reports.register(mcp, _get_client)
automation.register(mcp, _get_client)
fields_admin.register(mcp, _get_client)
versions.register(mcp, _get_client)
projects_admin.register(mcp, _get_client)
jsm.register(mcp, _get_client)
components.register(mcp, _get_client)
worklog_edit.register(mcp, _get_client)
field_explain.register(mcp, _get_client)
resolve.register(mcp, _get_client)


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
        fields: Fields to return (default: key, summary, status, assignee, created, updated). Any other
            field named here comes back raw: an id ("timetracking", "parent", "customfield_10060") under
            its id, a field name ("Billing", "Client", any case) under the name you gave. An unknown or
            ambiguous name is refused. A list replaces the default: add "summary" etc. to keep them.
        next_page_token: next_page_token from the previous call, to get the next page

    Returns:
        Dictionary with:
        - total: Number of issues on this page
        - issues: List of issue summaries with key, summary, status, assignee, created, updated
          (None when not requested), plus each extra requested field raw. JQL lags a few seconds
          behind writes: a just-created or just-edited issue may be missing or stale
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
        - timetracking: Jira's time tracking: originalEstimate / remainingEstimate / timeSpent as text
          ("1d" = 8h on a default site) and *Seconds; {} = nothing set
        - aggregatetimeoriginalestimate / aggregatetimespent: seconds, this issue + sub-tasks; None if unset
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
    fields: Optional[dict[str, Any]] = None,
    parent: Optional[str] = None,
    original_estimate: Optional[str] = None,
) -> dict[str, Any]:
    """
    Create a new Jira issue.

    Values are checked against the project's create screen BEFORE Jira is called: issue_type,
    priority and option values match case-insensitively (or by unique prefix), priority aliases
    work (high <-> P2, medium <-> P3, low <-> P4, urgent -> top), and anything invalid is refused
    with the allowed values. describe_create(project, issue_type) shows what a project accepts.

    Hierarchy: parent="KEY-1" for a task under an epic or a sub-task under a task (checked:
    the parent must be one level up). parent_key / epic_link are older names for parent.

    fields={"Client": "MCF", ...}: any field on the create screen by name (or id), plain values.
    This registration's JIRA_DEFAULTS fill fields you did not set (reported as defaults_applied).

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
        parent_key: Older name for parent
        epic_link: Older name for parent (sets parent; the deprecated Epic Link field is not written)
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
        fields: {field name or id: plain value} for any field on the create screen, e.g. {"Client": "MCF"}.
            Time tracking: {"timetracking": "3h"} or {"timetracking": {"originalEstimate": "3h",
            "remainingEstimate": "2h"}}
        parent: Parent issue key (epic for a task, task for a sub-task)
        original_estimate: Original estimate as a Jira duration ("3h", "1d 4h", "30m"; w/d/h/m units,
            bare numbers refused). Refused if Time tracking is not on the create screen.

    Returns:
        Dictionary with:
        - key: Created issue key (e.g., "ITPROJ-123")
        - url: Direct link to the issue
        - defaults_applied: {field name: value} filled from JIRA_DEFAULTS (only when any were)
    """
    client = _get_client()
    _cma_refuse_legacy(client, work_type=work_type, risk_level=risk_level, approvers=approvers,
                       affected_systems=affected_systems, implementation_window_start=implementation_window_start,
                       implementation_window_end=implementation_window_end, rollback_plan=rollback_plan)
    custom_fields = _cma_custom(client, vault_id, cma_fields, custom_fields)
    types = resolve.issue_types(client, project)
    itype = resolve.match_issue_type(types, issue_type, project)
    screen = resolve.create_fields(client, project, itype["id"])
    where = f"{project}/{itype['name']}"
    if priority is None and is_cma(client) and resolve.find_field(screen, "priority", where):
        priority = "P3"
    if priority is not None:
        priority = resolve.resolve_priority(screen, priority, where)
    parent = resolve.pick_parent(parent, parent_key, epic_link)
    resolve.check_parent(client, types, itype["level"], itype["name"], parent, where)
    screen, named = resolve.encode_fresh(client, lambda: resolve.create_fields(client, project, itype["id"]),
                                         fields or {}, where)
    if original_estimate is not None:
        if resolve.find_field(screen, "timetracking", where) is None:
            raise ValueError(f"unknown_field: Time tracking is not on the {where} screen (leave original_estimate unset)")
        if "originalEstimate" in (named.get("timetracking") or {}):
            raise ValueError("original_estimate and fields Time tracking originalEstimate both given; pass one")
        named["timetracking"] = {**(named.get("timetracking") or {}),
                                 **resolve.encode_timetracking({"originalEstimate": original_estimate}, where)}
    if "timetracking" in named:
        empty = [k for k, v in named["timetracking"].items() if v is None]
        if empty:
            raise ValueError(f"invalid_value: Time tracking {empty} empty on create for {where}; omit it, "
                             f"there is nothing to clear")
    given = {**named, **(custom_fields or {})}
    defaults, applied = resolve.apply_defaults(client, screen, project, given, where)
    custom_fields = {**defaults, **given} or None
    if is_cma(client):  # CMA rich text: markdown description (default: summary, as JiraClient does)
        custom_fields = {"description": md_to_adf(description or summary), **(custom_fields or {})}
    try:
        out = client.create_issue(
            project=project,
            issue_type=itype["name"],
            summary=summary,
            description=description,
            priority=priority,
            assignee=assignee,
            labels=labels,
            components=components,
            parent_key=parent,
            work_type=work_type,
            risk_level=risk_level,
            approvers=approvers,
            affected_systems=affected_systems,
            implementation_window_start=implementation_window_start,
            implementation_window_end=implementation_window_end,
            rollback_plan=rollback_plan,
            custom_fields=custom_fields,
        )
    except JiraFieldError as e:
        resolve.invalidate(client)
        raise ValueError(resolve.explain(e, screen)) from e
    if applied:
        out["defaults_applied"] = applied
    return out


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
    fields: Optional[dict[str, Any]] = None,
    parent: Optional[str] = None,
) -> dict[str, Any]:
    """
    Update fields on an existing Jira issue.

    Only provided fields will be updated. Arrays (labels, components) replace existing values.
    priority / fields / parent are checked against the issue's edit screen before Jira is called
    (same matching and aliases as create_issue). JIRA_DEFAULTS are not applied on update.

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
        fields: {field name or id: plain value} for any field on the edit screen; None clears a field.
            Time tracking: {"timetracking": "3h"} sets the Original estimate;
            {"timetracking": {"originalEstimate": "3h", "remainingEstimate": "2h"}} sets either;
            {"timetracking": {"originalEstimate": ""}} (or null, or {"timetracking": ""}) clears it
            (Jira clears the Remaining estimate with it)
        parent: New parent issue key (checked: one hierarchy level up)

    Returns:
        Dictionary with:
        - key: Issue key
        - updated: Timestamp of update
        - timetracking: read back after the write, when time tracking was written. A value that does
          not read back as asked (set or cleared) raises not_applied.
    """
    legacy = dict(work_type=work_type, risk_level=risk_level, approvers=approvers, affected_systems=affected_systems,
                  implementation_window_start=implementation_window_start,
                  implementation_window_end=implementation_window_end, rollback_plan=rollback_plan)
    if any(v is not None for v in legacy.values()):
        _cma_refuse_legacy(_get_client(), **legacy)
    # Build the standard-field dict from provided arguments
    std: dict[str, Any] = {}
    if summary is not None:
        std["summary"] = summary
    if description is not None:
        std["description"] = description
    if priority is not None:
        std["priority"] = priority
    if assignee is not None:
        std["assignee"] = assignee
    if labels is not None:
        std["labels"] = labels
    if components is not None:
        std["components"] = components
    if work_type is not None:
        std["work_type"] = work_type
    if risk_level is not None:
        std["risk_level"] = risk_level
    if approvers is not None:
        std["approvers"] = approvers
    if affected_systems is not None:
        std["affected_systems"] = affected_systems
    if implementation_window_start is not None:
        std["implementation_window_start"] = implementation_window_start
    if implementation_window_end is not None:
        std["implementation_window_end"] = implementation_window_end
    if rollback_plan is not None:
        std["rollback_plan"] = rollback_plan

    if not std and not custom_fields and not fields and not parent and vault_id is None and not cma_fields:
        raise ValueError("At least one field must be provided to update")

    if vault_id is not None or cma_fields:
        custom_fields = _cma_custom(_get_client(), vault_id, cma_fields, custom_fields)

    client = _get_client()
    screen = None
    ops: Optional[dict[str, Any]] = None
    if priority is not None or fields or parent:
        where = f"{issue_key} edit"
        screen, named = resolve.encode_fresh(client, lambda: resolve.edit_fields(client, issue_key), fields or {},
                                             where)
        if priority is not None:
            std["priority"] = resolve.resolve_priority(screen, priority, where)
        tt = named.get("timetracking")
        if tt and any(v is None for v in tt.values()):
            # Clearing: fields.timetracking {"originalEstimate": ""} (or null) is a 204 no-op on Jira Cloud;
            # the update "edit" operation with "" removes it (API-QUIRKS: Time tracking).
            del named["timetracking"]
            ops = {"timetracking": [{"edit": {k: ("" if v is None else v) for k, v in tt.items()}}]}
        if parent:
            info = resolve.issue_info(client, issue_key)
            types = resolve.issue_types(client, info["project"])
            resolve.check_parent(client, types, info["level"], info["type"], parent.strip(), where)
            named["parent"] = {"key": parent.strip()}
        custom_fields = {**named, **(custom_fields or {})}

    if "description" in std and is_cma(client):  # CMA rich text: markdown -> ADF
        custom_fields = {"description": md_to_adf(std.pop("description")), **(custom_fields or {})}
    want = (ops or {}).get("timetracking", [{}])[0].get("edit") or (custom_fields or {}).get("timetracking")
    try:
        out = client.update_issue(issue_key=issue_key, fields=std, custom_fields=custom_fields, update=ops)
    except JiraFieldError as e:
        resolve.invalidate(client)
        if screen is None:
            try:
                screen = resolve.edit_fields(client, issue_key)
            except Exception:
                screen = None
        raise ValueError(resolve.explain(e, screen)) from e
    if isinstance(want, dict):   # Jira answers 204 to time tracking writes it ignores: check the read-back
        got = out.get("timetracking") or {}
        wrong = [k for k, v in want.items() if bool(v) != bool(got.get(k))]
        if wrong:
            raise ValueError(f"not_applied: {issue_key} time tracking {wrong} reads back {got} after the write "
                             f"(asked {want}); Jira returned success")
    return out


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
    resolution: Optional[str] = None,
) -> dict[str, Any]:
    """
    Transition a Jira issue through its workflow, setting its resolution.

    Args:
        issue_key: Issue key (e.g., "ENG-123")
        transition_name: Target transition name (case-insensitive), e.g. "In Progress", "Done"
        resolution: e.g. "Done", "Won't Do", "Duplicate" (or an id). Must be offered by the transition's screen
            (refused with the valid list otherwise). Not given and the transition goes to a Done-category status
            with Resolution on its screen: "Done" is set (the API would otherwise leave it empty = Unresolved).
            To set or fix the resolution of an issue already in Done, transition it to "Done" again with
            resolution= (Jira sets the resolved date to now).

    Returns:
        key, new_status, transitioned, resolution (read back), resolution_id, resolution_defaulted (when defaulted)

    Raises:
        ValueError: transition not available (lists the valid ones), or resolution not offered
    """
    return transitions._transition(_get_client(), issue_key, transition_name, resolution)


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
