import pytest

from jira_mcp.vault_ids import find_by_vault_id, vault_id_index
from tests.conftest import SITE_FIELDS


def _iss(key, vid, project="IT"):
    return {"key": key, "id": key[-1], "fields": {"customfield_10100": vid, "project": {"key": project},
                                                   "issuetype": {"name": "Task"}, "status": {"name": "Backlog"},
                                                   "summary": "s", "updated": "u"}}


def test_find_exact_post_filter(cma):
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(200, {"issues": [_iss("IT-1", "ISS-0001"), _iss("IT-2", "ISS-0001x"),
                                      _iss("IT-3", " ISS-0001 ")], "isLast": True})
    out = find_by_vault_id(cma, "ISS-0001", ["IT", "IMP"])
    assert [o["key"] for o in out] == ["IT-1", "IT-3"]
    jql = cma._request.calls[1]["json"]["jql"]
    assert jql == 'cf[10100] ~ "ISS-0001" AND project in ("IT", "IMP")'


def _projects(*keys):
    return {"values": [{"key": k} for k in keys], "isLast": True}


def test_find_escapes_quotes(cma):
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(200, _projects("IT", "IMP", "ITPROJECT", "CHM"))
    cma._request.add(200, {"issues": [], "isLast": True})
    find_by_vault_id(cma, 'A"B\\C')
    # default scope = the production projects (+ GRC once it exists; a pilot such as ZTEST only when named)
    assert cma._request.calls[1]["endpoint"] == "/rest/api/3/project/search"
    assert cma._request.calls[1]["params"]["keys"] == ["IT", "IMP", "ITPROJECT", "CHM", "GRC"]
    assert cma._request.calls[2]["json"]["jql"] == 'cf[10100] ~ "A\\"B\\\\C" AND project in ("IT", "IMP", "ITPROJECT", "CHM")'


def test_find_default_covers_grc_when_it_exists(cma):
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(200, _projects("IT", "IMP", "ITPROJECT", "CHM", "GRC"))
    cma._request.add(200, {"issues": [_iss("GRC-1", "RR-SEC-001", "GRC")], "isLast": True})
    out = find_by_vault_id(cma, "RR-SEC-001")
    assert [o["key"] for o in out] == ["GRC-1"] and out[0]["project"] == "GRC"
    assert cma._request.calls[2]["json"]["jql"].endswith('project in ("IT", "IMP", "ITPROJECT", "CHM", "GRC")')


def test_find_explicit_keys_skip_project_lookup(cma):
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(200, {"issues": [], "isLast": True})
    find_by_vault_id(cma, "X", ["ZGRC"])
    assert [c["endpoint"] for c in cma._request.calls][1] != "/rest/api/3/project/search"


def test_find_refuses_non_cma(pwp):
    with pytest.raises(ValueError, match="CMA-only"):
        find_by_vault_id(pwp, "ISS-0001")


def test_vault_id_index(cma):
    cma._request.add(200, SITE_FIELDS)
    cma._request.add(200, {"issues": [_iss("IT-1", "ISS-0001"), _iss("IMP-1", "ENH-0001", "IMP")],
                           "nextPageToken": "t", "isLast": False})
    cma._request.add(200, {"issues": [_iss("IT-9", "ISS-0001")], "isLast": True})
    idx = vault_id_index(cma)
    assert sorted(idx) == ["ENH-0001", "ISS-0001"]
    assert [r["key"] for r in idx["ISS-0001"]] == ["IT-1", "IT-9"]  # duplicate visible to caller
    assert cma._request.calls[1]["json"]["jql"] == \
        'cf[10100] is not EMPTY AND project in ("IT", "IMP", "ITPROJECT", "CHM") ORDER BY key ASC'
