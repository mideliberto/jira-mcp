# jira-mcp Tool Reference

Jira Cloud integration server (30 tools; this page covers the core ones). Sites: PWP, CMA, MDRN.

## Prerequisites

- Jira Cloud account (pwphealth.atlassian.net)
- API token from https://id.atlassian.com/manage-profile/security/api-tokens
- See [README.md](../README.md) for setup instructions

---

## Search & Read (2 tools)

| Tool | Description | Parameters |
|------|-------------|------------|
| `search_issues` | Search with JQL | `jql`, `max_results`, `fields` (extra field ids, e.g. `timetracking`, come back raw), `next_page_token` |
| `get_issue` | Get full issue details | `issue_key` → also `timetracking`, `aggregatetimeoriginalestimate`, `aggregatetimespent` |

---

## Create & Update (4 tools)

| Tool | Description | Parameters |
|------|-------------|------------|
| `describe_create` | What a project/type accepts | `project`, `issue_type?` → issue_types, required/optional fields with allowed values, priorities, parent (required/optional) + parent_types, defaults |
| `create_issue` | Create epic/task/subtask | `project`, `issue_type`, `summary`, `description`, `priority`, `assignee`, `labels`, `components`, `fields`, `parent` (`parent_key` / `epic_link` = aliases), `work_type`, `risk_level`, `approvers`, `affected_systems`, `implementation_window_start`, `implementation_window_end`, `rollback_plan`, `custom_fields`, `vault_id`, `cma_fields`, `original_estimate` |
| `update_issue` | Update issue fields | `issue_key`, `summary`, `description`, `priority`, `assignee`, `labels`, `components`, `fields`, `parent`, `work_type`, `risk_level`, `approvers`, `affected_systems`, `implementation_window_start`, `implementation_window_end`, `rollback_plan`, `custom_fields`, `vault_id`, `cma_fields` |
| `add_comment` | Add comment to issue | `issue_key`, `body` |

### Value resolution

create_issue / update_issue read the project's create (or the issue's edit) screen, cached 10 minutes, and
resolve values before calling Jira:

- **Issue type, priority, select / multi-select / radio options:** exact match in any case, then a unique
  prefix (`"mdrn"` → `MDRN (internal)`).
- **Priority:** omit it for the project default (no `Medium` is sent any more). Aliases apply only when there is
  no exact match: `urgent` / `critical` / `highest` → the scheme's top, `high` ↔ `P2`, `medium` ↔ `P3`,
  `low` ↔ `P4`, `lowest` → the bottom. Schemes differ per project (MDRN ENG accepts only P1-P4).
- **`fields={"<field name>": value}`:** names come from the screen (no `customfield_` ids). Dates, numbers, users
  (email or accountId), labels and text are encoded by type. Reserved names (project, issuetype, summary,
  description, priority, parent) are refused; use the dedicated arguments. `custom_fields` stays the raw escape
  hatch and is passed through untouched.
- **`parent`:** epic for a standard issue, standard issue for a sub-task; a sub-task without one, or a parent
  of the wrong level, is refused with each level's types named. `parent_key` / `epic_link` are aliases
  (`epic_link` no longer writes `customfield_10014`).
- **Refusals (nothing sent):** `invalid_value: <field> '<given>' for <project>/<type>; allowed: [...]`,
  `unknown_field: ...`, `reserved_field: ...`, `missing_parent` / `invalid_parent`.
- **Jira 400s** on create/update come back with the allowed values for each failing field appended.
- **Time tracking:** `original_estimate="3h"` on create, or `fields={"timetracking": "3h" | {"originalEstimate":
  ..., "remainingEstimate": ...}}` on create / update. Durations use w/d/h/m units (bare numbers refused).
  On update, `""` / `null` clears (sent as the `update` / `edit` operation; the `fields` form is a silent no-op)
  and the result carries `timetracking` as read back; `not_applied` if it does not read back as asked.
- **`JIRA_DEFAULTS`** env (per registration): `{"fields": {...}, "projects": {"KEY": {...}}}`. A default
  applies only when the field is on that screen and the caller didn't set it; the result lists
  `defaults_applied`.

---

## Workflow (2 tools)

| Tool | Description | Parameters |
|------|-------------|------------|
| `get_transitions` | Get available transitions | `issue_key` |
| `transition_issue` | Move through workflow | `issue_key`, `transition_name` |

---

## Delete (1 tool)

| Tool | Description | Parameters |
|------|-------------|------------|
| `delete_issue` | Permanently delete issue | `issue_key`, `confirm_delete` |

---

## Users (1 tool)

| Tool | Description | Parameters |
|------|-------------|------------|
| `search_users` | Find users by name/email | `query`, `max_results` |

### search_users

Find Jira users by name or email to get account IDs for user fields.

**Parameters:**
- `query` (str, required) - Name or email to search
- `max_results` (int, optional) - Maximum results (default 10)

**Returns:**
```python
{
    'users': [
        {
            'accountId': '712020:cddcfda5-f300-4dcb-b3c0-57dd7683978e',
            'displayName': 'Shari Clark',
            'emailAddress': 'sclark@pwphealth.com',
            'active': True
        }
    ],
    'count': 1
}
```

**Example - Finding a user for approvers:**
```python
# Find the approver
result = search_users("Shari Clark")
shari_id = result['users'][0]['accountId']

# Use in create_issue
create_issue(
    project='ITCM',
    issue_type='Standard Change',
    summary='Upgrade firewall',
    approvers=[{'accountId': shari_id}]
)
```

**Common searches:**
- Full name: `"Shari Clark"`
- Email: `"sclark@pwphealth.com"`
- Partial: `"Clark"` (returns all matches)

---

## Attachments (1 tool)

| Tool | Description | Parameters |
|------|-------------|------------|
| `attach_file` | Upload file to issue | `issue_key`, `file_path`, `filename` |

### attach_file

Upload a file attachment to a Jira issue.

**Parameters:**
- `issue_key` (str, required) - Issue key like "ITPROJ-123"
- `file_path` (str, required) - Path to file (supports ~ and relative paths)
- `filename` (str, optional) - Override filename in Jira

**Returns:**
```python
{
    'key': 'ITPROJ-123',
    'filename': 'report.pdf',
    'id': '10001',
    'size': 245678
}
```

**Example:**
```python
attach_file(
    issue_key="ITPROJ-42",
    file_path="~/Documents/migration-plan.pdf"
)
```

---

## Projects

| Project | Purpose | Issue Types |
|---------|---------|-------------|
| ITPROJ | IT Projects | Epic, Task, Sub-task |
| ITHELP | IT Help Desk | Service request, Incident, Question |
| ITCM | Change Management | (varies) |

---

## Workflows

### ITPROJ Workflow

```
Backlog → To Do → In Progress → In Review → Done
```

Additional transitions from In Review:
- `Needs Change` → back to In Progress
- `Blocked`

### Notes

- Issues start in **Backlog** status
- Can't skip workflow steps (must follow sequence)
- **Done** has no further transitions (terminal state)

---

## JQL Examples

```
project = ITHELP AND status = Open
assignee = currentUser() AND resolution = Unresolved
text ~ "email migration"
created >= -7d
project = ITPROJ AND type = Epic
ORDER BY updated DESC
```

---

## Issue Hierarchy

```
Epic (ITPROJ)
└── Task (epic_link → Epic key)
    └── Sub-task (parent_key → Task key)
```

**Creating hierarchy:**

```python
# 1. Create Epic
create_issue(project="ITPROJ", issue_type="Epic", summary="Q1 Migration")

# 2. Create Task under Epic
create_issue(project="ITPROJ", issue_type="Task", summary="Phase 1", epic_link="ITPROJ-42")

# 3. Create Subtask under Task
create_issue(project="ITPROJ", issue_type="Sub-task", summary="Document requirements", parent_key="ITPROJ-43")
```

---

## Custom Fields

PWP Jira projects use custom fields that vary by project. Use friendly parameter names instead of cryptic `customfield_XXXXX` IDs.

### ITHELP

| Parameter | Description | Values |
|-----------|-------------|--------|
| `work_type` | Work Type (required) | Hardware, Software, Access, Network, Security, Maintenance, Other |

```python
create_issue(
    project="ITHELP",
    issue_type="[System] Service request",
    summary="Printer not working",
    work_type="Hardware"
)
```

### ITCM (Change Management)

| Parameter | Description | Values |
|-----------|-------------|--------|
| `work_type` | Work Type | Hardware, Software, Access, Network, Security, Maintenance, Other |
| `risk_level` | Risk Level | Low, Medium, High |
| `approvers` | Approvers list | `[{"accountId": "..."}]` |
| `affected_systems` | Affected Systems | List of strings |
| `implementation_window_start` | Start time | ISO datetime |
| `implementation_window_end` | End time | ISO datetime |
| `rollback_plan` | Rollback Plan | Plain text |

```python
create_issue(
    project="ITCM",
    issue_type="Standard Change",
    summary="Deploy new monitoring agent",
    work_type="Software",
    risk_level="Low",
    rollback_plan="Uninstall agent via MDM"
)
```

### get_issue Returns Friendly Names

```python
issue = get_issue("ITCM-1")
# Returns:
{
    'key': 'ITCM-1',
    'summary': '...',
    'work_type': {'value': 'Software'},
    'risk_level': {'value': 'Low'},
    'custom_fields': {  # Unknown fields preserved here
        'customfield_10099': '...'
    }
}
```

### Escape Hatch

For unmapped fields, use `custom_fields` parameter with raw field IDs:

```python
create_issue(
    project="ITCM",
    issue_type="Standard Change",
    summary="...",
    custom_fields={"customfield_10099": {"value": "something"}}
)
```

---

## Notes

- Priority values: "High", "Medium", "Low"
- Labels and components arrays replace existing values on update
- `delete_issue` requires `confirm_delete=True` (safety check)
- Subtasks must be deleted before their parent tasks
