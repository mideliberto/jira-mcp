"""DEV-0054: value resolution on create_issue / update_issue (MDRN-shaped site, no network)."""

import pytest

from jira_mcp import resolve, server
from tests.conftest import CLIENT, ENG_TYPES, _client, meta_fields, meta_types, mf, pri, seed_meta

MDRN_URL = "https://mdrn-example.atlassian.net"
ENG_TASK = meta_fields(pri("P1", "P2", "P3", "P4"), CLIENT,
                       mf("labels", "Labels", "array", items="string"),
                       mf("customfield_10300", "Due", "date", "datepicker"))
ENG_EPIC = meta_fields(pri("P1", "P2", "P3", "P4"), CLIENT)
ENG_SUB = meta_fields(pri("P1", "P2", "P3", "P4"), CLIENT)


@pytest.fixture
def mdrn(monkeypatch):
    monkeypatch.delenv("JIRA_DEFAULTS", raising=False)
    c = _client(MDRN_URL)
    seed_meta(c, "ENG", ENG_TYPES, {"10015": ENG_TASK, "10000": ENG_EPIC, "10016": ENG_SUB})
    monkeypatch.setattr(server, "_client", c)
    return c


def created(c):
    post = [x for x in c._request.calls if x["method"] == "POST"]
    assert len(post) == 1
    return post[0]["json"]["fields"]


def issue(key, type_name, level, project="ENG"):
    return {"key": key, "fields": {"issuetype": {"name": type_name, "hierarchyLevel": level},
                                   "project": {"key": project}}}


# --- priority ---------------------------------------------------------------

@pytest.mark.parametrize("given,want", [("p2", "P2"), ("High", "P2"), ("medium", "P3"), ("low", "P4"),
                                        ("urgent", "P1"), ("critical", "P1"), ("lowest", "P4"), ("Highest", "P1")])
def test_priority_aliases(mdrn, given, want):
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="task", summary="s", priority=given)
    assert created(mdrn)["priority"] == {"name": want}


def test_priority_refused_before_jira_with_allowed_list(mdrn):
    with pytest.raises(ValueError, match=r"invalid_value: Priority 'Medium-ish' for ENG/Task; allowed: \['P1', 'P2', 'P3', 'P4'\]"):
        server.create_issue(project="ENG", issue_type="Task", summary="s", priority="Medium-ish")
    assert mdrn._request.calls == []


def test_no_priority_sends_none(mdrn):
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="Task", summary="s")
    assert "priority" not in created(mdrn)


def test_named_scheme_maps_p_aliases():
    f = resolve._norm(pri("Highest", "High", "Medium", "Low", "Lowest"))
    assert resolve._label(resolve.match_allowed(f, "P2", "X")) == "High"
    assert resolve._label(resolve.match_allowed(f, "p3", "X")) == "Medium"


# --- issue type -------------------------------------------------------------

def test_issue_type_case_and_prefix(mdrn):
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="ep", summary="s")
    assert created(mdrn)["issuetype"] == {"name": "Epic"}


def test_issue_type_refused(mdrn):
    with pytest.raises(ValueError, match=r"issue type 'Bug' for ENG; allowed: \['Epic', 'Task', 'Sub-task'\]"):
        server.create_issue(project="ENG", issue_type="Bug", summary="s")
    assert mdrn._request.calls == []


# --- fields= by name ----------------------------------------------------------

def test_fields_by_name_option_by_id(mdrn):
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="Task", summary="s",
                        fields={"client": "mcf", "Labels": ["a", "b"], "Due": "2026-12-03"})
    f = created(mdrn)
    assert f["customfield_10098"] == {"id": "10200"}
    assert f["labels"] == ["a", "b"]
    assert f["customfield_10300"] == "2026-12-03"


def test_option_unique_prefix(mdrn):
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="Task", summary="s", fields={"Client": "mdrn"})
    assert created(mdrn)["customfield_10098"] == {"id": "10202"}   # MDRN (internal)


def test_option_ambiguous_prefix_refused(mdrn):
    mdrn._request.add(200, ENG_TASK)   # LG-0757: one fresh createmeta before refusing
    with pytest.raises(ValueError, match=r"invalid_value: Client 's' for ENG/Task; allowed: \['MCF'"):
        server.create_issue(project="ENG", issue_type="Task", summary="s", fields={"Client": "s"})  # Shore / Sparrow
    assert [c["method"] for c in mdrn._request.calls] == ["GET"]


def test_unknown_field_lists_screen(mdrn):
    mdrn._request.add(200, ENG_TASK)   # LG-0757: refetched once
    with pytest.raises(ValueError, match=r"unknown_field: 'Customer' is not on the ENG/Task screen; fields: \[.*'Client'"):
        server.create_issue(project="ENG", issue_type="Task", summary="s", fields={"Customer": "MCF"})


def test_reserved_field_points_to_argument(mdrn):
    with pytest.raises(ValueError, match="reserved_field: set 'Priority' with the priority argument"):
        server.create_issue(project="ENG", issue_type="Task", summary="s", fields={"Priority": "P1"})


def test_raw_custom_fields_win(mdrn):
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="Task", summary="s", fields={"Client": "MCF"},
                        custom_fields={"customfield_10098": {"value": "DHR"}})
    assert created(mdrn)["customfield_10098"] == {"value": "DHR"}


# --- parent -----------------------------------------------------------------

def test_parent_epic_ok_and_epic_link_alias(mdrn):
    mdrn._request.add(200, issue("ENG-440", "Epic", 1))
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    server.create_issue(project="ENG", issue_type="Task", summary="s", epic_link="ENG-440")
    f = created(mdrn)
    assert f["parent"] == {"key": "ENG-440"}
    assert "customfield_10014" not in f


def test_parent_wrong_level_refused(mdrn):
    mdrn._request.add(200, issue("ENG-441", "Task", 0))
    with pytest.raises(ValueError, match=r"invalid_parent: a Task goes under a level-1 issue \(Epic\); ENG-441 is a Task"):
        server.create_issue(project="ENG", issue_type="Task", summary="s", parent="ENG-441")
    assert not any(c["method"] == "POST" for c in mdrn._request.calls)


def test_subtask_needs_parent(mdrn):
    with pytest.raises(ValueError, match="missing_parent: a Sub-task needs parent"):
        server.create_issue(project="ENG", issue_type="Sub-task", summary="s")


def test_conflicting_parents_refused(mdrn):
    with pytest.raises(ValueError, match="name different issues"):
        server.create_issue(project="ENG", issue_type="Task", summary="s", parent="ENG-1", epic_link="ENG-2")


# --- JIRA_DEFAULTS ------------------------------------------------------------

def test_defaults_applied_and_reported(mdrn, monkeypatch):
    monkeypatch.setenv("JIRA_DEFAULTS", '{"fields": {"Client": "MCF", "Not On Screen": "x"}}')
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    out = server.create_issue(project="ENG", issue_type="Task", summary="s")
    assert created(mdrn)["customfield_10098"] == {"id": "10200"}
    assert out["defaults_applied"] == {"Client": "MCF"}


def test_explicit_beats_default_and_project_override(mdrn, monkeypatch):
    monkeypatch.setenv("JIRA_DEFAULTS", '{"fields": {"Client": "MCF"}, "projects": {"ENG": {"Client": "Cross-client"}}}')
    mdrn._request.add(201, {"key": "ENG-1", "id": "1"})
    out = server.create_issue(project="ENG", issue_type="Task", summary="s")
    assert created(mdrn)["customfield_10098"] == {"id": "10203"}
    assert out["defaults_applied"] == {"Client": "Cross-client"}
    mdrn._request.add(201, {"key": "ENG-2", "id": "2"})
    mdrn._request.calls.clear()
    out = server.create_issue(project="ENG", issue_type="Task", summary="s", fields={"Client": "DHR"})
    assert created(mdrn)["customfield_10098"] == {"id": "10201"}
    assert "defaults_applied" not in out


def test_bad_defaults_env(mdrn, monkeypatch):
    monkeypatch.setenv("JIRA_DEFAULTS", '{"Client": "MCF"}')
    with pytest.raises(ValueError, match="JIRA_DEFAULTS must be"):
        server.create_issue(project="ENG", issue_type="Task", summary="s")


# --- Jira 400 enrichment ------------------------------------------------------

def test_jira_400_gets_allowed_values(mdrn):
    mdrn._request.add(400, {"errors": {"customfield_10098": "Option id 'x' is not valid"}, "errorMessages": []})
    with pytest.raises(ValueError, match=r"Create failed: .* \| Client allowed: \['MCF', 'DHR'"):
        server.create_issue(project="ENG", issue_type="Task", summary="s",
                            custom_fields={"customfield_10098": {"id": "x"}})
    assert "_meta_cache" not in mdrn.__dict__   # dropped so the next call re-reads the screen


# --- update_issue -------------------------------------------------------------

EDIT = {"fields": {"priority": pri("P1", "P2", "P3", "P4"), "customfield_10098": CLIENT,
                   "parent": mf("parent", "Parent", "issuelink")}}


def test_update_priority_alias_fields_and_parent(mdrn):
    mdrn._request.add(200, EDIT)                                     # editmeta
    mdrn._request.add(200, issue("ENG-442", "Task", 0))              # the issue itself
    mdrn._request.add(200, issue("ENG-440", "Epic", 1))              # the new parent
    mdrn._request.add(204, None)
    mdrn._request.add(200, {"key": "ENG-442", "fields": {"updated": "u", "project": {"key": "ENG"}}})
    out = server.update_issue(issue_key="ENG-442", priority="high", fields={"Client": "mdrn"}, parent="ENG-440")
    assert out == {"key": "ENG-442", "updated": "u"}
    put = next(c for c in mdrn._request.calls if c["method"] == "PUT")["json"]["fields"]
    assert put == {"priority": {"name": "P2"}, "customfield_10098": {"id": "10202"}, "parent": {"key": "ENG-440"}}


def test_update_bad_option_refused_before_put(mdrn):
    mdrn._request.add(200, EDIT).add(200, EDIT)   # LG-0757: refetched once before refusing
    with pytest.raises(ValueError, match="invalid_value: Client 'Acme'"):
        server.update_issue(issue_key="ENG-442", fields={"Client": "Acme"})
    assert not any(c["method"] == "PUT" for c in mdrn._request.calls)


def test_update_sees_field_added_after_cache(mdrn):
    """LG-0757 (handoff 2026-12-10_1400): Billing added to the screen after the edit screen was cached was refused
    as unknown_field for 10 minutes. Now the refusal re-reads the screen once."""
    import time
    from jira_mcp import resolve
    mdrn.__dict__["_meta_cache"]["edit:MDRN-164"] = (time.monotonic(), [resolve._norm(f, i) for i, f in EDIT["fields"].items()])
    billing = mf("customfield_10060", "Billing", "option", "select", allowed=[{"id": "601", "value": "Pre-sales"}])
    mdrn._request.add(200, {"fields": dict(EDIT["fields"], customfield_10060=billing)})
    mdrn._request.add(204, None).add(200, {"key": "MDRN-164", "fields": {"updated": "u", "project": {"key": "MDRN"}}})
    server.update_issue(issue_key="MDRN-164", fields={"Billing": "pre-sales"})
    put = [c for c in mdrn._request.calls if c["method"] == "PUT"][0]
    assert put["json"]["fields"]["customfield_10060"] == {"id": "601"}


def test_update_summary_only_no_meta(mdrn):
    mdrn._request.add(204, None)
    mdrn._request.add(200, {"key": "ENG-442", "fields": {"updated": "u", "project": {"key": "ENG"}}})
    server.update_issue(issue_key="ENG-442", summary="x")
    assert mdrn._request.calls[0]["method"] == "PUT"


# --- describe_create ------------------------------------------------------------

def test_describe_create(mdrn, monkeypatch):
    monkeypatch.setenv("JIRA_DEFAULTS", '{"fields": {"Client": "MCF"}}')
    d = resolve.describe(mdrn, "ENG")
    assert d["issue_types"] == [{"name": "Epic", "level": 1}, {"name": "Task", "level": 0},
                                {"name": "Sub-task", "level": -1}]
    assert d["defaults"] == {"Client": "MCF"}
    d = resolve.describe(mdrn, "ENG", "sub-task")
    assert d["issue_type"] == "Sub-task" and d["parent"] == "required" and d["parent_types"] == ["Task"]
    assert d["priorities"] == ["P1", "P2", "P3", "P4"]
    client = next(f for f in d["fields"] if f["name"] == "Client")
    assert client["allowed"][:2] == ["MCF", "DHR"] and client["id"] == "customfield_10098"


def test_createmeta_fetched_once_then_cached():
    c = _client(MDRN_URL)
    c._request.add(200, ENG_TYPES)
    c._request.add(200, ENG_TASK)
    for _ in range(2):
        types = resolve.issue_types(c, "ENG")
        resolve.create_fields(c, "ENG", "10015")
    assert [x["endpoint"] for x in c._request.calls] == ["/rest/api/3/issue/createmeta/ENG/issuetypes",
                                                         "/rest/api/3/issue/createmeta/ENG/issuetypes/10015"]
    assert types[0] == {"id": "10000", "name": "Epic", "level": 1, "subtask": False}
