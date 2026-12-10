"""Site admin tools (handoff 2026-12-09_1313 items 1-7). Shapes copied from the MDRN site on 2026-12-09 (field
context, options, screens, tabs, screen schemes, filter search, board/filter); values synthetic."""

import pytest

from jira_mcp import admin

FIELDS = [{"id": "customfield_10098", "name": "Client", "custom": True},
          {"id": "customfield_10060", "name": "Billing", "custom": True},
          {"id": "customfield_30000", "name": "Rolled-up hours", "custom": True},
          {"id": "summary", "name": "Summary", "custom": False}]
CTX1 = {"isLast": True, "values": [{"id": "10207", "name": "Default Configuration Scheme for Client",
                                    "isGlobalContext": True, "isAnyIssueType": True}]}
CTX2 = {"isLast": True, "values": CTX1["values"] + [{"id": "10300", "name": "MCF only", "isGlobalContext": False}]}


def opts(*values, disabled=()):
    return {"isLast": True, "values": [{"id": str(100 + i), "value": v, "disabled": v in disabled} for i, v in enumerate(values)]}


CLIENTS = opts("AllianceMV", "DHR", "MCF", "Shore", "Unknown", "MDRN (internal)", "Cross-client")
PINS = ["Unknown", "MDRN (internal)", "Cross-client"]


def field_ctx(c, ctx=CTX1, options=CLIENTS):
    if getattr(c, "_field_list", None) is None:   # the field list is cached per client
        c._request.add(200, FIELDS)
    c._request.add(200, ctx).add(200, options)
    return c


def writes(c):
    return [x for x in c._request.calls if x["method"] != "GET"]


# ---------------- options

def test_list_field_options(pwp):
    pwp._request.add(200, FIELDS).add(200, CTX1).add(200, opts("A", "B", disabled=("B",)))
    out = admin._list_field_options(pwp, "client")
    assert out["field_id"] == "customfield_10098" and out["contexts"][0]["id"] == "10207"
    assert out["contexts"][0]["options"] == [{"id": "100", "value": "A", "disabled": False, "order": 0},
                                             {"id": "101", "value": "B", "disabled": True, "order": 1}]


def test_add_preview_writes_nothing(pwp):
    out = admin._add_field_option(field_ctx(pwp), "Client", "PPP", None, None, None, False)
    assert out["result"] == "preview" and out["new_order"][-1] == "PPP" and writes(pwp) == []


@pytest.mark.parametrize("v", ["mcf", " MCF "])
def test_add_duplicate_refused_case_insensitive(pwp, v):
    with pytest.raises(ValueError, match="already has 'MCF'"):
        admin._add_field_option(field_ctx(pwp), "Client", v, None, None, None, True)
    assert writes(pwp) == []


def test_add_duplicate_of_disabled_says_enable(pwp):
    with pytest.raises(ValueError, match="enable it with set_field_option"):
        admin._add_field_option(field_ctx(pwp, options=opts("Old", disabled=("Old",))), "Client", "old", None, None, None, True)


def test_add_refuses_when_several_contexts(pwp):
    pwp._request.add(200, FIELDS).add(200, CTX2)
    with pytest.raises(ValueError, match="2 contexts; pass context="):
        admin._add_field_option(pwp, "Client", "PPP", None, None, None, True)


def test_add_last_posts_without_move(pwp):
    field_ctx(pwp)._request.add(201, {"options": [{"id": "200", "value": "PPP"}]})
    out = admin._add_field_option(pwp, "Client", "PPP", None, "last", None, True)
    w = writes(pwp)
    assert out["result"] == "added" and out["option_id"] == "200" and len(w) == 1
    assert w[0]["endpoint"] == "/rest/api/3/field/customfield_10098/context/10207/option"
    assert w[0]["json"] == {"options": [{"value": "PPP"}]}


def test_add_after_named_option(pwp):
    field_ctx(pwp)._request.add(201, {"options": [{"id": "200", "value": "PPP"}]}).add(204, None)
    admin._add_field_option(pwp, "Client", "PPP", None, "dhr", None, True)
    assert writes(pwp)[1]["json"] == {"customFieldOptionIds": ["200"], "after": "101"}


def test_add_alpha_goes_before_pins(pwp):
    field_ctx(pwp)._request.add(201, {"options": [{"id": "200", "value": "Oberweis"}]}).add(204, None)
    out = admin._add_field_option(pwp, "Client", "Oberweis", None, "alpha", PINS, True)
    assert out["new_order"] == ["AllianceMV", "DHR", "MCF", "Oberweis", "Shore"] + PINS
    assert writes(pwp)[1]["json"] == {"customFieldOptionIds": ["200"], "after": "102"}


def test_add_alpha_first_moves_to_first(pwp):
    field_ctx(pwp)._request.add(201, {"options": [{"id": "200", "value": "Acme"}]}).add(204, None)
    admin._add_field_option(pwp, "Client", "Acme", None, "alpha", PINS, True)
    assert writes(pwp)[1]["json"] == {"customFieldOptionIds": ["200"], "position": "First"}


def test_add_alpha_refused_when_not_sorted(pwp):
    with pytest.raises(ValueError, match="not A-Z today"):
        admin._add_field_option(field_ctx(pwp), "Client", "PPP", None, "alpha", None, True)   # no pins: tail breaks A-Z


def test_add_alpha_refused_on_billing(pwp):
    with pytest.raises(ValueError, match="never alpha-sorted"):
        admin._add_field_option(field_ctx(pwp, options=opts("SOW", "Retainer")), "Billing", "T&M", None, "alpha", None, True)


def test_add_unknown_position_refused(pwp):
    with pytest.raises(ValueError, match="position 'Nope'"):
        admin._add_field_option(field_ctx(pwp), "Client", "PPP", None, "Nope", None, True)


def test_set_disable_preview_then_apply(pwp):
    out = admin._set_field_option(field_ctx(pwp), "Client", "mcf", True, None, None, False)
    assert out["result"] == "preview" and out["new"] == {"value": "MCF", "disabled": True} and writes(pwp) == []
    field_ctx(pwp)._request.add(204, None)
    assert admin._set_field_option(pwp, "Client", "MCF", True, None, None, True)["result"] == "updated"
    assert writes(pwp)[0]["json"] == {"options": [{"id": "102", "value": "MCF", "disabled": True}]}


def test_set_rename_clash_and_unchanged(pwp):
    with pytest.raises(ValueError, match="already has 'DHR'"):
        admin._set_field_option(field_ctx(pwp), "Client", "MCF", None, "dhr", None, True)
    assert admin._set_field_option(field_ctx(pwp), "Client", "MCF", False, None, None, True)["result"] == "unchanged"
    assert writes(pwp) == []


def test_set_needs_a_change(pwp):
    with pytest.raises(ValueError, match="nothing to change"):
        admin._set_field_option(pwp, "Client", "MCF", None, None, None, True)


def test_order_alpha_with_pins_preview(pwp):
    field_ctx(pwp, options=opts("Shore", "Unknown", "DHR", "Cross-client", "AllianceMV", "MDRN (internal)"))
    out = admin._order_field_options(pwp, "Client", None, "alpha", PINS, None, False)
    assert out["new_order"] == ["AllianceMV", "DHR", "Shore"] + PINS and writes(pwp) == []


def test_order_apply_moves_all_first_and_reads_back(pwp):
    field_ctx(pwp, options=opts("B", "A", "Unknown"))._request.add(204, None).add(200, opts("A", "B", "Unknown"))
    out = admin._order_field_options(pwp, "Client", None, "alpha", ["Unknown"], None, True)
    assert writes(pwp)[0]["json"] == {"customFieldOptionIds": ["101", "100", "102"], "position": "First"}
    assert out["result"] == "ordered"


def test_order_not_applied_when_read_back_differs(pwp):
    field_ctx(pwp, options=opts("B", "A"))._request.add(204, None).add(200, opts("B", "A"))
    assert admin._order_field_options(pwp, "Client", None, "alpha", None, None, True)["result"] == "not_applied"


def test_order_billing_alpha_refused_explicit_ok(pwp):
    with pytest.raises(ValueError, match="never alpha-sorted"):
        admin._order_field_options(field_ctx(pwp, options=opts("SOW", "Retainer")), "Billing", None, "alpha", None, None, True)
    out = admin._order_field_options(field_ctx(pwp, options=opts("SOW", "Retainer", "Internal")), "Billing",
                                     ["retainer"], "alpha", None, None, False)
    assert out["new_order"] == ["Retainer", "SOW", "Internal"]


def test_order_unknown_value_refused(pwp):
    with pytest.raises(ValueError, match="not options of Client"):
        admin._order_field_options(field_ctx(pwp), "Client", ["Nope"], "alpha", None, None, True)


def test_option_tools_refuse_system_field(pwp):
    pwp._request.add(200, FIELDS)
    with pytest.raises(ValueError, match="not a custom field"):
        admin._list_field_options(pwp, "summary")


# ---------------- filters

FILTER = {"id": "10029", "name": "Old filter", "jql": "project = ENG", "description": "d"}


def test_update_filter_invalid_jql_refused(pwp):
    pwp._request.add(200, FILTER).add(200, {"queries": [{"query": "x", "errors": ["bad"]}]})
    with pytest.raises(ValueError, match="invalid JQL, nothing changed"):
        admin._update_filter(pwp, "10029", "project = = ENG", None, None, True)
    assert all(c["method"] != "PUT" for c in pwp._request.calls)


def test_update_filter_preview_then_apply(pwp):
    pwp._request.add(200, FILTER)
    out = admin._update_filter(pwp, "10029", None, "New name", None, False)
    assert out["old"]["name"] == "Old filter" and out["new"]["name"] == "New name" and writes(pwp) == []
    new = dict(FILTER, name="New name")
    pwp._request.add(200, FILTER).add(200, new).add(200, new)
    out = admin._update_filter(pwp, "10029", None, "New name", None, True)
    assert out["result"] == "updated"
    assert writes(pwp)[0]["json"] == {"name": "New name", "jql": "project = ENG", "description": "d"}


def test_update_filter_not_applied(pwp):
    pwp._request.add(200, FILTER).add(200, FILTER).add(200, FILTER)
    assert admin._update_filter(pwp, "10029", None, "New name", None, True)["result"] == "not_applied"


def test_delete_filter_refused_when_board_uses_it(pwp):
    pwp._request.add(200, FILTER).add(200, {"values": [{"id": 7, "name": "ENG board"}]})
    with pytest.raises(ValueError, match="used by board.*7 ENG board"):
        admin._delete_filter(pwp, "10029", True)
    assert writes(pwp) == []


def test_delete_filter_preview_then_delete(pwp):
    pwp._request.add(200, FILTER).add(200, {"values": []})
    assert admin._delete_filter(pwp, "10029", False)["result"] == "preview" and writes(pwp) == []
    pwp._request.add(200, FILTER).add(200, {"values": []}).add(204, None)
    assert admin._delete_filter(pwp, "10029", True)["result"] == "deleted"
    assert writes(pwp)[0] == {"method": "DELETE", "endpoint": "/rest/api/3/filter/10029", "params": None, "json": None}


def test_filter_404(pwp):
    pwp._request.add(404, {})
    with pytest.raises(ValueError, match="filter 10029: not found"):
        admin._delete_filter(pwp, "10029", True)


# ---------------- screens

TABS = [{"id": 10071, "name": "Field Tab"}, {"id": 10090, "name": "Billing"}]
TAB_FIELDS = [{"id": "summary", "name": "Summary"}, {"id": "customfield_10098", "name": "Client"}]


def screen_lookup(c, name="ENG: Kanban Epic Screen", sid=10070):
    c._request.add(200, {"isLast": True, "values": [{"id": sid, "name": name}]})
    return c


def test_add_field_to_screen_preview_and_apply(pwp):
    screen_lookup(pwp)._request.add(200, FIELDS).add(200, TABS).add(200, TAB_FIELDS).add(200, [])
    out = admin._add_field_to_screen(pwp, "eng: kanban epic screen", "Rolled-up hours", None, False)
    assert out["result"] == "preview" and out["tab_id"] == 10071 and writes(pwp) == []
    screen_lookup(pwp)._request.add(200, TABS).add(200, TAB_FIELDS).add(200, []).add(201, {})
    pwp.__dict__.setdefault("_meta_cache", {})["edit:ENG-1"] = (0, [])
    out = admin._add_field_to_screen(pwp, "ENG: Kanban Epic Screen", "Rolled-up hours", "billing", True)
    assert out["result"] == "added"
    assert "_meta_cache" not in pwp.__dict__   # LG-0757: cached edit / create screens dropped
    assert writes(pwp)[0]["endpoint"] == "/rest/api/3/screens/10070/tabs/10090/fields"
    assert writes(pwp)[0]["json"] == {"fieldId": "customfield_30000"}


def test_add_field_to_screen_refuses_when_there(pwp):
    screen_lookup(pwp)._request.add(200, FIELDS).add(200, TABS).add(200, TAB_FIELDS).add(200, [])
    with pytest.raises(ValueError, match="already on screen 10070"):
        admin._add_field_to_screen(pwp, "10070", "customfield_10098", None, True)


def test_screen_name_must_match_exactly(pwp):
    pwp._request.add(200, {"isLast": True, "values": [{"id": 10070, "name": "ENG: Kanban Epic Screen v2"}]})
    with pytest.raises(ValueError, match="not found"):
        admin._add_field_to_screen(pwp, "ENG: Kanban Epic Screen", "summary", None, True)


def test_list_screens_for_project_walks_schemes(pwp):
    pwp._request.add(200, {"isLast": True, "values": [{"id": 10068, "name": "ENG: Kanban Default Issue Screen"},
                                                      {"id": 10070, "name": "ENG: Kanban Epic Screen"}]})
    pwp._request.add(200, {"id": "10007", "issueTypes": [{"id": "10000", "name": "Epic"}]})
    pwp._request.add(200, {"isLast": True, "values": [{"issueTypeScreenScheme": {"id": "10007"}, "projectIds": ["10007"]}]})
    pwp._request.add(200, {"isLast": True, "values": [{"issueTypeId": "default", "screenSchemeId": "10026"},
                                                      {"issueTypeId": "10000", "screenSchemeId": "10028"}]})
    pwp._request.add(200, {"isLast": True, "values": [{"id": 10026, "screens": {"default": 10068}}]})
    pwp._request.add(200, {"isLast": True, "values": [{"id": 10028, "screens": {"default": 10070, "create": 10068}}]})
    out = admin._list_screens(pwp, "ENG", None, False)
    by = {r["id"]: r for r in out}
    assert by[10068]["uses"] == ["default: default", "Epic: create"] and by[10070]["uses"] == ["Epic: default"]
    assert "tabs" not in by[10068]


def test_register_nine_tools(stub_mcp):
    admin.register(stub_mcp, lambda: None)
    assert set(stub_mcp.tools) == {"list_field_options", "add_field_option", "set_field_option", "order_field_options",
                                   "update_filter", "delete_filter", "list_screens", "add_field_to_screen",
                                   "set_field_description"}
