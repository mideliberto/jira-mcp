# jira-mcp: ledger

Bugs, review findings, near misses and gate reds found or fixed in this repo. One entry per event; ids are global (`LG-NNNN`, handed out by the Dev coordinator, never reused). Searched, not read through: `rg 'PR-0003' docs/LEDGER.md` lists every entry behind a rule. The rules are in docs/PRACTICES.md.

Line 1 of an entry: found / fixed-or-status | area | kind | severity | found by. `?` = the record does not say. `(est.)` = severity estimated at backfill. This repo is pushed: instances are `first instance` / `second instance`, handoffs are cited by time stamp, addresses and names are synthetic or `[ip]`; client evidence stays outside the repo.

```
### LG-NNNN <one-line title>
- <found> / <fixed | open | named limit> | <area> | bug|review-finding|near-miss|gate-red|regression | high|medium|low | by: <review, gate step, test, live run, report>
- what: the symptom, exact
- cause: the code-level cause
- missed: which check should have caught it and why it did not (never blank; `?` only at backfill)
- fix: commits / release; the test that fails on the old code
- PR-NNNN ... | refs: issue ids, handoff stamps, review file
```

## Entries

### LG-0003 jira-mcp: /rest/api/3/search returns 410 Gone
- 2026-02-04 / 2026-02-04 | jira_client search | near-miss | low | by: build-time integration check
- what: "/rest/api/3/search returns 410 Gone, must use /rest/api/3/search/jql"
- cause: deprecated upstream endpoint
- missed: ?
- fix: search_issues uses /search/jql; 6808ba2 (Phase 2). DEVLOG.md:121 cites dead:44a7aa1, which is in no repo: most likely the pre-rewrite hash (history rewritten the same day, LG-0004); 6808ba2 is the only commit with that subject and the first to add `search/jql`
- PR-0007 | refs: O1 (jira DEVLOG 2026-02-04 Phase 2)

### LG-0004 jira-mcp: spec file holding an API token committed; GitHub push protection blocked the push
- 2026-02-04 / closed 2026-12-05 | git history | near-miss | high | by: GitHub push protection
- what: a spec file with an API token was committed; push blocked
- cause: token-bearing spec committed
- missed: ?
- fix: history rewritten with filter-branch; ff4bb79, 07adda9. Closed: owner confirmed the token is fine (2026-12-05)
- PR-0030 PR-0013 | refs: O1 (jira DEVLOG Phase 6)

### LG-0005 jira-mcp: mcp dependency without [cli] extra (typer missing)
- 2026-02-04 / 2026-02-04 | packaging | bug | low | by: vault integration
- what: typer missing at runtime
- cause: mcp declared without [cli]
- missed: ?
- fix: 07adda9
- PR-0036 | refs: O1 (jira DEVLOG Phase 6)

### LG-0006 jira-mcp review: sensitive files tracked, no HTTP timeout, ADF extraction flattened
- 2026-02-05 / 2026-02-05 | repo + jira_client | review-finding | medium | by: review (chat code review)
- what: claude_desktop_config.json and encryption_salt tracked; _request() had no timeout; ADF extraction dropped headings, lists, code, quotes
- cause: ?
- missed: ?
- fix: d51d30c (gitignore + rm --cached), 2ddda90 (timeout=30), f365980 (ADF)
- PR-0030 | refs: O1 (jira DEVLOG Phase 10-11)

### LG-0614 jira-mcp create_issue hardcoded `Medium` priority default made ENG creates fail
- 2026-12-02 / 2026-12-02 | JiraClient.create_issue | bug | medium | by: owner (ENG create failed); stated in Dev's reply to 2026-12-02_1310_pc_dev_mcp-send-tools
- what: {'priority': 'The priority selected is invalid.'}: priority Medium sent when none was given; ENG uses P1-P4.
- cause: the hardcoded `Medium` default.
- missed: ?
- fix: 478aa76; DEV-0054 value resolution 67ec5fd; on origin via 7b1dee0
- PR-0007 | refs: H1; O1 (jira DEVLOG 2026-12-02); 2026-12-02_1310, 2026-12-02_1320_pc_dev_jira-mcp-mac-copy; DEV-0054

### LG-0615 jira-mcp `epic_link` wrote a field missing from ENG/DESK screens
- 2026-12-02 / 2026-12-02 | create_issue, update_issue | bug | low | by: ? (Dev's answer to 2026-12-02_1310 item 4)
- what: the old `epic_link` wrote Epic Link `customfield_10014`, which is not on those screens.
- cause: as quoted; those projects use `parent`.
- missed: ?
- fix: 67ec5fd (DEV-0054), `parent=` with aliases
- PR-0007 | refs: H1; 2026-12-02_1310; DEV-0054

### LG-0617 jira-mcp returned a bare `403 Client Error` with no Jira error body
- 2026-12-02 / 2026-12-02 | jira_client HTTP error surfacing | bug | medium | by: vault report (2026-12-02_2045_pc_dev_jira-delete-403, MDRN delete_issue)
- what: "Error executing tool delete_issue: 403 Client Error: Forbidden for url: .../rest/api/3/issue/ENG-441"; only the status line came back, not Jira's response body.
- cause: raise_for_status() passed through only the status line. The 403 itself was the DELETE_ISSUES permission-scheme setting, not code.
- missed: ?
- fix: 7b1dee0 (`JiraHTTPError` with errorMessages/errors/request_id); tests/test_error_detail.py; 236 tests; pushed. Permission granted (the owner). MCP-REFERENCE line sent (2026-12-02_2032_pc_i2_jira-errors-line)
- PR-0008 | refs: H1; O1 (jira DEVLOG "Readable Jira HTTP errors"); 2026-12-02_2045, 2026-12-02_2032

### LG-0618 Dev live jira-mcp tests created and left test issues in a production project
- 2026-12-02 / 2026-12-02 (rule) | live testing | near-miss | low | by: vault report (2026-12-02_2045)
- what: test issues ENG-440..444 (summary "test") skewed ENG numbering and reports; could not be deleted until the owner got Delete issues; "DESK/INTAKE writes can email customers."
- cause: no sandbox project; live tests created issues and did not delete them.
- missed: ?
- fix: ENG-440..444 deleted; rule: delete test issues in the same session, never test in DESK/INTAKE (memory feedback-jira-test-sandbox)
- PR-0029 | refs: H1; O1; 2026-12-02_2045, 2026-12-02_1310

### LG-0620 jira-mcp PC working copy ran untracked for about 3 weeks
- 2026-12-02 / 2026-12-02 | repo hygiene | near-miss | medium | by: Dev takeover
- what: no commits since ~2026-11-13 while serving jira-mdrn; DEVLOG.md, config/.gitkeep, docs/jira-mcp.md missing.
- cause: ?
- missed: ?
- fix: 1dee560 (Mac copy may hold unpushed work; check before pushing)
- PR-0035 | refs: O1 (jira DEVLOG 2026-12-02)

### LG-0655 jira-mcp log_time DST rule wrong in early March and early November
- 2026-12-05 / 2026-12-05 (jira-mcp; the vault's log_time.py not recorded as fixed) | worklogs (port of the vault's _tools/log_time.py) | bug | medium | by: build (porting the rules)
- what: month-based UTC offset wrong in early March and early November.
- cause: month rule instead of the US DST rule.
- missed: ?
- fix: 2a4d4b8 (US DST rule + already_logged duplicate guard); tests/test_worklogs.py
- PR-0028 | refs: O1 (jira DEVLOG 2026-12-05)

### LG-0721 jira-mcp get_issue / search_issues dropped time tracking
- 2026-12-07 / 2026-12-07 | jira_client get_issue, search_issues | bug | medium | by: vault report (handoff 2026-12-07_0655)
- what: `get_issue ENG-314` returned no time tracking although an 8h Original estimate was set; `search_issues(fields=["timetracking"])` sent the field to Jira and returned issues without it. The only read path was JQL bisection, which lags writes.
- cause: both transforms build a fixed dict (summary set); fields Jira returned outside it were dropped. The `fields` parameter promised "Fields to return".
- missed: no test asserted that a requested non-default field comes back; the transforms were written for a fixed read-out and the `fields` docstring was never checked against them (PR-0020).
- fix: c2e227d; red on f85f999: test_get_issue_returns_timetracking, test_get_issue_no_estimate_is_empty_not_missing, test_search_returns_requested_timetracking fail (3 of the 23). Live: ENG-314 reads 1d / 28800 s through get_issue and search_issues. Sibling grep (`fields_data.get(` / fixed transforms): search_issues fixed in the same commit for every extra field; `*all` / `-field` specs add no keys (named limit LG-0724); worklogs/vault_ids/resolve read their own `fields=` lists and use what they request.
- PR-0020 PR-0004 | refs: handoff 2026-12-07_0655

### LG-0722 jira-mcp update_issue time tracking clear was a silent no-op (204, nothing changed)
- 2026-12-07 / 2026-12-07 | resolve._encode, update_issue | bug | medium | by: vault report (handoff 2026-12-07_0655)
- what: `update_issue fields={"timetracking":{"originalEstimate":""}}` returned success and the estimate stayed; the vault worked around it with `0m` (ENG-454 holds 0m, not empty; left alone).
- cause: `_encode` passed the system type `timetracking` through raw into `fields`; Jira Cloud answers 204 to `fields.timetracking.originalEstimate` `""` / null / `{}` and ignores it (probed live, API-QUIRKS). Only the `update` / `edit` operation with `""` (or `fields` with both keys `""`) clears. The tool did not read the value back.
- missed: the `fields=` encoder (DEV-0054) passed unknown system types through unprobed (PR-0007), and a write that Jira accepts and ignores was reported as success (PR-0008 / PR-0014: a write tool that cannot honour its target refuses). No live check covered a clear.
- fix: c2e227d: clear sent as `update.timetracking[{edit: {originalEstimate: ""}}]`; result carries `timetracking` read back; `not_applied` when it does not read back as asked (also covers raw `custom_fields={"timetracking": ...}`, which stays raw). Red on f85f999: test_update_clear_uses_edit_operation x4 (mutant: keep the `fields` form), test_update_clear_not_applied_raises and test_update_raw_custom_fields_noop_is_caught (mutant: drop the read-back check), test_update_set_by_name_reads_back, test_update_bad_value_refused_before_put x4. Live on test issue ENG-487: set 3h -> 3h, clear -> `{}`; ENG-487 deleted. Sibling grep (raw pass-through in `_encode` / `encode_value` on the ENG screens, read-only): attachment, comment, Team (atlassian-team), fixVersions (no allowed values), issuelinks still pass raw, unprobed: named limit LG-0724. `""` on select / date / user / float is refused or a Jira 400, not silent.
- PR-0007 PR-0008 PR-0014 | refs: handoff 2026-12-07_0655; API-QUIRKS "Time tracking"

### LG-0723 jira-mcp create_issue had no checked way to set an Original estimate
- 2026-12-07 / 2026-12-07 | create_issue | bug | low | by: vault report (handoff 2026-12-07_0655)
- what: the proposed estimate rule needs an estimate at create; `create_issue` had no estimate parameter. `fields={"timetracking": {...}}` passed through raw and worked only by accident (undocumented, unvalidated: a bare `"3"` takes the site's default unit).
- cause: as for LG-0722 (raw pass-through of `timetracking`).
- missed: same gap as LG-0722: system types outside `_SYSTEM_TYPES` were never listed or probed when DEV-0054 added `fields=`.
- fix: c2e227d: `original_estimate="3h"`, `fields={"timetracking": "3h" | {...}}`, durations w/d/h/m checked before Jira, refused when Time tracking is not on the create screen, empty refused on create. Red on f85f999: test_create_sets_original_estimate x2 (the raw dict form passes on old code, as found), test_create_estimate_with_remaining, test_create_bad_estimate_refused_before_jira x4, test_create_estimate_not_on_screen_refused, test_create_estimate_twice_refused. Live: ENG-487 created with `original_estimate="3h"`, read back 3h.
- PR-0007 | refs: handoff 2026-12-07_0655

### LG-0724 jira-mcp named limits after the time tracking fix
- 2026-12-07 / named limit | resolve._encode, search_issues, update_issue | review-finding | low | by: Dev lane sibling hunt
- what: (1) on the ENG screens, attachment, comment, Team (atlassian-team), fixVersions (no allowed values) and issuelinks still pass through `fields=` raw and unprobed, so a clear on them may be a silent no-op like LG-0722; (2) a single `edit` that clears one estimate and sets the other is unprobed (guarded by the read-back check); (3) `search_issues` field specs `*all` / `-name` add no extra keys; (4) clearing the Original estimate also clears the Remaining estimate (Jira behaviour, documented).
- cause: scope (MVP on the shapes the handoff named).
- missed: n/a (named limit).
- fix: none; owner Dev; re-decided at the next jira-mcp field-encoding change.
- PR-0022 PR-0034 | refs: handoff 2026-12-07_0655

### LG-0750 jira-mcp worklogs refused only "Epic" by name; level 2 types (Engagement, Initiative) were accepted
- 2026-12-09 / 2026-12-09 | worklogs._resolve | bug | medium | by: vault report (handoff 2026-12-09_0811)
- what: the site moved to Premium with a level 2 above Epic (Engagement 10051, Initiative 10052). `_resolve` refused `issuetype.name == "Epic"` only, so `add_worklog` / `log_worklogs_csv` would post time on an Engagement or Initiative, and on any later level.
- cause: the rule "no time above level 0" was coded as a type-name check against the hierarchy of the day.
- missed: tests listed the refused names, not the property behind them (hierarchy level); the issue fetch already returned `issuetype.hierarchyLevel`.
- fix: 11c83fc: refuse `hierarchyLevel >= 1` whatever the name; name fallback (Epic, Engagement, Initiative) when the level is missing. Red on c67d0be: 7 (test_refuses_ask_and_epic x6 new cases, test_csv_refuses_level_2_row); suite 290 passed. Sibling grep `"Epic"` / `Ask/Epic` / `or an Epic`: server.py x2, USAGE.md, README.md, worklogs.py docstrings x2, all reworded; no other name-based level check in jira_mcp/.
- no rule | refs: handoff 2026-12-09_0811

### LG-0751 jira-mdrn search_issues "dropped custom fields" in the MDRN session: a stale server, not the current code
- 2026-12-09 / 2026-12-09 | search_issues (live server staleness) | near-miss | low | by: vault report (handoff 2026-12-09_1313 item 8)
- what: `fields=["summary","customfield_10060","parent"]` returned summary only, several times on Wed Dec 9. The repo has returned extra fields since c2e227d (2026-12-07); live check on the current code returned `parent` and `customfield_10060`. MDRN's jira-mdrn process dates from 2026-12-02 (session started before the fix), the same staleness as the microsoft-mcp draft report of 2026-12-07.
- cause: MCP servers load code once at session start; editable installs do not reach running sessions; the fix's reply did not tell the vaults to reconnect.
- missed: Dev closes a fix when the repo is green; nothing checks that the consuming sessions reloaded (second instance after microsoft-mcp 1c31292).
- fix: none needed for the report. Item 8's remaining ask (field names) built: `_field_id` resolves names via /field once per client, refuses unknown and ambiguous names, results keyed by the name given; tests/test_search_names.py (5 red on 11c83fc). Every jira-mcp reply now says "reconnect jira-mdrn".
- no rule (candidate: a fix reply names the sessions to reconnect) | refs: handoff 2026-12-09_1313

### LG-0752 Handoff item 3c (list_trashed_fields / restore_field) missed: the handoff was amended on disk mid-build
- 2026-12-09 / 2026-12-09 | handoff intake (process) | near-miss | low | by: vault report (handoff 2026-12-09_1450 "isn't in the tool list after the reconnect")
- what: MDRN added items 3c and 8-15 to handoff 2026-12-09_1313 while Dev was building from it. Dev picked up 8-15 (Mike pasted them) but not 3c; the reply said items 1-15 done. The harness reported the file changed on disk; Dev read only the frontmatter and section headings.
- cause: the handoff was not re-read in full when it changed during the build; the reply was checked against Dev's own list, not against the file.
- missed: no rule to re-read a changed handoff before replying; the README protocol says the sender never edits after status new (an addendum file), and this edit was in place.
- fix: built in fields_admin.py (this commit); ledger-ready process note for the handoff README: an in-place edit after `new` is invisible to a receiver already building, so before closing, diff the handoff against the version read at pickup.
- no rule (candidate: re-read the handoff in full before writing the reply) | refs: handoffs 2026-12-09_1313, 2026-12-09_1450

### LG-0753 create_field duplicate guard missed a just-created field (GET /field lags)
- 2026-12-09 / 2026-12-09 | fields_admin.create_field, admin._any_field | live-run | medium | by: Dev live check (Contract link, cf 10144)
- what: right after creating "Contract link", GET /rest/api/3/field did not list it, so create_field's duplicate guard passed a second "Contract link" in preview, add_field_to_screen could not find it by name, and the create read-back said not_applied although the field existed with its context.
- cause: GET /field is cached on the Jira side; /field/search?id= and ?query= see the field at once.
- missed: tests modelled a field list that is always current; the lag is only visible live.
- fix: _any_field falls back to /field/search (query or id); create_field's guard uses it and reads back via /field/search?id=; tests test_create_refuses_name_only_search_knows (red on the first guard), test_create_preview_then_apply_reads_back_via_search. Sibling grep `_all_fields(`: search_issues name lookup (still /field only; a name created minutes ago may be unknown there; named limit), admin._any_field (fixed).
- no rule | refs: handoff 2026-12-09_1450 item 2

### LG-0754 create_automation_rule: Jira 400 "body could not be parsed" without authorAccountId + actor
- 2026-12-09 / 2026-12-09 | automation._create_automation_rule | vault report | high (blocked the s.9 rule build and the Dec 18 trial) | by: MDRN build agent, first live use
- what: a spec built from the D-A5 template with `authorAccountId` and `actor` removed previewed fine, then the create got 400 api.error.unknown "The request body could not be parsed". Nothing was created.
- cause: Jira's public create needs BOTH `authorAccountId` and `actor`; with either one missing it gives the same generic 400 (bisected live: +author only 400, +actor only 400, both 201).
- missed: Dev's live create test posted a full export, which carries both, and the tests modelled the POST without either; the preview never checked what the create needs. The template note said to strip ids, but not that these two must stay.
- fix: the create fills `authorAccountId` from /myself and `actor` with the Automation for Jira app account (the actor on all 10 site rules) when they're missing, checks the actor's shape, and shows both in the preview. Tests test_create_fills_author_and_actor and test_create_keeps_given_author_and_actor_and_checks_actor_shape; red on 9935713: 3 failed (the existing create read-back test as well). Live through the tool: MDRN's exact spec, an ENG+MDRN scope and a site-wide scope each created disabled, read back and deleted. Sibling grep `actor|authorAccountId` in jira_mcp/: no other writer; there is no rule-update tool (PUT rule/{uuid}) to share the gap.
- no rule | refs: handoff 2026-12-09_1805

### LG-0755 set_request_type: 400 "The issue type selected is invalid." when the issue type must change
- 2026-12-09 / 2026-12-09 | jsm._set_request_type | live test (Dev, scratch DESK Task, Mike's OK) | high (the DESK-9 / DESK-10 fix it was built for) | by: Dev
- what: Task -> "Emailed request" sent `{Request Type, issuetype: [System] Service request}` in one issue edit; Jira refused the whole edit (400, errors.issuetype). Nothing changed.
- cause: an issue edit cannot change the issue type when the types differ in workflow / field configuration; that needs a move. Live: a request-type-only edit is accepted but leaves a Task with a Service-request request type; bulk move then the edit gives a proper request (servicedeskapi request shows requestTypeId).
- missed: the unit test asserted the payload I designed (issuetype in the edit) rather than a shape Jira accepts; the apply path was not run live before the commit (the DESK write was waiting on Mike's OK).
- fix: the type changes first through move_issues (bulk move, no notification; refused moves are reported, nothing written), then the edit sets only the request type; the preview runs the move's checks and says the status may map. Tests test_set_request_type_changes_issue_type_when_needed (rewritten) and test_set_request_type_refused_when_move_refused; red on 1ae0109: 2 failed. Live: scratch Task -> Emailed request: updated, status Waiting for support, request API 200 requestTypeId 29; scratch deleted; DESK-9 preview OK. Sibling grep: no other issue-type edit (update_issue / bulk_update refuse "Issue Type" as reserved; move_issues is the only type change).
- no rule | refs: handoff 2026-12-09_1837

### LG-0757 Field just added to a screen still refused for 10 minutes ("not on the edit screen")
- 2026-12-10 / 2026-12-10 | resolve._cached (edit / create screens, 600 s) + every admin write | vault report | medium (a stopgap Billing fix stalled; looked like a Jira config fault) | by: MDRN session, handoff 2026-12-10_1400
- what: add_field_to_screen(10048, Billing) succeeded and list_screens showed it, but get_edit_fields(MDRN-164) had no Billing and bulk_update refused it as not on the edit screen. Dev's check an hour later: Jira offers Billing on MDRN-164 and MDRN-1; 10048 is their edit screen; nothing hidden; the context covers them.
- cause: resolve.py caches each issue's edit screen and each create screen for 10 minutes per running server, and nothing dropped the cache after a schema write (add_field_to_screen, add / set option, create / restore / trash field, create_version, create / update component). get_edit_fields, a diagnostic, read the same cache.
- missed: the cache went in with DEV-0054 for speed; later admin tools (2026-12-09) wrote the things it caches with no invalidation and no test that crossed the two. Live tests of add_field_to_screen ran in fresh processes.
- fix: every schema write drops the cache; create_issue / update_issue / bulk_update / create_request re-read the screen once before refusing an unknown field or a value not in the allowed list (encode_fresh), so changes made in the UI or another session are seen too; get_edit_fields reads Jira directly. New explain_field tool to show the real screen / field configuration / contexts. Tests test_update_sees_field_added_after_cache and test_add_field_to_screen_preview_and_apply (cache assert), plus 3 existing tests' expectations (one refetch before refusing); red on 2b35267: 4 failed. Sibling grep `_cache|lru_cache|TTL|_field_list|_cma_resolver`: JiraClient._all_fields refetches on a miss (LG-0753); the CMA FieldResolver has its own refresh on a missing name; no other cache.
- note: GET /fieldconfigurationscheme/project returns no scheme for any project on this site, DESK included (which has its own JSM scheme); explain_field reports the scheme as unknown and lists configurations hiding the field instead of assuming the default.
- no rule | refs: handoff 2026-12-10_1400

### LG-0759 transition_issue to Done left the resolution empty (issues read as Unresolved; Won't Do / Duplicate impossible)
- 2026-12-11 / 2026-12-11 | server.transition_issue -> JiraClient.transition_issue | vault report | medium (20 ENG issues Done + Unresolved; a planned rule would reopen them) | by: vault session, handoff 2026-12-11_0815
- what: the vault reported "ENG's Done transition has no screen". It does: every ENG Done transition (Task / Sub-task workflow 41, Epic 51, Lost 61) has a screen with Resolution, required. 20 ENG issues sat in Done with resolution EMPTY.
- cause: the tool posted `{"transition": {"id": ...}}` only. Jira's REST transition does not enforce the screen's required Resolution, so Done got none. There was no parameter to pass one.
- missed: no test or live check read the resolution back after a Done transition; the read-back checked the status only.
- fix: transitions.py: `resolution=` (name or id, matched against the screen's allowed values, refused with the list); a Done-category transition with Resolution on its screen defaults to "Done" (first of the site's two values named Done: 10000, used 239 times; 10001 never); resolution read back. Fixing an issue already Done: take its Done transition again (offered from Done in all three workflows). Test test_done_defaults_resolution_done; red on dc6a99a: 1 failed. Live: scratch ENG-632 Done (default Done), Done again with Won't Do, invalid value refused, In Progress cleared it (workflow post-function); deleted. Sibling grep `/transitions"` POST: bulk.transition_raw (library, caller passes fields, no callers: unchanged); mdrn-jira `_tools/pmq_load.py move()` posted without a resolution: fixed in mdrn-jira 08c4e94 (compiled; not run live: it writes); `eng_seed.py` already sets one.
- second instance (2026-12-11, handoff 2026-12-11_0900): one DESK Incident resolved with the old tool sat in Completed with resolution EMPTY; from Completed only "Back to work in progress" (clears resolution) and "Close" (no screen) are offered. Read of all four DESK workflows: every transition into a done-category status has Resolution on its screen (Resolve, Resolve this issue, Cancel, Cancel request, Mark as done) or a set-resolution post-function (Declined); every reopen clears it. Same cause, no workflow change. Fixed: reopen then Resolve with the new tool (Done defaulted), read back; DESK done-category + empty = 0. Live: scratch DESK incident Resolve (Done defaulted), reopen cleared, Resolve with Won't Do, Close kept it; deleted.
- no rule | refs: handoff 2026-12-11_0815, 2026-12-11_0900
