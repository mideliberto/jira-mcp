# Jira MCP Usage Guide

Complete reference for all Jira MCP tools.

## Tool Reference

### search_issues

Search for Jira issues using JQL (Jira Query Language).

**Parameters:**
| Parameter | Type | Required | Default | Description |
|-----------|------|----------|---------|-------------|
| jql | string | Yes | - | JQL query string |
| max_results | int | No | 50 | Maximum results (max 100) |
| fields | list[str] | No | key, summary, status, assignee, created, updated | Fields to return. Any other field id (e.g. `timetracking`, `aggregatetimeoriginalestimate`, `labels`) comes back raw under its id. A list replaces the default set. |
| next_page_token | string | No | - | From the previous result; None = last page |

JQL lags a few seconds behind writes: a just-created or just-edited issue may be missing or stale.

```python
search_issues("key = ENG-314", fields=["summary", "timetracking"])
# issues: [{"key": "ENG-314", "summary": "...", "status": None, "created": None, "updated": None,
#           "timetracking": {"originalEstimate": "1d", "remainingEstimate": "0m", "timeSpent": "15m",
#                            "originalEstimateSeconds": 28800, "remainingEstimateSeconds": 0, "timeSpentSeconds": 900}}]
```

**Example JQL queries:**
```
project = ITHELP AND status = Open
assignee = currentUser() AND resolution = Unresolved
text ~ "email migration"
created >= -7d
project = ITPROJ AND type = Epic
```

**Returns:**
```json
{
  "total": 5,
  "issues": [
    {
      "key": "ITHELP-11",
      "summary": "Approve XL.net invoice",
      "status": "Open",
      "assignee": "Mike Deliberto",
      "created": "2026-02-04T10:00:00.000-0600",
      "updated": "2026-02-04T12:00:00.000-0600"
    }
  ]
}
```

---

### get_issue

Get full details for a specific issue.

**Parameters:**
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| issue_key | string | Yes | Issue key like "ITPROJ-123" |

**Returns:**
```json
{
  "key": "ITPROJ-42",
  "summary": "Q1 Email Migration",
  "description": "Migrate all users to Google Workspace",
  "status": {"name": "In Progress", "id": "10014"},
  "issue_type": "Epic",
  "priority": "High",
  "assignee": "Mike Deliberto",
  "reporter": "Mike Deliberto",
  "created": "2026-02-04T10:00:00.000-0600",
  "updated": "2026-02-04T15:00:00.000-0600",
  "labels": ["q1-2026", "migration"],
  "components": ["Infrastructure"],
  "resolution": null,
  "timetracking": {"originalEstimate": "1d", "remainingEstimate": "0m", "timeSpent": "15m",
                   "originalEstimateSeconds": 28800, "remainingEstimateSeconds": 0, "timeSpentSeconds": 900},
  "aggregatetimeoriginalestimate": 28800,
  "aggregatetimespent": 900
}
```

`timetracking` is Jira's object as returned (`{}` = nothing set; text uses the site's day length, so 8h reads
`1d`; seconds are exact). The aggregates are seconds for the issue plus its sub-tasks, `null` when unset.

---

### create_issue

Create a new issue with optional hierarchy (Epic → Task → Subtask).

**Parameters:**
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| project | string | Yes | Project key (ITPROJ, ITHELP) |
| issue_type | string | Yes | Issue type name |
| summary | string | Yes | Issue title |
| description | string | No | Issue description |
| priority | string | No | Name in the project's scheme, any case or unique prefix; aliases `high` ↔ `P2` etc. Omit for the project default. |
| assignee | string | No | Email or account ID |
| labels | list[str] | No | Label names |
| components | list[str] | No | Component names |
| fields | dict | No | Any screen field by name, e.g. `{"Client": "MCF", "Due date": "2026-12-15"}` |
| parent | string | No | Parent key: epic for a Task, Task for a Sub-task (checked by hierarchy level) |
| parent_key / epic_link | string | No | Aliases for `parent` |
| original_estimate | string | No | Jira duration: `"3h"`, `"1d 4h"`, `"30m"` (units w/d/h/m; a bare number is refused). Refused if Time tracking is not on the create screen. Same as `fields={"timetracking": "3h"}`; `fields={"timetracking": {"originalEstimate": "3h", "remainingEstimate": "2h"}}` sets both. |

Not sure what a project accepts? `describe_create(project, issue_type)` lists required fields, allowed values,
priorities and parent rules. See [jira-mcp.md](jira-mcp.md#value-resolution).

**Issue Types by Project:**

ITPROJ:
- `Epic` - Top-level project container
- `Task` - Work item (child of an Epic via `parent`)
- `Sub-task` - Child of Task (requires `parent`)

ITHELP:
- `[System] Service request`
- `[System] Incident`
- `Question`

**Example: Create Epic with Tasks and Subtasks:**
```python
# 1. Create Epic
epic = create_issue(
    project="ITPROJ",
    issue_type="Epic",
    summary="Q1 Email Migration",
    description="Migrate all users from Exchange to Google Workspace"
)
# Returns: {"key": "ITPROJ-42", "url": "https://..."}

# 2. Create Task under Epic
task = create_issue(
    project="ITPROJ",
    issue_type="Task",
    summary="Phase 1: Planning",
    description="Document current state and requirements",
    parent="ITPROJ-42"
)
# Returns: {"key": "ITPROJ-43", "url": "https://..."}

# 3. Create Subtask under Task
subtask = create_issue(
    project="ITPROJ",
    issue_type="Sub-task",
    summary="Document current mailbox sizes",
    parent="ITPROJ-43"
)
# Returns: {"key": "ITPROJ-44", "url": "https://..."}
```

---

### update_issue

Update fields on an existing issue.

**Parameters:**
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| issue_key | string | Yes | Issue key |
| summary | string | No | New title |
| description | string | No | New description |
| priority | string | No | Resolved against the issue's edit screen (same matching as create) |
| assignee | string | No | Email or account ID |
| labels | list[str] | No | Replaces existing labels |
| components | list[str] | No | Replaces existing components |
| fields | dict | No | Any editable field by name |
| parent | string | No | New parent key (checked by hierarchy level) |

**Note:** At least one field must be provided.

**Returns:**
```json
{
  "key": "ITPROJ-42",
  "updated": "2026-02-04T16:00:00.000-0600"
}
```

**Estimates (Time tracking):**
```python
update_issue("ENG-9", fields={"timetracking": "3h"})                                   # set Original estimate
update_issue("ENG-9", fields={"timetracking": {"originalEstimate": "3h", "remainingEstimate": "2h"}})
update_issue("ENG-9", fields={"timetracking": {"originalEstimate": ""}})              # clear (null / "" work too)
# -> {"key": "ENG-9", "updated": "...", "timetracking": {}}   (read back after the write)
```
A clear is sent as Jira's `update` / `edit` operation (the `fields` form is a silent no-op, see API-QUIRKS);
Jira clears the Remaining estimate with it. The result carries `timetracking` as read back; a value that
does not read back as asked raises `not_applied: ...` (also for a raw `custom_fields={"timetracking": ...}`).

---

### add_comment

Add a comment to an issue.

**Parameters:**
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| issue_key | string | Yes | Issue key |
| body | string | Yes | Comment text |

**Returns:**
```json
{
  "comment_id": "10067",
  "created": "2026-02-04T16:30:00.000-0600"
}
```

---

### transition_issue

Move an issue through its workflow.

**Parameters:**
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| issue_key | string | Yes | Issue key |
| transition_name | string | Yes | Target status (case-insensitive) |

**ITPROJ Workflow:**
```
Backlog → To Do → In Progress → In Review → Done
```

From "In Review", additional transitions:
- `Needs Change` → back to In Progress
- `Blocked`

**Returns:**
```json
{
  "key": "ITPROJ-42",
  "new_status": "In Progress",
  "transitioned": "2026-02-04T17:00:00.000-0600"
}
```

**Error (invalid transition):**
```
ValueError: Transition 'Done' not available for ITPROJ-42. Available: To Do, In Progress
```

---

### get_transitions

Get available transitions for an issue's current status.

**Parameters:**
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| issue_key | string | Yes | Issue key |

**Returns:**
```json
[
  {"id": "3", "name": "In Progress"},
  {"id": "4", "name": "In Review"}
]
```

---

### delete_issue

⚠️ **PERMANENTLY delete an issue. Cannot be undone.**

For normal workflow, use `transition_issue` to move to "Done" instead.
This is for cleanup and testing only.

**Parameters:**
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| issue_key | string | Yes | Issue key |
| confirm_delete | boolean | Yes | Must be `true` (safety check) |

**Note:** Subtasks must be deleted before their parent tasks.

**Returns:**
```json
{
  "key": "ITPROJ-50",
  "deleted": true,
  "deleted_at": "2026-02-05T02:46:10.029156+00:00"
}
```

**Error (no Delete issues permission):**
```
ValueError: Jira HTTP 403 Forbidden on DELETE /rest/api/3/issue/ENG-441; errorMessages=[...]; request_id=...;
hint: the token user needs the 'Delete issues' permission in this project's permission scheme (nothing was deleted)
```

**Error (without confirmation):**
```
ValueError: delete_issue requires confirm_delete=True. This will permanently
delete ITPROJ-50 and cannot be undone. Consider transition_issue to 'Done' instead.
```

---

### attach_file

Upload a file attachment to an issue.

**Parameters:**
| Parameter | Type | Required | Description |
|-----------|------|----------|-------------|
| issue_key | string | Yes | Issue key |
| file_path | string | Yes | Path to file (supports ~ and relative paths) |
| filename | string | No | Override filename in Jira |

**Example:**
```python
attach_file(
    issue_key="ITPROJ-42",
    file_path="~/Documents/migration-plan.pdf"
)
# Returns: {"key": "ITPROJ-42", "filename": "migration-plan.pdf", "id": "10001", "size": 245678}

# With custom filename
attach_file(
    issue_key="ITPROJ-42",
    file_path="/tmp/report.pdf",
    filename="Q1-Migration-Report.pdf"
)
```

**Returns:**
```json
{
  "key": "ITPROJ-42",
  "filename": "migration-plan.pdf",
  "id": "10001",
  "size": 245678
}
```

**Errors:**
- `FileNotFoundError` if file doesn't exist
- `ValueError` if issue not found or attachments disabled

---

### Worklogs

Rules (same as mdrn-jira `_tools/log_time.py`, HOW-WE-LOG-TIME.md): never on an Ask (type or `ask` label) or any level 1+ issue (Epic, Engagement, Initiative: `issuetype.hierarchyLevel >= 1`, else by name); Billing / Billing role come from the issue, else the nearest parent; an `MCF-*` issue with no Billing is refused; `0 < hours <= 12`; `start` is HH:MM America/Chicago on `date` (US DST rule). Users are not notified. A worklog with the same start and duration already on the issue is reported `already_logged` and never posted twice.

```python
get_worklogs("ENG-87")              # {issue_key, count, total_hours, worklogs: [{id, author, started, hours, comment}]}
add_worklog("ENG-87", 0.25, "CHI step 0 captures", date="2026-12-04", start="17:05")              # result: preview
add_worklog("ENG-87", 0.25, "CHI step 0 captures", date="2026-12-04", start="17:05", apply=True)  # result: posted, worklog_id
log_worklogs_csv(r"C:\...\JIRA-LOAD-2026-12-04.csv")              # preview table
log_worklogs_csv(r"C:\...\JIRA-LOAD-2026-12-04.csv", apply=True)  # posts the ok rows
```

CSV columns: `key, action, hours, date, start, text, status`. Only `action=worklog` rows whose status does not start with `POSTED` are used. Every row is checked first; with `apply=True` nothing is posted if any row is refused. Posting stops at the first error (later rows `not_posted`). The CSV is not edited: mark posted rows `POSTED worklog <id>` from the returned `rows`.

---

## Site admin

Needs Jira administrator rights. Every write returns a preview (`result: "preview"`) unless `confirm=True` (`delete_filter`: `confirm_delete=True`). Fields and screens are given by id or exact name (any case).

| Tool | Does | Refuses |
|---|---|---|
| `list_field_options(field)` | contexts, each with options `id, value, disabled, order` | system fields |
| `add_field_option(field, value, context=None, position=None, pin_last=None)` | `position`: `None`/`"last"`, `"<option to follow>"`, or `"alpha"` (its A-Z place, before the `pin_last` values) | duplicates (any case, disabled too); several contexts without `context=`; `"alpha"` when the field is not A-Z today, or on Billing |
| `set_field_option(field, value, disabled=None, new_value=None)` | disable / enable / rename | a rename onto an existing value; there is no delete |
| `order_field_options(field, order=None, sort="alpha", pin_last=None)` | explicit `order` (the rest keep their order after it) or A-Z with `pin_last` at the end; reads back after applying (`not_applied` if Jira kept the old order) | alpha on Billing (explicit order only); values that are not options |
| `update_filter(filter_id, jql=None, name=None, description=None)` | old vs new; JQL validated (strict) first; reads back | invalid JQL |
| `delete_filter(filter_id, confirm_delete=False)` | preview: name, JQL, boards | a filter a board uses |
| `list_screens(project_key=None, name_contains=None, with_fields=None)` | with `project_key`: the project's screens and which work type / operation uses each; tabs and fields when filtered | |
| `add_field_to_screen(screen, field, tab=None)` | first tab, or the named tab | a field already on the screen |

```
order_field_options("Client", sort="alpha", pin_last=["Unknown", "MDRN (internal)", "Cross-client"])
add_field_option("Client", "Acme", position="alpha", pin_last=["Unknown", "MDRN (internal)", "Cross-client"])
```

`set_field_description(field, text)`: custom fields only; preview, then `confirm=True` applies and reads back. Filter descriptions: `update_filter(description=)`.

---

## Many issues and views

| Tool | Does | Notes |
|---|---|---|
| `bulk_update(keys=None, jql=None, fields=None, parent=None, confirm=False)` | one table of `key, field, old, new` (unchanged rows marked), then one apply | `fields` by name as `update_issue`; every issue checked against its own edit screen and the hierarchy first, nothing written if any is refused; writes without notifying, stops at the first error; max 200; no time tracking (use `update_issue`) |
| `move_issues(keys, new_issue_type, target_parent=None, confirm=False)` | changes work type in the same project through Jira's bulk move | preview shows each issue's old / new type and level, parent fit, children that could not stay; refused until those are re-parented (`bulk_update parent=`); a Sub-task type needs `target_parent`; status may map to the new workflow's default; apply polls the task and reads the types back |
| `worklog_report(since, until, jql=None, client=None, out_csv=None, include_children=True, overwrite=False)` | CSV of every worklog in the range: `worklog_id, date, started, author, hours, issue, issue_type, summary, billing, billing_role, client, epic, epic_summary, level2, level2_type, level2_summary, comment` | Billing / role / Client = the issue's own value, else the nearest ancestor's; scope = `jql` (+ descendants) and/or resolved `client`, else every issue with a worklog in the range; CSV under `C:\data\exports` (env `JIRA_EXPORT_ROOT`); returns totals by client, billing, role, author. Hours only |
| `get_tree(key, depth=3)` | the issue and its descendants in tree order | own and resolved Billing, Client, Budget, Rolled-up hours, hours logged (own and subtree) |
| `get_edit_fields(issue_key)` | the edit screen's fields with allowed values | `describe_create` covers create screens |
| `list_automation_rules(project_key=None, name_contains=None, with_trigger=True)` | rules: state, scope (project keys), trigger type, component count | read-only; Automation public API via the site gateway; no last-run time |
| `get_automation_rule(uuid)` | the rule as JSON `{rule, connections}` | the template shape for `create_automation_rule` |
| `create_automation_rule(spec_json, confirm=False)` | creates from an exported-rule spec, **always DISABLED**; reads back | ids / uuids in the spec are dropped; same name (any case) refused |
| `set_automation_rule_state(uuid, enabled, confirm=False)` | enable / disable, read back | enabling is Mike's call |
| `delete_automation_rule(uuid, confirm_delete=False)` | deletes a disabled rule | an enabled rule is refused |
| `run_automation_rule(rule, issue_key, confirm=False)` | runs a manual-trigger rule on one issue (async) | only rules Jira offers for that issue; scheduled and event rules cannot be run from the API |

## Fields, versions, projects

| Tool | Does | Refuses / notes |
|---|---|---|
| `create_field(name, type, description=None, confirm=False)` | `type`: url, text, paragraph, number, select, multiselect, date, labels; global context | a name used by a live or trashed field (any case); then `add_field_to_screen`, `add_field_option` |
| `list_trashed_fields()` / `restore_field(field, confirm=False)` | the trash; restore by id or name | |
| `trash_field(field, confirm_trash=False)` | to Jira's trash (restorable 60 days) | preview shows how many issues hold a value; system fields refused |
| `create_version(project, name, release_date=None, description=None, confirm=False)` | a fix version | duplicate names; set it with `bulk_update(fields={"Fix versions": name})` (replaces the list) |
| `move_issues(..., target_project=None, drop_parent=False)` | cross-project moves (keys change; the old key redirects), Sub-task → Task without a parent | |
| `delete_project(key, export_path=None, confirm_delete=False)` | project to Jira's trash (60 days) | needs a non-empty export under `C:\data\exports`; Mike decides |

Not possible through the public API: board column mapping (`PUT /rest/agile/1.0/board/{id}/configuration` → 405), running scheduled or event rules. GET `/rest/api/3/field` lags a just-created field; the tools fall back to `/field/search`.

---

## Common Workflows

### Project Decomposition

Transform a project spec into Jira hierarchy:

```
1. Create Epic for the project
2. Create Tasks for each phase
3. Create Subtasks for specific deliverables
4. Add comments with context from specs
```

### Issue Triage

Handle an informal request:

```
1. Search for existing similar issues
2. If duplicate: add comment to existing issue
3. If new: create issue with appropriate type
4. Set priority based on urgency
5. Assign if owner is clear
```

### Status Updates

Track progress:

```
1. Get issue details
2. Update description with new information
3. Transition to next status
4. Add comment documenting the change
```

---

## Tips

### JQL Shortcuts
- `currentUser()` - Your account
- `-7d` - Last 7 days
- `text ~ "keyword"` - Full text search
- `ORDER BY updated DESC` - Sort by recently updated

### Project Selection
- Use **ITPROJ** for project work with hierarchy
- Use **ITHELP** for service requests and incidents

### Workflow Notes
- Issues start in **Backlog** status
- Can't skip workflow steps (must follow sequence)
- **Done** has no further transitions
