# jira-mcp: practices

Read before changing a tool or the Jira client. How each defect was missed: docs/LEDGER.md. Changes to tool interfaces need the owner's OK and an MCP-REFERENCE update in the vaults that use them.

**Every find and every fix gets a ledger entry in the same step.**

## Jira rules

**Read the project's metadata; assume nothing.** Defaults and fields differ per project and screen: use createmeta and `mypermissions` before writing.
- Trap: a hardcoded `Medium` priority made every create fail in a project without that priority; `epic_link` wrote a field missing from two projects' screens (LG-0614 0615).

**Errors carry Jira's body.** A bare `403 Client Error` hid the reason; every HTTP call has a timeout (LG-0617 0006).

**Live tests are deleted in the same session, and never run in customer-facing projects** (service-desk projects can email portal customers). Leftover test issues skewed a production project's numbering (LG-0618).

**Deprecated endpoints fail hard:** `/rest/api/3/search` is 410 Gone; use `/search/jql` (LG-0003).

**Time zones are computed, not offset.** The DST rule was wrong in early March and early November in the tool this was ported from; `log_time` has an already-logged guard (LG-0655).

**The repo is tracked and clean from day one.** A spec file with an API token was committed and only push protection stopped it; a salt file and a client config had been pushed; the PC working copy ran untracked for three weeks (LG-0004 0006 0620). The record does not say the token was rotated: treat any such finding as "rotate, then scrub".

## Common failures (jira-mcp)

How 10 ledger entries were missed. `stated` = the entry's `missed:` line says so (0 entries state a reason); `by tag` = no reason stated, inferred from its rule tag or kind (weaker). An entry can sit in two classes.

| class | stated | by tag | counter | examples |
|---|---|---|---|---|

## Shared rules

Copied from the Dev vault; `work/Sync-Practices.ps1` rewrites these blocks and fails on a hash mismatch. Change them there, not here.

<!-- shared:universal sha256:0b21aa67be40 source: dev vault _claude/practices/universal.md; do not edit here -->
### Universal (every repo)

**PR-0002 Red then green.** A fix lands with a check shown failing on the old code (or a named one-line mutant) and passing on the fix, run before commit. Assert the outcome (value, reason text), not "refused" or a line's place.
- Trap: checks that could not fail. `-or $true` passed 93/0 over two planted bugs; a regex with a stray `\)` never matched, so the check "never ran in a gate"; both test rows named one port; a mutant `-ne` -> `-gt` survived because every pinned range ascended (LG-0299 0304 0439 0522 0571).
- Trap: a golden or pin recorded the bug as the expected output (empty NTP list, `dom: null`, `rejected`); check a golden against the raw input before pinning (LG-0576 0185 0261 0652).
- Trap: a two-part fix where one half guarantees the outcome leaves the other half unpinned; mutate each half alone (LG-0350). Tests "written without a run" (LG-0275). A red that is "the same on the base" is still a defect with an owner and an id, never carried as known (LG-0482 0483 0020).

**PR-0003 Hunt the class.** Grep the defect's pattern (not the function name) across code, tools and tests and every mode; fix each sibling or list it with a reason. A changed exit code, message or output shape: grep every reader.
- Trap: one commit fixed 4 of 10 sites; a fourth copy of a parser lived in another file; a fix "explicitly excluded" the sibling that failed next (LG-0297 0323 0425 0257).
- Trap: consumers match message text: a new gap wording was read as a note and graded `complete`; a changed exit code turned a suite nobody ran red (LG-0583 0524).
- Trap: a live report names one case of a class. All four reports of 2026-11-24 had more of the same class than they named: brief "fix it, then hunt the class".

**PR-0004 Fail closed.** A partial, failed or hollow read fails, or is marked partial and refused downstream. It never passes as complete, and never deletes on absence.
- Trap: exit 0 with every field empty (hollow DHCP export); one failed zone written as an empty zone; the first page of a paged API read as the whole list; a truncated listing undercounted (LG-0237 0304 0025 0037 0633).
- Trap: an interrupted run that leaves no record looks like a run that never happened (LG-0154 0623).

**PR-0005 Unknown is a gap.** Store NULL for unknown. Absence counts only from a read proven complete and of the right context. Decide per check which way unknown falls, and grade it `partial`.
- Trap: constants in a skeleton passed compliance on captures with no config at all; `ncontains` passed on NULL; placeholder text counted as real values; an unfilled seed rule was judged against devices (LG-0656 0444 0422 0024 0599).
- Trap: a 403 recorded as "feature disabled"; status classified on message text (LG-0021 0029). A filter reused in a new check keeps its old direction for unknown unless re-decided (LG-0545).

**PR-0008 Read every result.** Check the exit code of every child, native call and git call; an empty `catch` or `*> $null` is a defect. "Cannot judge" has its own exit code and never exits 0. HTTP errors surface the server's body.
- Trap: the gate tool itself did not read its children's exit codes; a test runner that aborted was read as counts (LG-0254 0035). A bare `403 Client Error` hid the API's reason; a write tool silently ignored arguments it could not honour (LG-0617 0616).

**PR-0009 Claims need proof.** The review's proposed fix is a hint; rebuild the fix from the code. Every "only / never / unchanged / no other path" in a fix note has a test or a grep, checked by a second reader. Check a claimed cause in the code before fixing.
- Trap: a finding rejected on "no other DB path found" missed the syslog path; "a stale one is harmless" was false; "planned exactly as before" was wider than its proof (LG-0338 0339 0370 0598 0325).

**PR-0020 What the docs promise is run.** Every promised output, example and exit code has a check in the same commit; examples run in the form the reader will type.
- Trap: a handoff example passed `-Instance` through a launcher that already sets it; a README told consumers to mirror the wrong field; release notes said "no rebuild" and the next command refused (LG-0531 0619 0071 0564).

**PR-0022 MVP first.** Fix wrong answers on shapes that exist in fixtures or live data; a theoretical case is a one-line named limit. Safety of change runs and false "safe" answers stay the bar.
- Trap: five review passes on cross-line secret rules each met their case list and broke the real property; a fix built for a shape in neither live store over-refused real ones (LG-0493 0608). Locale findings are won't-fix (en-US hosts only).

**PR-0028 Text and time are deterministic.** Invariant culture, ordinal compare, explicit UTC vs device time, no wall clock or mtime in stored data, every user-visible query ordered with a tie-break.
- Trap: sort on a timestamp that is NULL on most platforms; a test with a fixed fixture date and a `-MaxAgeDays` window became a time bomb; a DST rule wrong in early March and November; UTC serialized without `Z` (LG-0287 0315 0655 0028).

**PR-0030 Scrub before push.** A pushed repo scans for client data and secrets pre-commit and pre-push, never bypassed. A finding at the tip is fixed, never allowed. Credentials are ignored from the first commit.
- Trap: a spec file holding an API token was committed and only the host's push protection stopped it; client words reached test file names and fixtures; a working copy ran untracked for three weeks (LG-0004 0034 0144 0620).

**PR-0034 Deferred is a decision with a date.** A deferred or named-limit item names its owner and the release that re-decides it; each release closes it or re-defers it in writing.
- Trap: seven secret-mask findings and a key change marked "deferred (4.9)" were still open, and still labelled 4.9, three minor releases later (LG-0356 0357 0365 0394 0481 0500 0469).

**PR-0035 The record matches git, in the same step.** Write the ledger entry, issue status and DEVLOG line when the event happens; record hashes after the last rebase; a fix is not done until it is pushed or handed off.
- Trap: a DEVLOG cited a pre-rebase hash that no longer exists; a draft said "never hit live" for a bug a live run found; a fix sat unpushed with six other commits while the other machine hit the bug (LG-0008 0001 0600 0495 0509).
<!-- /shared:universal -->

<!-- shared:device sha256:2feb42ac48cf source: dev vault _claude/practices/device.md; do not edit here -->
### Code that touches devices or external APIs

**PR-0001 The first live run is a test, and the mock must model the real path.** New session or write code runs live first from a dev build, framed as a test. One test reaches the real argument building of every external call with only the transport faked. The mock models what the network or API does, not only the device's config.
- Trap: every test injected a fake connect, so the user name built for the second session was never checked; the dry run's "credential row FOUND" is a different code path from the live session's (LG-0001).
- Trap: the mock assumed single-path replies; add-then-remove of a static default made two equal-cost routes and the old session stalled before the removal arrived (LG-0002). Also unmodelled until they bit: per-response latency, silent stalls, async warnings shifting replies one line, a late rejection, lines the device refuses or never prints (LG-0087 0627 0629 0649 0248 0249).
- Trap: a tool whose `-Execute` path "agents never execute" shipped three blockers; a sign-in mode no run had used hung with no code shown (LG-0152 0153 0154 0039).
- Trap: in a retry loop, an exception from one attempt is one failed attempt, never the end of the run; a safety check always runs to its own budget (LG-0002).

**PR-0006 Fixtures and proofs follow live shapes.** A parser fixture copies a live sample's layout (line forms, order, labels, lines the device omits) with synthetic values. A reader's test rows come through the loader, not hand-inserted. A fix for a live report is proven on a scratch copy of the reporting data before the gate.
- Trap: an invented layout tests the parser against itself: a reader passed on hand-fed rows while the parser stored nothing live; a fixture printed zero-value lines the device omits (LG-0566 0575 0533 0548 0578).
- Trap: old-vs-new parity hides the bugs both sides share (LG-0053 to 0058). A synthetic golden proves only self-consistency (LG-0013).
- Trap: a first "fix" moved rejected template lines instead of gating them per model; the symptom came back three weeks later fleet-wide (LG-0191 0652).

**PR-0007 Vendor and API facts are cited or probed, never guessed.** Every device line, export key, default and API behaviour cites a reference page or a live sample; probe an API read-only before designing on it. No citation: revert and name the limit.
- Trap: a default the device hides was checked as an exact printed line; a remove command took the wrong argument form and was a silent no-op on the live switch (LG-0248 0247).
- Trap: key names invented in a fixture (wrong interface key pair stored 0.0.0.0); the two ends of a link spell one port differently (LG-0548 0549).
- Trap: APIs that accept and ignore fields (parent ticket id, comment time), deprecated endpoints (410), a filter the API rejects on every mailbox, a scope name that sounds sufficient but is not (LG-0015 0003 0550 0009 0023).

**PR-0014 Safety guards fail closed; friction matches risk.** A guard that stops a save or send is never relaxed for convenience. Scope rules apply on every phase. A scoped unlock is an exact per-run allowlist. A step that can cut its own session arms a device-side revert first. A write tool that cannot honour its target refuses.
- Trap: block-list keywords bypassed by abbreviation, `default <cmd>` and do-forms (LG-0098 0107 0129); IPv6 scan phases bypassed every exclude (LG-0372); a review fix relaxed the unsaved-changes guard (LG-0401).
- Trap: shared-mailbox write tools would have acted on the signed-in user's own mailbox (LG-0554). A verdict read from the newest record let a later failed run hide an unfinished one (LG-0622).
- Trap: a comment relabel became a template lane and a guard redesign: low-risk asks get a paste-ready cited CLI first, hard guards stay for management path, uplinks, routing and zones.

**PR-0029 Live tests clean up in the same session.** Records created in an external system are deleted before the session ends; never test in customer-facing projects; prefer read-only probes.
- Trap: leftover test issues skewed a production project's numbering and reports, and could not be deleted without a new permission grant (LG-0618).

**PR-0032 Live work runs through the owning session.** Client facts and device runs go by handoff to the vault that owns the client: reads go out at once and are never queued behind a build; writes are dry run first with the owner's go per step; fixes are retried on a dev build; one client is live at a time.
- Trap: a read sat behind a 60-minute build; a release took five hours fix-to-retry; analysis of "cabled / moved" needs evidence from both ends (LG-0138).

**PR-0033 A live test run exercises every option.** A run sheet lists every opt-in and mode of the tool and includes them all.
- Trap: a run command left out five opt-ins, so those collectors never ran live and were never tested; every earlier run had used browser sign-in, so device-code sign-in hung on first use (LG-0039).
<!-- /shared:device -->

<!-- shared:mcp sha256:af96d863f771 source: dev vault _claude/practices/mcp.md; do not edit here -->
### MCP servers

**PR-0036 The server starts and lists its tools after every dependency or entry-point change.** Pin the MCP SDK major version; a commit is not done until the server has started and `list_tools` answered in the client that uses it.
- Trap: the SDK's 2.x release removed the `Server.list_tools` decorator API and broke two servers; a dependency without its `[cli]` extra failed only at launch (LG-0010 0005).
- Trap: one long-running process: a client object built per tool call leaked 195 connections until the machine ran out of sockets (LG-0008).

Also read, in the sections above: PR-0007 (probe the API before designing on it), PR-0004 (read every page), PR-0008 (surface the API's error body), PR-0014 (a write tool refuses a target it cannot honour), PR-0029 (clean up live test records).
- Trap: defaults that are valid in one project and rejected in another (a hardcoded priority; a field missing from a screen): read the target's metadata, do not assume (LG-0614 0615).
- Trap: 202 with an empty body is success; 429 needs `Retry-After` (LG-0007 0016).
- Trap: a guard written against one object shape refused the shape the tool itself had just created; the offline tests used other shapes and the live check ran only the refusal (LG-0632).
<!-- /shared:mcp -->
