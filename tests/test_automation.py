"""list_automation_rules (handoff 2026-12-09_1313 item 15) and set_field_description (item 14). Shapes as the MDRN
site on 2026-12-09 (tenant_info, rule/summary with cursor link, rule/{uuid}, field/search); values synthetic."""

import pytest

from jira_mcp import admin
from jira_mcp import automation as A

SUMMARY1 = {"links": {"next": "?cursor=C2"}, "data": [
    {"uuid": "u1", "name": "D-A1 SLA", "state": "ENABLED", "description": "", "labels": [], "created": 1.0, "updated": 2.0,
     "ruleScopeARIs": ["ari:cloud:jira:abc:project/10006"]}]}
SUMMARY2 = {"links": {"next": None}, "data": [
    {"uuid": "u2", "name": "I-A2 Route guard", "state": "DISABLED", "ruleScopeARIs": ["ari:cloud:jira:abc:project/10009"]}]}
PROJECTS = {"isLast": True, "values": [{"id": "10006", "key": "DESK"}, {"id": "10009", "key": "INTAKE"}]}


def rule(t, n):
    return {"rule": {"trigger": {"type": t}, "components": [{}] * n}, "connections": []}


def test_list_pages_by_cursor_maps_scope_and_reads_triggers(pwp):
    r = pwp._request
    r.add(200, {"cloudId": "abc"}).add(200, SUMMARY1).add(200, SUMMARY2).add(200, PROJECTS)
    r.add(200, rule("jira.sla.threshold.trigger", 2)).add(200, rule("jira.issue.event.trigger:transitioned", 1))
    out = A._list_automation_rules(pwp, None, None, True)
    assert r.calls[1]["endpoint"] == "/gateway/api/automation/public/jira/abc/rest/v1/rule/summary"
    assert r.calls[2]["params"] == {"cursor": "C2"}
    assert [(x["name"], x["scope"], x["trigger"], x["components"]) for x in out["rules"]] == [
        ("D-A1 SLA", ["DESK"], "jira.sla.threshold.trigger", 2), ("I-A2 Route guard", ["INTAKE"], "jira.issue.event.trigger:transitioned", 1)]
    assert all(c["method"] in ("GET", "POST") for c in r.calls) and not any(c["method"] == "POST" and "summary" not in c["endpoint"] for c in r.calls)


def test_filters_skip_rule_reads(pwp):
    pwp._request.add(200, {"cloudId": "abc"}).add(200, SUMMARY2).add(200, PROJECTS)
    out = A._list_automation_rules(pwp, "desk", None, True)
    assert out["count"] == 0 and len(pwp._request.calls) == 3


def test_not_admin_is_explained(pwp):
    pwp._request.add(200, {"cloudId": "abc"}).add(403, {})
    with pytest.raises(ValueError, match="Jira administrator"):
        A._list_automation_rules(pwp, None, None, False)


FIELDS = [{"id": "customfield_10098", "name": "Client"}, {"id": "summary", "name": "Summary"}]


def desc(t):
    return {"values": [{"id": "customfield_10098", "name": "Client", "description": t}]}


def test_set_field_description_preview_apply_readback(pwp):
    pwp._request.add(200, FIELDS).add(200, desc("old"))
    out = admin._set_field_description(pwp, "client", "new", False)
    assert out["result"] == "preview" and out["old"] == "old" and all(c["method"] == "GET" for c in pwp._request.calls)
    pwp._request.add(200, desc("old")).add(204, None).add(200, desc("new"))
    out = admin._set_field_description(pwp, "Client", "new", True)
    put = [c for c in pwp._request.calls if c["method"] == "PUT"][0]
    assert out["result"] == "updated" and put["endpoint"] == "/rest/api/3/field/customfield_10098" and put["json"] == {"description": "new"}


def test_set_field_description_not_applied_and_system_field(pwp):
    pwp._request.add(200, FIELDS).add(200, desc("old")).add(204, None).add(200, desc("old"))
    assert admin._set_field_description(pwp, "Client", "new", True)["result"] == "not_applied"
    with pytest.raises(ValueError, match="not a custom field"):
        admin._set_field_description(pwp, "Summary", "x", True)


# ---------------- write tools (handoff 2026-12-09_1450 item 1)

RULE = {"rule": {"uuid": "old", "name": "N-1 New month", "state": "ENABLED", "created": 1, "trigger": {"id": "t1", "type": "jira.jql.scheduled", "conditions": []},
                 "components": [{"id": "c1", "parentId": None, "conditionParentId": None, "type": "jira.issue.edit",
                                 "children": [], "conditions": [{"id": "c2", "type": "jira.condition", "children": [], "conditions": []}]}]},
        "connections": []}


def base(c, rules=()):
    c._request.add(200, {"cloudId": "abc"})
    return c


ME = {"accountId": "acct-me"}


def test_create_preview_strips_ids_and_forces_disabled(pwp):
    base(pwp)._request.add(200, {"data": [], "links": {}}).add(200, PROJECTS).add(200, ME)
    out = A._create_automation_rule(pwp, RULE, False)
    assert out["result"] == "preview" and out["state"] == "DISABLED" and out["components"] == ["jira.issue.edit", "  jira.condition"]
    assert not any(c["method"] == "POST" and c["endpoint"].endswith("/rule") for c in pwp._request.calls)
    assert RULE["rule"]["uuid"] == "old"   # the caller's spec is not mutated


def test_create_posts_clean_rule_and_reads_back(pwp):
    base(pwp)._request.add(200, {"data": [], "links": {}}).add(200, PROJECTS).add(200, ME).add(201, {"ruleUuid": "new"})
    back = {"rule": {"name": "N-1 New month", "state": "DISABLED", "trigger": {"type": "jira.jql.scheduled"},
                     "components": [{"type": "jira.issue.edit", "conditions": [{"type": "jira.condition"}]}]}}
    pwp._request.add(200, back)
    out = A._create_automation_rule(pwp, RULE, True)
    post = [c for c in pwp._request.calls if c["method"] == "POST" and c["endpoint"].endswith("/rule")][0]["json"]["rule"]
    assert out["result"] == "created" and out["uuid"] == "new" and post["state"] == "DISABLED"
    assert "uuid" not in post and "created" not in post and "id" not in post["trigger"]
    assert "id" not in post["components"][0] and "id" not in post["components"][0]["conditions"][0]


def test_create_fills_author_and_actor(pwp):
    # MDRN 2026-12-09_1805: a spec without authorAccountId + actor got 400 "body could not be parsed" (LG-0754)
    base(pwp)._request.add(200, {"data": [], "links": {}}).add(200, PROJECTS).add(200, ME).add(201, {"ruleUuid": "new"})
    pwp._request.add(200, {"rule": {"name": "N-1 New month", "trigger": {"type": "jira.jql.scheduled"},
                                    "components": [{"type": "jira.issue.edit", "conditions": [{"type": "jira.condition"}]}]}})
    out = A._create_automation_rule(pwp, RULE, True)
    post = [c for c in pwp._request.calls if c["method"] == "POST" and c["endpoint"].endswith("/rule")][0]["json"]["rule"]
    assert post["authorAccountId"] == "acct-me"
    assert post["actor"] == {"type": "ACCOUNT_ID", "actor": A.AUTOMATION_APP_ACCOUNT}
    assert out["actor"] == "Automation for Jira" and out["author"] == "acct-me"


def test_create_keeps_given_author_and_actor_and_checks_actor_shape(pwp):
    spec = {"rule": dict(RULE["rule"], authorAccountId="acct-x", actor={"type": "ACCOUNT_ID", "actor": "acct-y"})}
    base(pwp)._request.add(200, {"data": [], "links": {}}).add(200, PROJECTS)
    out = A._create_automation_rule(pwp, spec, False)
    assert out["author"] == "acct-x" and out["actor"] == "acct-y"
    assert not any(c["endpoint"] == "/rest/api/3/myself" for c in pwp._request.calls)
    bad = {"rule": dict(RULE["rule"], authorAccountId="a", actor="acct-y")}
    base(pwp)._request.add(200, {"data": [], "links": {}}).add(200, PROJECTS)
    with pytest.raises(ValueError, match="rule.actor must be"):
        A._create_automation_rule(pwp, bad, False)


def test_create_duplicate_name_refused(pwp):
    base(pwp)._request.add(200, {"data": [{"uuid": "x", "name": "n-1 new MONTH", "state": "DISABLED"}], "links": {}}).add(200, PROJECTS)
    with pytest.raises(ValueError, match="exists"):
        A._create_automation_rule(pwp, RULE, True)


def test_create_needs_name_and_trigger(pwp):
    with pytest.raises(ValueError, match="rule.name and rule.trigger"):
        A._create_automation_rule(pwp, {"rule": {"name": "x"}}, True)


def test_state_apply_and_readback(pwp):
    base(pwp)._request.add(200, {"rule": {"name": "N", "state": "DISABLED"}}).add(200, None).add(200, {"rule": {"state": "ENABLED"}})
    out = A._set_automation_rule_state(pwp, "u", True, True)
    put = [c for c in pwp._request.calls if c["method"] == "PUT"][0]
    assert out["result"] == "updated" and put["endpoint"].endswith("/rule/u/state") and put["json"] == {"value": "ENABLED"}


def test_delete_refuses_enabled_rule(pwp):
    base(pwp)._request.add(200, {"rule": {"name": "N", "state": "ENABLED", "trigger": {"type": "t"}}})
    with pytest.raises(ValueError, match="disable it first"):
        A._delete_automation_rule(pwp, "u", True)


def test_run_manual_rule_preview_and_invoke(pwp):
    base(pwp)
    pwp._request.add(200, {"id": "11084", "key": "DESK-1"})
    pwp._request.add(200, {"data": [{"id": 47, "idUuid": "uu", "name": "D-A4 Route", "userInputs": []}]})
    assert A._run_automation_rule(pwp, "d-a4 route", "desk-1", False)["result"] == "preview"
    pwp._request.add(200, {"id": "11084", "key": "DESK-1"}).add(200, {"data": [{"id": 47, "idUuid": "uu", "name": "D-A4 Route", "userInputs": []}]}).add(202, None)
    out = A._run_automation_rule(pwp, "uu", "DESK-1", True)
    inv = [c for c in pwp._request.calls if c["endpoint"].endswith("/invocation")][0]
    assert out["result"] == "started" and inv["endpoint"].endswith("/rule/manual/47/invocation")
    assert inv["json"] == {"objects": ["ari:cloud:jira:abc:issue/11084"]}


def test_run_refuses_rule_not_offered(pwp):
    base(pwp)._request.add(200, {"id": "1", "key": "DESK-1"}).add(200, {"data": []})
    with pytest.raises(ValueError, match="Scheduled and event rules cannot be run"):
        A._run_automation_rule(pwp, "New month", "DESK-1", True)
