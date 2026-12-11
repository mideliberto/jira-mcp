# Jira MCP

MCP server for Jira Cloud integration, enabling Claude to manage SITE-A work items.

## Features

- **Search issues** with JQL (Jira Query Language)
- **Get issue details** with full context
- **Create issues** with full hierarchy support (Epic → Task → Subtask)
- **Update issues** - modify fields, priority, assignee
- **Add comments** to document decisions and progress
- **Add internal notes** - JSM agent-only comments (hidden from customer portal)
- **Get comments** - fetch comment history (flags JSM internal comments)
- **Delete comments** - remove a comment by ID with safety confirmation (⚠️ permanent)
- **Transition issues** through workflow states
- **Get transitions** - discover available workflow options
- **Delete issues** - cleanup with safety confirmation (⚠️ permanent)
- **Search users** - resolve names/emails to account IDs
- **Attach files** to issues
- **Worklogs** - `add_worklog` (preview by default, `apply=True` posts), `get_worklogs`, `log_worklogs_csv`
  (batch from a `key,action,hours,date,start,text,status` CSV). Refused on an Ask or any level 1+ issue (Epic, Engagement, Initiative), Billing resolved up the parent
  chain, duplicates (same start + duration) reported `already_logged`. See [docs/USAGE.md](docs/USAGE.md#worklogs).
- **Site admin** (Jira administrator) - select options (`list_field_options`, `add_field_option`,
  `set_field_option` disable/rename, no delete, `order_field_options` A-Z with pinned tail or explicit order),
  saved filters (`update_filter`, `delete_filter`), screens (`list_screens`, `add_field_to_screen`). Every write
  previews; `confirm=True` applies. `set_field_description`. See [docs/USAGE.md](docs/USAGE.md#site-admin).
- **Many issues** - `bulk_update` (same fields / parent on many issues, one preview table) and `move_issues`
  (change work type, e.g. Epic → Story, via Jira bulk move; children and parent checked first).
- **Views** - `worklog_report` (worklogs with resolved Billing / role / Client and Epic / Engagement chain to a CSV;
  hours only), `get_tree`, `get_edit_fields`. See [docs/USAGE.md](docs/USAGE.md#many-issues-and-views).
- **Automation** - list, export, create (always disabled), enable / disable, delete, run a manual rule on an issue. Component shapes Jira saves: [docs/AUTOMATION-RULE-GRAMMAR.md](docs/AUTOMATION-RULE-GRAMMAR.md).
- **Fields, versions, projects** - `create_field`, trash / restore fields, `create_version`, cross-project
  `move_issues`, `delete_project` (trash with undo, export required). See [docs/USAGE.md](docs/USAGE.md#fields-versions-projects).
- **JSM requests** - `list_request_types`, `create_request` (servicedesk request API, so Request Type and SLAs are set;
  non-form fields set silently after), `set_request_type` (fix an issue made with `create_issue`).
- **Components** - `create_component`, `update_component` (rename / description; duplicates refused).
- **Worklog edits** - `delete_worklog`, `update_worklog`, `move_worklog` (re-home hours; if the target already has the
  same start and duration, only the original is deleted). Estimate left alone, users not notified.
- **Field diagnostics** - `explain_field` (why a field is or isn't editable on an issue: edit screen, field
  configuration, contexts, and the fix call), `set_field_visibility` (show / hide in a field configuration).
- **Resolves values for the caller** (create/update): issue type, priority and select options match in any case
  or by unique prefix; priority aliases (`high` ↔ `P2`, `urgent` → top); `fields={"Client": "MCF"}` by field
  name; `parent=` for epics and sub-tasks, checked against the hierarchy. Bad values are refused before Jira is
  called, with the allowed values listed. See [docs/jira-mcp.md](docs/jira-mcp.md#value-resolution).
- **`describe_create(project, issue_type?)`** - what a project accepts: types, required fields, allowed values,
  priorities, parent rules, this registration's defaults
- **Per-registration defaults** via `JIRA_DEFAULTS` env

## Installation

```bash
cd ~/dev/jira-mcp

# Create virtual environment
uv venv
source .venv/bin/activate

# Install dependencies
uv pip install -e .
```

## Configuration

### 1. Set up credentials

Generate an encryption key:
```bash
python3 -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Set the environment variable:
```bash
export JIRA_ENCRYPTION_KEY='your-generated-key'
```

Run the setup script:
```bash
python scripts/setup_credentials.py
```

### 2. Configure Claude Desktop

Add to your Claude Desktop config (`~/Library/Application Support/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "jira-pwp": {
      "command": "uv",
      "args": [
        "--directory",
        "/Users/mike/dev/jira-mcp",
        "run",
        "jira-mcp"
      ],
      "env": {
        "JIRA_ENCRYPTION_KEY": "your-encryption-key"
      }
    }
  }
}
```

Optional env:
- `JIRA_CONFIG_PATH`: credentials file for a site other than the default.
- `JIRA_DEFAULTS`: JSON defaults applied on create when the field is on the screen and the caller didn't
  set it, e.g. `{"fields": {"Client": "MCF"}, "projects": {"ENG": {"Client": "MDRN (internal)"}}}`.
  The result reports `defaults_applied`.

### 3. Restart Claude Desktop

The Jira tools will appear in the tools panel.

## Quick Start

### Search for issues
```
Search for open issues in ITHELP
```

### Create an issue
```
Create a task in ITPROJ to review the Q1 budget
```

### Update an issue
```
Set ITPROJ-42 to high priority
```

### Transition an issue
```
Move ITPROJ-42 to In Progress
```

## Projects

| Project | Purpose | Issue Types |
|---------|---------|-------------|
| ITPROJ | IT Projects | Epic, Task, Sub-task |
| ITHELP | IT Help Desk | Service request, Incident, Question |
| ITCM | Change Management | (varies) |

## Errors

A failed Jira call reports Jira's own reason, never a bare `403 Client Error`:

```
Jira HTTP 403 Forbidden on DELETE /rest/api/3/issue/ENG-441; errorMessages=[...]; errors={...}; request_id=<x-arequestid>
```

Report it verbatim; `request_id` is what Atlassian support asks for. Library callers get `JiraHTTPError` (a `requests.HTTPError` with `.response`) from `response.raise_for_status()`.
`delete_issue` on a 403 adds a hint: the token user needs **Delete issues** in that project's permission scheme.

## Documentation

- [USAGE.md](docs/USAGE.md) - Complete tool reference with examples
- [API-QUIRKS.md](docs/API-QUIRKS.md) - Jira API gotchas and field formats

## Development

```bash
# Run tests
python -m pytest tests/

# Test connection
python scripts/test_connection.py

# Run server directly
python -m jira_mcp.server
```

## License

MIT
