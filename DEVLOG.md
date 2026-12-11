# DEVLOG

## 2026-12-11

### Fix: transition_issue sets a resolution (LG-0759, handoff 2026-12-11_0815)
**Origin:** MDRN: Done issues have no resolution; asked for a transition-screen tool. Mike, Fri Dec 11 2026: "yes".
**Finding:** the screens exist (Resolution required on every ENG Done transition); the API skips required screen fields and the tool never sent one. No workflow change needed, so no workflow-editing tool built.
**Changes:** transitions.py (new) behind `transition_issue(issue_key, transition_name, resolution=None)`: resolution by name or id, refused if not offered; Done-category transitions default to "Done"; read back. Interface: one optional parameter, same tool count (69).
**Live (2026-12-11):** scratch ENG-632: Done (default) -> Done + Won't Do -> invalid refused -> In Progress (cleared); deleted. ENG has 20 Done issues with no resolution, MDRN 0, DESK 1.
**Tests:** 6 new, 425 passed (red on dc6a99a: 1 failed).

## 2026-12-10

### Fix: stale 10-minute screen cache (LG-0757); explain_field, set_field_visibility (handoff 2026-12-10_1400)
**Origin:** MDRN: Billing added to the MDRN Epic screen (10048) but still "not on the MDRN-164 edit screen". Mike, Thu Dec 10 2026: "go please".
**Finding:** Jira had it right (10048 is the Epic edit screen; Billing on it, not hidden, context covers MDRN; editmeta offers it on MDRN-164 and MDRN-1). The server's 10-minute screen cache was stale. list_screens' "Epic: default" mapping is correct (the scheme's default screen serves create / edit / view).
**Changes:** resolve.encode_fresh (re-read the screen once before refusing an unknown field / value); used by create_issue, update_issue, bulk_update, create_request. resolve.invalidate after every schema write (admin options and screens, fields_admin, versions, components). get_edit_fields reads Jira directly. field_explain.py (new): explain_field, set_field_visibility. 69 tools.
**Live (2026-12-10, read-only):** explain_field MDRN-164 / MDRN-1 Billing: editable; DESK-1 Rolled-up hours: names screen 10055 and the add_field_to_screen call; DESK-1 Billing editable. set_field_visibility preview only (Default Field Configuration). /fieldconfigurationscheme/project is empty for every project here (DESK too), handled as "unknown".
**Tests:** 419 passed (red on 2b35267: 4 failed).

### delete_worklog, update_worklog, move_worklog (handoff 2026-12-10_1350)
**Origin:** MDRN: re-homed hours (re-logged on the right issue) left the originals live, counted twice in the nightly Rolled-up hours reconcile; Mike's automate-first rule. Mike, Thu Dec 10 2026: "do the 1350 please".
**Changes:** worklog_edit.py (new). delete (refuses an id not on the issue), update (hours / date / start / text; unchanged parts kept; add_worklog limits), move (target checked with the add_worklog rules; copy keeps start, duration, text; author = API user; target already holding the same start + duration -> delete only). All: preview by default, confirm=True, adjustEstimate=leave, notifyUsers=false, read back. 67 tools.
**Live (2026-12-10):** scratch ENG-617 / ENG-618: add 0.5 h, update to 0.25 h at 10:15, move A -> B, re-log + move (delete only), delete; both issues deleted. Previews of the handoff's 5 first-use rows (ENG-303 10077, ENG-16 10068, ENG-161 10094, ENG-457 10090, ENG-57 10088 -> 0.25 h): totals as expected.
**Tests:** 9 new, 412 passed.

## 2026-12-09

### JSM request tools + component tools (handoffs 2026-12-09_1837, 2026-12-09_1805 addendum 2)
**Origin:** MDRN: DESK requests made with create_issue have Request Type null (DESK-9, DESK-10), breaking JSM comments and SLAs; the G5 re-map needs new ENG components. Mike, Wed Dec 9 2026: "yes proceed".
**Changes:** jsm.py (new): list_request_types, create_request (POST /rest/servicedeskapi/request with the form's fields; other fields, including edit-screen-only ones like Billing checked against the latest same-type issue's edit screen, set after with notifyUsers=false; read back), set_request_type (vp-origin field; changes Task -> the request type's issue type). components.py (new): create_component, update_component. 64 tools.
**Live (2026-12-09):** list_request_types DESK (14 types, forms); create_request previews on DESK (Partner escalation: request; Billing edit-only resolved; bad values refused with the allowed list); set_request_type DESK-9 preview (Task -> [System] Service request); scratch ENG component created, renamed, duplicate refused, deleted.
**Live apply (Mike: "yes", 2026-12-09):** create_request DESK "Partner escalation: request" with Client, Partner ref and Billing (edit-only): created, read back, deleted. set_request_type failed (LG-0755), fixed: bulk move first, then the request type; scratch Task -> Emailed request read back OK, deleted.
**Tests:** 404 passed.

### Fix: create_automation_rule 400 without authorAccountId + actor (handoff 2026-12-09_1805)
**Origin:** MDRN's first live create (spec built from the D-A5 template, author and actor removed): preview OK, create 400 "body could not be parsed".
**Changes:** automation.py: the create fills `authorAccountId` (/myself) and `actor` (Automation for Jira, `AUTOMATION_APP_ACCOUNT`) when missing, checks the actor's shape, and shows both in the preview.
**Live (2026-12-09):** bisect: author only 400, actor only 400, both 201. Through the tool: MDRN's exact spec, an ENG+MDRN scope (project/10007 + project/10004) and a site-wide scope (`ari:cloud:jira::site/<cloudId>`), each created disabled, read back and deleted; 10 rules after.
**Ledger:** LG-0754. **Tests:** 2 new, 396 passed (red on 9935713: 3 failed).

### Automation writes, field lifecycle, versions, cross-project moves, project delete (handoffs 2026-12-09_1450, _1507; 1313 item 3c)
**Origin:** Mike, Wed Dec 9 2026: "if Jira building can be automated, it is automated"; "go on all" (including the trash and project-delete tools).
**Changes:** automation.py + get / create (always disabled) / set state / delete / run manual rule; fields_admin.py create_field, list_trashed_fields, restore_field, trash_field; versions.py create_version; move_issues target_project + drop_parent; projects_admin.py delete_project (export required, enableUndo). 59 tools.
**Live (2026-12-09):** scratch rules created disabled, state set, deleted (count back to 10); manual rules offered for DESK-1 listed, run previewed only (they route real tickets); **Contract link (cf 10144, URL) created and added to ENG: Kanban Epic Screen (10070)** as the handoff asked; trash preview cf 10085: 11 issues hold a value; MDRN-14 / MDRN-15 -> ENG previews (MDRN-14 has 3 children); version preview on ENG; MCF project delete preview (MCF Support, 378 issues, no boards); board column PUT -> 405 (no API).
**Not run live:** enabling a rule, run_automation_rule invocation, trash / restore / delete_project / move apply, create_version apply.
**Ledger:** LG-0752 (missed 3c), LG-0753 (/field lag). **Tests:** 394 passed.

### Site admin tools + search by field name (handoff 2026-12-09_1313_pc_dev_jira-mcp-admin-tools-options-filters-screens, items 1-8)
**Origin:** Mike, Wed Dec 9 2026: "we need to extend the jira tool to handle this", "Can you have it sort the options on a custom field too?". MDRN click-list steps F and G.
**Changes:**
- `admin.py` (new): list_field_options, add_field_option, set_field_option, order_field_options, update_filter, delete_filter, list_screens, add_field_to_screen. Writes preview unless `confirm=True`; no option delete; Billing never alpha-sorted; delete_filter refused while a board uses the filter. 41 tools.
- `JiraClient._all_fields` (cached field list, refetch on an unknown name) and `_field_id`; `search_issues(fields=)` takes names ("Billing") and returns them under the name given.
- Item 8 "search drops custom fields" was a stale MDRN server (since 2026-12-02); the repo returned them since c2e227d. Ledger LG-0751.
**Live (read-only / preview, 2026-12-09):** admin rights yes; Client order preview A-Z with the 3 pins; PPP and Oberweis already on Client; Program (cf 10104) has no "MCF Network Modernization" option; filter 10029 not found for this token; Billing alpha refused; Billing already on the ENG Epic screen.
**Commits:** 7dfb819 (search names), 77c18de (admin tools).
**Tests:** 330 passed.

### Many issues, views, automation (same handoff, items 9-15)
- `bulk_update.py`: bulk_update (keys or JQL, fields / parent, one preview table, all-or-nothing check, no notify, max 200).
- `move_issues.py`: move_issues via POST /rest/api/3/bulk/issues/move + /bulk/queue polling; refuses while children could not stay or the parent no longer fits.
- `reports.py`: worklog_report (CSV under C:\data\exports), get_tree, get_edit_fields.
- `admin.py`: set_field_description. `automation.py`: list_automation_rules (Automation public API through /gateway/api/automation/..., API-token auth works on MDRN).
- 48 tools.
**Live (2026-12-09, previews and reads only):** bulk_update preview on parent = ENG-105 (9 rows) and a re-parent; the 200 cap refused all ENG Tasks; move_issues ENG-110 -> Story refused (5 Task children), ENG-119 preview OK; get_tree ENG-105 (15 rows, Billing / Client resolved from the Epic); worklog_report MCF 2026-12-01..08: 12 worklogs, 4.75 h (SOW 4.25, IR 0.5); 10 automation rules listed with scope and trigger.
**Automation import test (Mike: "do the test", 2026-12-09):** exported D-A5 (GET rule/{uuid}), created a DISABLED renamed copy with POST rule/ ({"rule": ..., "connections": []}) -> 201 ruleUuid; read back: same name, state, trigger and component types; DELETE rule/{uuid} -> 200, then 404; rule count back to 10. The create refuses a body that still carries `uuid` ("Can't create a rule with a UUID that already exists"): strip rule.uuid / created / updated and every trigger / component / condition `id`, `parentId`, `conditionParentId`. So rules can be loaded from JSON specs; no tool built yet (a write tool needs Mike's go on its shape).
**Named limits:** the move_issues and bulk_update apply paths have not run live (no writes without Mike); search_issues takes a one-word lowercase name as an id (capitalise it, e.g. "Client").
**Tests:** 365 passed.

### Worklogs refused above level 0 (handoff 2026-12-09_0811_pc_dev_jira-mcp-refuse-worklogs-above-level-0)
**Origin:** MDRN Jira on Premium (Tue Dec 8 2026) with Engagement / Initiative at level 2; time is never logged above level 0.
**Changes:** `_resolve` refuses `issuetype.hierarchyLevel >= 1` ("<KEY> is an Engagement (level 2): ..."), name fallback when the level is missing; docstrings, server instructions, README, USAGE reworded. Tests: 6 new refusal cases, a CSV level 2 row, level 0 Task / level -1 Sub-task allowed.
**Commits:** 11c83fc
**Tests:** 290 passed (7 red on c67d0be). Ledger LG-0750.

## 2026-12-07

### Time tracking: read, clear and set Original estimates (handoff 2026-12-07_0655_pc_dev_jira-mdrn-estimate-fields)
**Origin:** the estimate workflow could write estimates through jira-mdrn but not read them back or clear them; `update_issue fields={"timetracking":{"originalEstimate":""}}` returned success and changed nothing; one issue holds a `0m` workaround. Mike approved 2026-12-07 (parameter changes and entry point; no new tools).
**Changes:** c2e227d
- `get_issue`: adds `timetracking` (Jira's object: text + `*Seconds`, `{}` = unset), `aggregatetimeoriginalestimate`, `aggregatetimespent` (seconds, null = unset).
- `search_issues`: every requested field beyond the summary set comes back raw under its id (it was requested from Jira and dropped).
- `update_issue fields={"timetracking": "3h" | {"originalEstimate", "remainingEstimate"}}`: durations validated (w/d/h/m, bare numbers refused); `""` / null clears through the REST `update` / `edit` operation; the result carries `timetracking` read back, and `not_applied` is raised when it does not read back as asked (also for raw `custom_fields`).
- `create_issue(original_estimate="3h")`: new parameter, same as `fields={"timetracking": ...}`; refused if Time tracking is not on the create screen; empty refused on create.
- Instructions line, docstrings, USAGE, jira-mcp.md, API-QUIRKS (write-form table). `tests/test_timetracking.py` (26; 23 fail on f85f999); suite 282. Tool count 33 (unchanged).
**Live (MDRN, 2026-12-07):** read-only: ENG-314 `originalEstimate "1d"` = 28800 s (8h), editmeta / createmeta show `timetracking` (set, edit) on every ENG type. Probe on one test issue ENG-487 (summary "test", created by the new `create_issue(original_estimate="3h")`, read back 3h): the `fields` forms `""` / null / `{}` and `update` edit null / set `{}` are 204 no-ops; `update` edit `""` and `fields` with both keys `""` clear; `fields` timetracking null is a 400. Then `update_issue` set 3h -> read back 3h, clear -> read back `{}`; `search_issues` after 5 s shows `{}`. ENG-487 deleted the same session (read after delete: not found). A fresh `jira-mcp.exe` over stdio lists 33 tools with `original_estimate`.
**Restart:** jira-mdrn (mdrn and mcf vault sessions) picks this up on its next start (editable install).

## 2026-12-05

### Worklog tools (handoff 2026-12-04_2155_pc_dev_jira-worklogs-and-estimates)
**Origin:** MCF had to run mdrn-jira `_tools/log_time.py` by hand once per worklog (12 posted 2026-12-04, ids 10085-10096). Mike approved ("yes please to both"; Dev: "do 2").
**Changes:**
- New `jira_mcp/worklogs.py`, three tools (count 33):
  - `add_worklog(issue_key, hours, comment, date, start, apply=False)`;
  - `get_worklogs(issue_key)`;
  - `log_worklogs_csv(csv_path, apply=False)`.
- The rules are those of `log_time.py`: preview by default; Ask and Epic refused; Billing / Billing role resolved up the parent chain; an MCF-* issue with no Billing is refused; 0 < h <= 12; `notifyUsers=false`. Two differences:
  - the UTC offset uses the US DST rule (log_time.py's month rule was wrong in early March and early November);
  - a worklog with the same start and duration as one already on the issue is reported `already_logged` and not posted.
- CSV batch: preview table first. `apply` posts nothing if any row is refused, stops at the first post error, and doesn't edit the CSV.
- `server.py` (entry point): import, register, docstring and instructions. `tests/test_worklogs.py` (21); 256 total.
**Live (read-only, MDRN site):** `get_worklogs ENG-87` returns 10085. A re-preview of that row reports `already_logged` 10085. ENG-1 is refused as an Epic. The MCF CSV preview skips all 12 rows as POSTED.

## 2026-12-02

### Readable Jira HTTP errors (handoff 2026-12-02_2045_pc_dev_jira-delete-403)
**Origin:** MDRN `delete_issue` on ENG-440..444 returned a bare `403 Client Error: Forbidden for url: ...`; Jira's body was dropped.
**Changes:**
- `jira_client.py`: `describe_error(response)` builds `Jira HTTP <status> <reason> on <METHOD> <path>; errorMessages=[...]; errors={...}; request_id=<x-arequestid>`. `_request` (and the attach_file multipart POST) return responses whose `raise_for_status()` raises `JiraHTTPError` (a `requests.HTTPError` subclass, `.response` set) with that message, so every existing `raise_for_status()` call site and mdrn-jira's `J._request` callers get the detail without code changes.
- `delete_issue` 403: the detailed message plus a hint (needs the "Delete issues" permission; nothing deleted). `attach_file` 403 appends the detail.
- Tests: `tests/test_error_detail.py` (5); 236 total.
**Live (read-only):** GET ENG-999999 -> `Jira HTTP 404 Not Found on GET /rest/api/3/issue/ENG-999999; errorMessages=['Issue does not exist or you do not have permission to see it.']; request_id=...`.
**403 cause:** `mypermissions` for the token user (Mike, site admin): DELETE_ISSUES false on ENG and MDRN. A permission-scheme setting; not changed.

### DEV-0054: value resolution for every site (priority, issue type, options, fields by name, parent, defaults)
**Origin:** Mike, 2026-12-02: "the MCP should make some of this stuff easier ... priority wrong on a few initial tries". Dev item DEV-0054.
**Changes:**
- New `jira_mcp/resolve.py`:
  - createmeta / editmeta cache, per client, 10 min TTL, dropped on any Jira 400
  - issue type / priority / option matching: any case, unique prefix; priority aliases high<->P2, medium<->P3, low<->P4, highest<->P1, urgent/critical -> top
  - `fields={name: value}` encoder (options referenced by id; dates, labels, users, ADF through `cma_fields.encode_value`)
  - hierarchy-checked `parent`
  - `JIRA_DEFAULTS` env (`{"fields": {...}, "projects": {"KEY": {...}}}`)
  - Jira 400 enrichment with allowed values
  - `describe_create` tool (tool count 30)
- `cma_fields.py`: `FieldResolver.encode` body moved to module `encode_value()` (shared; behaviour unchanged).
- `jira_client.py`: `JiraFieldError(ValueError)` carries Jira's `errors` on create/update 400 (message text unchanged).
- `server.py` (entry point):
  - `create_issue` / `update_issue` take `fields` and `parent`; `parent_key` / `epic_link` are aliases (Epic Link `customfield_10014` no longer written).
  - issue_type and priority are resolved before the call; the CMA `P3` default only when priority is on the screen.
  - Instructions rewritten for the new rules.
- Tests:
  - `tests/test_resolve.py` (32 new) plus createmeta fixtures in conftest; 231 total.
  - `test_adf` / `test_server_tools` create tests now seed or queue createmeta.
**Live check (MDRN ENG, silent scheme, via the tool functions):**
- describe_create: P1-P4, parent Epic, 14 Client options.
- ENG-443: priority "high" -> P2, Client "mcf" -> MCF, parent ENG-440.
- ENG-444: JIRA_DEFAULTS Client "MDRN (internal)" applied and reported, epic_link alias -> parent.
- Refused before Jira (nothing created): priority "Medium-ish", parent ENG-441 (Task under Task), Client "Acme".
- ENG-442 update: "urgent" -> P1, "cross" -> Cross-client.
**Not checked live:** CMA and PWP sites. No credentials for them on this PC; their offline tests pass.
**Status:** committed. The editable install means mdrn/mcf get it on the next jira-mdrn restart. Push waits for the Mac copy check.

### create_issue: no hardcoded priority default
**Origin:** Mike, 2026-12-02; MDRN ENG create failed `{'priority': 'The priority selected is invalid.'}` (ENG scheme is P1-P4).
**Changes:** `JiraClient.create_issue` no longer sends `priority: Medium` when none is given; Jira applies the
project scheme's default. CMA's explicit `P3` default in `server.create_issue` unchanged. PWP test now asserts no
priority is sent.
**Live check (MDRN, ENG, silent scheme):** ENG-440 Epic (Client MCF), ENG-441 Task created with parent_key=ENG-440,
ENG-442 Task updated via custom_fields to Client "MDRN (internal)" + parent ENG-440. All read back correct.
**Tests:** 199 passed.

### PC working copy brought under git (Dev ownership)
**Origin:** Mike: Dev owns jira-mcp; handoff 2026-12-02_1310_pc_dev_mcp-send-tools
**Changes:**
- C:\data\projects\jira-mcp had run untracked (no commits) since ~2026-11-13 and served jira-mdrn for the mdrn and mcf vaults.
- Attached to origin/main (debf9e2) and committed the PC working copy as is: ADF, CMA fields, bulk/links/boards/metadata, JQL paging, retry, vault ids, statuses, internal notes, delete_comment, setup-mdrn.ps1, tests.
- DEVLOG.md, config/.gitkeep and docs/jira-mcp.md were missing from the PC copy; restored from origin, not deleted.
- .gitignore: kept the upstream rules, added *.enc and .pytest_cache/.
**Tests:** 199 passed (pytest, offline).
**Status:** Committed locally; push pending Mike's OK. Mac ~/dev/jira-mcp may hold unpushed work; check before pushing.

## 2026-02-19

### Multi-Instance Support
**Origin:** Chat decision
**Task:** Enable single jira-mcp codebase to serve multiple Jira Cloud instances
**Changes:**
- Added JIRA_CONFIG_PATH env var to credential_manager.py (lines 47-52)
- Falls back to default config/credentials.json if not set (PWP unchanged)
- Created config/credentials-cma.json for CMA Jira instance
- Updated .gitignore to exclude all credentials*.json files
- Wired CMA vault .mcp.json with jira-cma server pointing to CMA config
**Commits:** 49b56fd
**Status:** Complete
**Notes:**
- CMA Jira: https://chicagomeat.atlassian.net (projects: IT, ITPROJECT)
- PWP Jira: https://pwphealth.atlassian.net (unchanged, no env var needed)
- Field mappings for CMA projects not yet configured (use /rest/api/3/field to discover)

## 2026-02-04

### Phase 1: Foundation - Auth and Connection
**Origin:** Chat decision
**Task:** Create repository structure, credential management, and basic Jira client
**Changes:**
- Created jira-mcp repository structure
- Implemented CredentialManager with Fernet+PBKDF2 encryption (adapted from google-mcp TokenManager)
- Implemented JiraClient with Basic Auth
- Created setup_credentials.py and test_connection.py scripts
- Verified connection to PWP Jira (pwphealth.atlassian.net)
**Commits:** e8f18bc
**Status:** Complete

### Phase 2: Read Operations - Search and Get Tools
**Origin:** Chat decision
**Task:** Implement search_issues and get_issue tools
**Changes:**
- Added search_issues() method using /rest/api/3/search/jql (old /search endpoint deprecated with 410)
- Added get_issue() method with full issue details
- Added _extract_description() for ADF to plain text conversion
- Created tools.py with search_issues_tool() and get_issue_tool() wrappers
- Created tests/test_search.py and tests/test_get.py
- Created scripts/test_phase2.py integration test
- Verified against ITHELP project (not IT as originally assumed)
**Commits:** 6808ba2 (was 44a7aa1, lost in the 2026-02-04 history rewrite; replacement inferred: the only commit with the "Phase 2" subject and the first adding search/jql)
**Status:** Complete
**Notes:** Jira API changed - /rest/api/3/search returns 410 Gone, must use /rest/api/3/search/jql

### Phase 3: Write Operations - Create, Update, Comment
**Origin:** Chat decision
**Task:** Implement create_issue, update_issue, and add_comment tools
**Changes:**
- Added create_issue() with epic/task/subtask hierarchy support
- Added update_issue() for field modifications
- Added add_comment() for issue comments
- Added _to_adf() helper for plain text to ADF conversion
- Epic link uses customfield_10014
- Parent for subtasks uses parent: {key: "..."}
- Created tests/test_create.py, test_update.py, test_comment.py
- Created scripts/test_phase3.py integration test
- Created docs/API-QUIRKS.md documenting field formats
- Verified full hierarchy creation in ITPROJ project
**Commits:** 150bdab
**Status:** Complete
**Notes:**
- Description field requires ADF format, not plain text
- ITHELP is service desk (no Epic/Task), ITPROJ has standard types
- Description is required in ITPROJ project

### Phase 4: Transitions - Workflow State Management
**Origin:** Chat decision
**Task:** Implement transition_issue tool for workflow state changes
**Changes:**
- Added get_transitions() method to discover available transitions
- Added transition_issue() with case-insensitive name matching
- Added get_transitions_tool() and transition_issue_tool() wrappers
- Created tests/test_transitions.py and scripts/test_phase4.py
- Updated API-QUIRKS.md with workflow documentation
- Verified full workflow: Backlog → To Do → In Progress → In Review → Done
**Commits:** e39cb5c
**Status:** Complete
**Notes:**
- Issues created in "Backlog" status by default
- Transitions require ID (API lookup by name)
- "Done" status has no available transitions (terminal state)

### Phase 5: MCP Server & Documentation - 8 Tools Complete
**Origin:** Chat decision
**Task:** Implement MCP server, complete documentation, add delete_issue
**Changes:**
- Created jira_mcp/server.py with FastMCP framework
- Registered 8 tools: search_issues, get_issue, create_issue, update_issue, add_comment, transition_issue, get_transitions, delete_issue
- Added delete_issue with confirm_delete safety check
- Created config/claude_desktop_config.json for Claude Desktop
- Created docs/USAGE.md with complete tool reference
- Updated README.md with setup instructions
- Created tests/integration/test_full_workflow.py
- Updated pyproject.toml with mcp dependency and jira-mcp entry point
**Commits:** ad8da4e
**Status:** Complete
**Notes:**
- get_transitions exposed as tool (deviation from 6-tool spec) for better UX
- delete_issue added as 8th tool per Mike's request
- Full integration test passes: Epic → Task → Subtask → Update → Comment → Transition → Done → Cleanup

### Phase 6: Vault Integration & GitHub
**Origin:** Chat decision
**Task:** Integrate with PWP vault, publish to GitHub
**Changes:**
- Created docs/jira-mcp.md tool reference (google-mcp format)
- Updated PWP vault .mcp.json with jira-pwp server config
- Updated PWP _claude/MCP-REFERENCE.md with Jira section
- Fixed mcp[cli] dependency (typer was missing)
- Removed spec file from git history (contained API token)
- Published to GitHub: github.com/mideliberto/jira-mcp
**Commits:** ff4bb79, 07adda9 (history rewritten)
**Status:** Complete
**Notes:**
- MCP config must use `.venv/bin/mcp run module:app` pattern (not uv)
- mcp[cli] extra required for typer dependency
- Spec file removed via git filter-branch to clear GitHub push protection

### Phase 7: Custom Fields Support
**Origin:** Chat decision
**Task:** Add custom_fields parameter for project-specific required fields
**Changes:**
- Added custom_fields parameter to create_issue() in jira_client.py
- Updated tools.py and server.py with custom_fields support
- Documented ITHELP Work Type (customfield_10055) example
- Custom field values require object format: {"value": "Software"}
**Commits:** fa301b6
**Status:** Complete
**Notes:**
- ITHELP requires Work Type field for ticket creation
- Work Type values: Hardware, Software, Access, Network, Security, Maintenance, Other
- Custom fields merge into Jira API request fields dict

### Phase 8: Friendly Field Name Mapping
**Origin:** GitHub Issue #1
**Task:** Map cryptic customfield_XXXXX IDs to friendly parameter names
**Changes:**
- Created jira_mcp/field_mappings.py with PROJECT_FIELDS mapping
- get_issue() returns work_type, risk_level, etc. instead of customfield_XXXXX
- create_issue() accepts work_type, risk_level, approvers, affected_systems,
  implementation_window_start/end, rollback_plan as named parameters
- Unknown custom fields preserved in 'custom_fields' dict
- Updated documentation with ITHELP and ITCM examples
**Commits:** 9d580d9
**Status:** Complete
**Notes:**
- ITHELP: work_type (customfield_10055)
- ITCM: work_type, risk_level, approvers, affected_systems, implementation_window_start/end, rollback_plan, approval_date
- custom_fields parameter remains as escape hatch for unmapped fields

### Phase 9: User Search Tool
**Origin:** GitHub Issue #2
**Task:** Add search_users tool for user lookup by name/email
**Changes:**
- Added search_users() to jira_client.py wrapping /rest/api/3/user/search
- Added search_users_tool() wrapper to tools.py
- Registered search_users MCP tool in server.py (now 9 tools)
- Updated documentation with usage examples
**Commits:** 5b08671
**Status:** Complete
**Notes:**
- Enables looking up account IDs for user fields (approvers, assignee)
- Search by full name, email, or partial match
- Returns accountId, displayName, emailAddress, active status

### Phase 10: Cleanup & Hardening
**Origin:** Chat decision
**Task:** Cleanup pass - gitignore, timeouts, remove dead code, update_issue custom fields
**Changes:**
- Updated .gitignore: added claude_desktop_config.json, encryption_salt, .python-version
- Untracked sensitive files with git rm --cached
- Added timeout=30 to _request() in jira_client.py
- Deleted dead tools.py layer (server.py reimplements everything)
- Updated all tests to import from jira_client and credential_manager directly
- Added custom field support to update_issue (work_type, risk_level, approvers, etc.)
- Updated docs/jira-mcp.md with new update_issue parameters
**Commits:** d51d30c, 2ddda90, 794dd6c, 529a723
**Status:** Complete
**Notes:**
- tools.py was redundant thin wrapper around jira_client methods
- update_issue now has parity with create_issue for custom fields

### Phase 11: Code Review Items
**Origin:** Chat code review (continued)
**Task:** Lazy singleton, ADF extraction, test consolidation
**Changes:**
- jira_mcp/server.py: Lazy singleton pattern for _get_client() (caches JiraClient)
- jira_mcp/jira_client.py: Expanded _extract_description() to handle heading, bulletList,
  orderedList, codeBlock, blockquote ADF nodes
- Created tests/test_integration.py: consolidated test suite with proper cleanup
- Deleted: tests/test_search.py, test_get.py, test_create.py, test_update.py,
  test_comment.py, test_transitions.py, tests/integration/ directory
- Deleted: scripts/test_phase2.py, test_phase3.py, test_phase4.py
**Commits:** 8535b3c, f365980, 01cb4d4
**Status:** Complete
**Notes:**
- Client singleton avoids re-authenticating on every tool call
- ADF extraction now preserves structure (headings, lists, code blocks, quotes)
- Single test file with finally-block cleanup replaces 10+ test files

### Phase 12: File Attachments
**Origin:** GitHub Issue #3
**Task:** Add attach_file tool for uploading file attachments to Jira issues
**Changes:**
- Added attach_file() method to jira_mcp/jira_client.py
  - Uses requests.post directly for multipart/form-data (not _request())
  - Requires X-Atlassian-Token: no-check header
  - Validates file exists before API call
- Added attach_file tool to jira_mcp/server.py (now 10 tools)
  - Expands ~ and resolves relative paths
- Updated docs/USAGE.md and docs/jira-mcp.md with attach_file section
**Commits:** 837bf3a
**Status:** Complete
**Notes:**
- API: POST /rest/api/3/issue/{issueKey}/attachments
- Returns attachment id, filename, and size
- File path supports absolute, ~, and relative paths
