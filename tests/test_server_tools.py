"""Server-level tools: CMA friendly fields on create/update/get, SITE-A path unchanged."""

import asyncio

import pytest

from jira_mcp import server
from jira_mcp.adf import md_to_adf
from tests.conftest import SITE_FIELDS, meta_fields, meta_types, pri


@pytest.fixture
def use(monkeypatch):
    def _use(client):
        monkeypatch.setattr(server, "_client", client)
        return client
    return _use


def test_tool_list():
    names = {t.name for t in asyncio.run(server.mcp.list_tools())}
    assert len(names) == 69
    assert {"list_request_types", "create_request", "set_request_type", "create_component",
            "update_component", "delete_worklog", "update_worklog", "move_worklog", "explain_field",
            "set_field_visibility"} <= names
    assert {"get_automation_rule", "create_automation_rule", "set_automation_rule_state", "delete_automation_rule",
            "run_automation_rule", "create_field", "list_trashed_fields", "restore_field", "trash_field",
            "create_version", "delete_project"} <= names
    assert {"set_field_description", "bulk_update", "move_issues", "worklog_report", "get_tree", "get_edit_fields",
            "list_automation_rules"} <= names
    assert {"find_by_vault_id", "list_statuses", "validate_jql", "describe_create",
            "add_worklog", "get_worklogs", "log_worklogs_csv",
            "list_field_options", "add_field_option", "set_field_option", "order_field_options",
            "update_filter", "delete_filter", "list_screens", "add_field_to_screen"} <= names


def test_create_issue_cma_fields(cma, use):
    use(cma)
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(200, meta_types(("1", "Maintenance", 0)))
    cma._request.add(200, meta_fields(pri("P1", "P2", "P3")))
    cma._request.add(201, {"key": "IT-7", "id": "7"})
    out = server.create_issue(project="IT", issue_type="maintenance", summary="s", vault_id="ISS-0007",
                              cma_fields={"waiting_on": "Vendor", "systems": ["ERP"]})
    assert out["key"] == "IT-7"
    body = cma._request.calls[3]["json"]["fields"]
    assert body["issuetype"] == {"name": "Maintenance"}   # resolved, case-insensitive
    assert body["customfield_10100"] == "ISS-0007"
    assert body["customfield_10103"] == {"value": "Vendor"}
    assert body["customfield_10106"] == [{"value": "ERP"}]
    assert body["priority"] == {"name": "P3"}  # CMA default, not Medium


def test_create_issue_pwp_unchanged(pwp, use):
    use(pwp)
    pwp._request.add(200, meta_types(("5", "Normal Change", 0)))
    pwp._request.add(200, meta_fields(pri("Highest", "High", "Medium", "Low")))
    pwp._request.add(201, {"key": "ITCM-1", "id": "1"})
    server.create_issue(project="ITCM", issue_type="Normal Change", summary="s", risk_level="Low")
    f = pwp._request.calls[2]["json"]["fields"]
    assert "priority" not in f  # no hardcoded default; the project's scheme default applies
    assert f["customfield_10059"] == {"value": "Low"}
    assert not any(c["endpoint"] == "/rest/api/3/field" for c in pwp._request.calls)  # no GET /field on SITE-A


def test_cma_fields_refused_on_pwp(pwp, use):
    use(pwp)
    with pytest.raises(ValueError, match="CMA site"):
        server.create_issue(project="ITCM", issue_type="x", summary="s", vault_id="ISS-1")
    assert pwp._request.calls == []


def test_vault_id_missing_on_site(cma, use):
    use(cma)
    cma._request.add(200, [f for f in SITE_FIELDS if f["name"] != "Vault ID"])
    with pytest.raises(KeyError, match="does not exist"):
        server.create_issue(project="IT", issue_type="x", summary="s", vault_id="ISS-1")


def test_update_issue_cma_only_fields(cma, use):
    use(cma)
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(204, None)
    cma._request.add(200, {"key": "IT-7", "fields": {"updated": "u", "project": {"key": "IT"}}})
    out = server.update_issue(issue_key="IT-7", cma_fields={"waiting_on": None, "vault_created": "2026-10-01"})
    assert out == {"key": "IT-7", "updated": "u"}
    assert cma._request.calls[1]["json"] == {"fields": {"customfield_10103": None,
                                                        "customfield_10116": "2026-10-01"}}


def test_get_issue_cma_decodes(cma, use):
    use(cma)
    cma._request.add(200, {"key": "IT-7", "fields": {
        "summary": "s", "project": {"key": "IT"}, "customfield_10100": "ISS-0007",
        "customfield_10103": {"value": "Vendor", "id": "1"}, "customfield_10010": {"x": 1}}})
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(200, {"fields": {"description": md_to_adf("line1\nline2\n\n| a | b |\n|---|---|\n| 1 | 2 |")}})
    out = server.get_issue("IT-7")
    assert out["cma_fields"] == {"vault_id": "ISS-0007", "waiting_on": "Vendor"}
    assert out["description"] == "line1\nline2\na | b\n1 | 2"     # RV2-26: line breaks + table kept
    # stale dead-site IT mapping gone: 10010 stays raw
    assert "request_type" not in out and "customfield_10010" in out["custom_fields"]


def test_search_issues_tool_token(pwp, use):
    use(pwp)
    pwp._request.add(200, {"issues": [], "isLast": True})
    out = server.search_issues("project = ITHELP", next_page_token="tok")
    assert out["next_page_token"] is None
    assert pwp._request.calls[0]["params"]["nextPageToken"] == "tok"


def test_update_issue_no_fields_raises_before_client(monkeypatch):
    # SITE-A behaviour as at HEAD: the "no fields" error comes before any client/credential lookup
    def boom():
        raise AssertionError("client must not be built")
    monkeypatch.setattr(server, "_get_client", boom)
    with pytest.raises(ValueError, match="At least one field"):
        server.update_issue(issue_key="ITCM-1")


@pytest.mark.parametrize("kw", [{"rollback_plan": "x"}, {"approvers": [{"accountId": "a"}]}, {"risk_level": "Low"},
                                {"implementation_window_start": "2026-11-02T09:00:00.000-0600"}])
def test_cma_refuses_legacy_itcm_params(cma, use, kw):
    """RV2-28: SITE-A ITCM parameters are refused on CMA (no request made) and name the cma_fields key."""
    use(cma)
    with pytest.raises(ValueError, match="not used on the CMA site"):
        server.create_issue(project="CHM", issue_type="Change", summary="s", **kw)
    with pytest.raises(ValueError, match="not used on the CMA site"):
        server.update_issue(issue_key="CHM-1", summary="s", **kw)
    assert cma._request.calls == []
