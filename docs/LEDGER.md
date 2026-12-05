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
