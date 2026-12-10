"""JSM request tools (handoff 2026-12-09_1837) and component tools (1805 addendum 2). Shapes as the MDRN site
(servicedeskapi, createmeta, components) on 2026-12-09; values synthetic."""

import pytest

from jira_mcp import components as C
from jira_mcp import jsm as S
from tests.conftest import meta_fields, mf

DESKS = {"values": [{"id": "2", "projectKey": "MCF"}, {"id": "3", "projectKey": "DESK"}]}
TYPES = {"values": [{"id": "29", "name": "Emailed request", "issueTypeId": "10012"},
                    {"id": "33", "name": "Partner escalation: request", "issueTypeId": "10012"}]}
FORM33 = {"canRaiseOnBehalfOf": True, "requestTypeFields": [
    {"fieldId": "summary", "name": "Summary", "required": True},
    {"fieldId": "description", "name": "Description", "required": False},
    {"fieldId": "customfield_10098", "name": "Client", "required": True},
    {"fieldId": "customfield_10101", "name": "Partner ref", "required": True}]}
SCREEN = meta_fields(mf("summary", "Summary"), mf("description", "Description"),
                     mf("customfield_10098", "Client", "option", "select", allowed=[{"id": "501", "value": "Acme"}]),
                     mf("customfield_10101", "Partner ref", "string", "textfield"))
EDIT = {"fields": {"customfield_10060": mf("customfield_10060", "Billing", "option", "select",
                                           allowed=[{"id": "601", "value": "Billable"}])}}  # edit screen only
FIELDS = [{"id": "customfield_10010", "name": "Request Type", "schema": {"custom": "com.atlassian.servicedesk:vp-origin"}}]


def writes(c):
    return [x for x in c._request.calls if x["method"] in ("POST", "PUT", "DELETE")]


def head(c, form=FORM33, billing=False):
    c._request.add(200, DESKS).add(200, TYPES).add(200, form).add(200, SCREEN)
    if billing:
        c._request.add(200, {"issues": [{"key": "DESK-8"}]}).add(200, EDIT)
    return c


def test_create_request_preview_splits_form_and_after(pwp):
    out = S._create_request(head(pwp, billing=True), "desk", "partner escalation: REQUEST", "s", "d",
                            {"Client": "acme", "Partner ref": "P-1", "Billing": "billable"}, None, False)
    assert out["result"] == "preview" and writes(pwp) == []
    assert out["on_request_form"] == {"Client": {"id": "501"}, "Partner ref": "P-1"}
    assert out["set_after_create"] == {"Billing": {"id": "601"}}
    assert out["request_type"] == "33: Partner escalation: request"


def test_create_request_apply_posts_request_then_silent_update(pwp):
    head(pwp, billing=True)
    pwp._request.add(201, {"issueKey": "DESK-11"}).add(204, None).add(200, FIELDS).add(200, {"fields": {
        "issuetype": {"name": "[System] Service request"},
        "customfield_10010": {"requestType": {"name": "Partner escalation: request"}},
        "customfield_10098": {"value": "Acme"}, "customfield_10101": "P-1", "customfield_10060": {"value": "Billable"}}})
    out = S._create_request(pwp, "DESK", "33", "s", "d", {"Client": "Acme", "Partner ref": "P-1", "Billing": "Billable"},
                            "cust@example.com", True)
    post, put = writes(pwp)
    assert post["endpoint"] == "/rest/servicedeskapi/request"
    assert post["json"] == {"serviceDeskId": "3", "requestTypeId": "33", "raiseOnBehalfOf": "cust@example.com",
                            "requestFieldValues": {"summary": "s", "description": "d",
                                                   "customfield_10098": {"id": "501"}, "customfield_10101": "P-1"}}
    assert put["endpoint"] == "/rest/api/3/issue/DESK-11" and put["params"] == {"notifyUsers": "false"}
    assert put["json"] == {"fields": {"customfield_10060": {"id": "601"}}}
    assert out["result"] == "created" and out["key"] == "DESK-11"


def test_create_request_refuses_unknown_type_missing_required_and_non_desk(pwp):
    pwp._request.add(200, DESKS).add(200, TYPES)
    with pytest.raises(ValueError, match="unknown_request_type.*29: Emailed request"):
        S._create_request(pwp, "DESK", "Nope", "s", None, None, None, True)
    with pytest.raises(ValueError, match=r"missing_required.*\['Client', 'Partner ref'\]"):
        S._create_request(head(pwp), "DESK", "33", "s", None, None, None, True)
    pwp._request.add(200, DESKS)
    with pytest.raises(ValueError, match="ENG is not a service desk"):
        S._create_request(pwp, "ENG", "33", "s", None, None, None, True)
    assert writes(pwp) == []


def test_set_request_type_changes_issue_type_when_needed(pwp, monkeypatch):
    """Live 2026-12-09: an edit with issuetype -> 400 "The issue type selected is invalid."; the type changes by
    bulk move first, then the edit sets only the request type."""
    moves = []

    def fake_move(client, keys, new_type, parent, confirm, *a, **k):
        moves.append((keys, new_type, confirm))
        return {"result": "moved" if confirm else "preview", "status_after": {keys[0]: "Waiting for support"}}
    monkeypatch.setattr(S.move_issues, "_move_issues", fake_move)

    def q():
        pwp._request.add(200, {"key": "DESK-9", "fields": {"issuetype": {"name": "Task", "hierarchyLevel": 0},
                                                           "project": {"key": "DESK"}}})
        pwp._request.add(200, DESKS).add(200, TYPES).add(200, FIELDS).add(200, {"fields": {"issuetype": {"name": "Task"}}})
        pwp._request.add(200, {"issueTypes": [{"id": "10012", "name": "[System] Service request", "hierarchyLevel": 0},
                                              {"id": "10015", "name": "Task", "hierarchyLevel": 0}], "total": 2})
    q()
    out = S._set_request_type(pwp, "desk-9", "Emailed request", False)
    assert out["result"] == "preview" and out["issue_type_after"] == "[System] Service request" and writes(pwp) == []
    pwp._request.add(200, {"key": "DESK-9", "fields": {"issuetype": {"name": "Task", "hierarchyLevel": 0},
                                                       "project": {"key": "DESK"}}})
    pwp._request.add(200, DESKS).add(200, TYPES).add(200, FIELDS).add(200, {"fields": {"issuetype": {"name": "Task"}}})
    pwp._request.add(204, None).add(200, {"fields": {"issuetype": {"name": "[System] Service request"},
                                                     "customfield_10010": {"requestType": {"name": "Emailed request"}}}})
    out = S._set_request_type(pwp, "DESK-9", "29", True)
    assert moves == [(["DESK-9"], "[System] Service request", False)] * 2 + [(["DESK-9"], "[System] Service request", True)]
    assert writes(pwp)[0]["json"] == {"fields": {"customfield_10010": "29"}}
    assert writes(pwp)[0]["params"] == {"notifyUsers": "false"} and out["result"] == "updated"
    assert out["status_after_move"] == "Waiting for support"


def test_set_request_type_refused_when_move_refused(pwp, monkeypatch):
    monkeypatch.setattr(S.move_issues, "_move_issues", lambda *a, **k: {"result": "refused", "problems": ["DESK-9: 2 children"]})
    pwp._request.add(200, {"key": "DESK-9", "fields": {"issuetype": {"name": "Task", "hierarchyLevel": 0},
                                                       "project": {"key": "DESK"}}})
    pwp._request.add(200, DESKS).add(200, TYPES).add(200, FIELDS).add(200, {"fields": {"issuetype": {"name": "Task"}}})
    pwp._request.add(200, {"issueTypes": [{"id": "10012", "name": "[System] Service request", "hierarchyLevel": 0}], "total": 1})
    with pytest.raises(ValueError, match="cannot change Task"):
        S._set_request_type(pwp, "DESK-9", "29", True)
    assert writes(pwp) == []


COMPS = [{"id": "1", "name": "Chicago firewall"}]


def test_create_component_preview_apply_and_dup(pwp):
    pwp._request.add(200, COMPS)
    out = C._create_component(pwp, "eng", "PP5 interim server", None, None, False)
    assert out["result"] == "preview" and out["existing"] == ["Chicago firewall"] and writes(pwp) == []
    pwp._request.add(200, COMPS).add(201, {"id": "2"}).add(200, COMPS + [{"id": "2", "name": "PP5 interim server"}])
    out = C._create_component(pwp, "ENG", "PP5 interim server", "d", None, True)
    assert writes(pwp)[0]["json"] == {"project": "ENG", "name": "PP5 interim server", "description": "d"}
    assert out["result"] == "created" and out["component_id"] == "2"
    pwp._request.add(200, COMPS)
    with pytest.raises(ValueError, match="already has component"):
        C._create_component(pwp, "ENG", "chicago FIREWALL", None, None, True)


def test_update_component_rename_and_refusals(pwp):
    two = COMPS + [{"id": "2", "name": "Circuit"}]
    pwp._request.add(200, two)
    with pytest.raises(ValueError, match="already has component 'Circuit'"):
        C._update_component(pwp, "ENG", "chicago firewall", "circuit", None, True)
    pwp._request.add(200, two).add(200, two)
    with pytest.raises(ValueError, match="has no component"):
        C._update_component(pwp, "ENG", "Nope", "X", None, True)
    with pytest.raises(ValueError, match="nothing to change"):
        C._update_component(pwp, "ENG", "1", "Chicago firewall", None, True)
    pwp._request.add(200, two).add(200, {}).add(200, [{"id": "1", "name": "Chicago firewall (Fortigate)"}])
    out = C._update_component(pwp, "ENG", "1", "Chicago firewall (Fortigate)", None, True)
    assert writes(pwp)[-1]["endpoint"] == "/rest/api/3/component/1" and out["result"] == "updated"


def test_create_request_edit_only_field_without_sample_refused(pwp):
    head(pwp)
    pwp._request.add(200, {"issues": []})
    with pytest.raises(ValueError, match="no DESK issue of that type"):
        S._create_request(pwp, "DESK", "33", "s", None, {"Client": "Acme", "Partner ref": "P", "Billing": "x"}, None, True)
    assert writes(pwp) == []
