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
