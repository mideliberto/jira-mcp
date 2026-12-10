"""explain_field / set_field_visibility (handoff 2026-12-10_1400). Scheme shapes as the MDRN site on 2026-12-10
(issue type screen scheme 10004 -> Epic screen scheme 10020 -> screen 10048; /fieldconfigurationscheme/project empty);
values synthetic."""

import pytest

from jira_mcp import field_explain as F

FIELDS = [{"id": "customfield_10060", "name": "Billing"}, {"id": "summary", "name": "Summary"}]
PAGE = lambda *v: {"isLast": True, "values": list(v)}


def writes(c):
    return [x for x in c._request.calls if x["method"] in ("POST", "PUT", "DELETE")]


def trace(r, on_screen=True, fcs=None, hidden=False, covering=True, editable=False):
    r.add(200, {"key": "MDRN-164", "fields": {"issuetype": {"id": "10000", "name": "Epic"},
                                              "project": {"id": "10004", "key": "MDRN"}}})
    r.add(200, FIELDS)                                                                       # _all_fields
    r.add(200, PAGE({"issueTypeScreenScheme": {"id": "10004", "name": "MDRN ITSS"}}))
    r.add(200, PAGE({"issueTypeId": "default", "screenSchemeId": "10018"}, {"issueTypeId": "10000", "screenSchemeId": "10020"}))
    r.add(200, PAGE({"id": 10020, "name": "Epic SS", "screens": {"default": 10048}}))
    r.add(200, PAGE({"id": 10048, "name": "MDRN: Kanban Epic Screen"}))
    r.add(200, [{"id": 1, "name": "Field Tab"}])
    r.add(200, [{"id": "customfield_10060" if on_screen else "summary", "name": "x"}])
    r.add(200, {"values": [fcs] if fcs else []})                                             # fcs/project
    r.add(200, PAGE({"id": 10000, "name": "Default Field Configuration", "isDefault": True},
                    {"id": 10015, "name": "JSM FC for Space DESK"}))
    if fcs:
        r.add(200, {"values": [{"issueTypeId": "default", "fieldConfigurationId": "10015"}]})
        r.add(200, PAGE({"id": "customfield_10060", "isHidden": hidden}))
    else:
        r.add(200, PAGE({"id": "customfield_10060", "isHidden": False}))
        r.add(200, PAGE({"id": "customfield_10060", "isHidden": hidden}))
    r.add(200, PAGE({"id": "10164", "name": "Billing ctx"}))
    r.add(200, PAGE({"contextId": "10164", "projectId": "10004" if covering else "10007"}))
    r.add(200, PAGE({"contextId": "10164", "isAnyIssueType": True}))
    r.add(200, {"fields": {"customfield_10060": {}} if editable else {"summary": {}}})


def test_editable(pwp):
    trace(pwp._request, editable=True)
    out = F._explain_field(pwp, "mdrn-164", "Billing")
    assert out["verdict"].startswith("editable") and out["screens"]["edit_screen_id"] == 10048
    assert out["screens"]["field_on_edit_screen"] == "yes (tab Field Tab)" and writes(pwp) == []


def test_not_on_edit_screen_names_it(pwp):
    trace(pwp._request, on_screen=False)
    out = F._explain_field(pwp, "MDRN-164", "Billing")
    assert "add_field_to_screen(10048, 'Billing')" in out["verdict"]


def test_hidden_in_mapped_configuration(pwp):
    trace(pwp._request, fcs={"fieldConfigurationScheme": {"id": "10004", "name": "JSM scheme"}}, hidden=True)
    out = F._explain_field(pwp, "MDRN-164", "Billing")
    assert out["field_configuration"]["id"] == "10015" and "set_field_visibility('10015', 'Billing'" in out["verdict"]


def test_hidden_somewhere_when_api_gives_no_scheme(pwp):
    trace(pwp._request, hidden=True)
    out = F._explain_field(pwp, "MDRN-164", "Billing")
    assert out["field_configuration"]["field_hidden_in"] == ["10015 JSM FC for Space DESK"]
    assert "does not say which one" in out["verdict"]


def test_no_covering_context(pwp):
    trace(pwp._request, covering=False)
    out = F._explain_field(pwp, "MDRN-164", "Billing")
    assert "no context of Billing covers MDRN" in out["verdict"]


def test_set_visibility_preview_apply_and_refusals(pwp):
    r = pwp._request
    cfgs = PAGE({"id": 10000, "name": "Default Field Configuration"})
    r.add(200, cfgs).add(200, FIELDS).add(200, PAGE({"id": "customfield_10060", "isHidden": True}))
    out = F._set_field_visibility(pwp, "default field configuration", "Billing", False, False)
    assert out["result"] == "preview" and out["hidden_before"] is True and writes(pwp) == []
    r.add(200, cfgs).add(200, PAGE({"id": "customfield_10060", "isHidden": True}))   # field list cached now
    r.add(204, None).add(200, PAGE({"id": "customfield_10060", "isHidden": False}))
    out = F._set_field_visibility(pwp, "10000", "Billing", False, True)
    assert writes(pwp)[0]["json"] == {"fieldConfigurationItems": [{"id": "customfield_10060", "isHidden": False}]}
    assert out["result"] == "updated"
    r.add(200, cfgs).add(200, PAGE({"id": "customfield_10060", "isHidden": False}))
    with pytest.raises(ValueError, match="already shown"):
        F._set_field_visibility(pwp, "10000", "Billing", False, True)
    r.add(200, cfgs)
    with pytest.raises(ValueError, match="not found"):
        F._set_field_visibility(pwp, "Nope", "Billing", False, True)
