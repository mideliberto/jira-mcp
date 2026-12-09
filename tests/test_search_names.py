"""search_issues accepts field names ("Billing") as well as ids (handoff 2026-12-09_1313 item 8). Shapes from the
MDRN site (field list, search/jql); values synthetic."""

import pytest

from jira_mcp import server
from tests.conftest import _client

FIELDS = [{"id": "summary", "name": "Summary", "custom": False}, {"id": "parent", "name": "Parent", "custom": False},
          {"id": "customfield_10060", "name": "Billing", "custom": True},
          {"id": "customfield_10066", "name": "Billing role", "custom": True},
          {"id": "customfield_10098", "name": "Client", "custom": True},
          {"id": "customfield_20001", "name": "Dup", "custom": True}, {"id": "customfield_20002", "name": "dup", "custom": True}]
HIT = {"issues": [{"key": "ENG-3", "fields": {"summary": "s", "customfield_10060": {"value": "SOW"},
                                              "parent": {"key": "ENG-1"}}}], "isLast": True}


@pytest.fixture
def mdrn(monkeypatch):
    c = _client("https://mdrn-example.atlassian.net")
    monkeypatch.setattr(server, "_client", c)
    return c


def test_names_resolve_to_ids_and_come_back_under_the_name(mdrn):
    mdrn._request.add(200, FIELDS).add(200, HIT)
    out = server.search_issues("key = ENG-3", fields=["summary", "Billing", "parent"])
    assert mdrn._request.calls[1]["params"]["fields"] == "summary,customfield_10060,parent"
    assert out["issues"][0]["Billing"] == {"value": "SOW"} and out["issues"][0]["parent"] == {"key": "ENG-1"}


def test_name_match_ignores_case(mdrn):
    mdrn._request.add(200, FIELDS).add(200, HIT)
    out = server.search_issues("key = ENG-3", fields=["billing role"])
    assert mdrn._request.calls[1]["params"]["fields"] == "customfield_10066" and "billing role" in out["issues"][0]


def test_ids_need_no_field_lookup(mdrn):
    mdrn._request.add(200, HIT)
    out = server.search_issues("key = ENG-3", fields=["summary", "customfield_10060", "parent"])
    assert len(mdrn._request.calls) == 1 and out["issues"][0]["customfield_10060"] == {"value": "SOW"}


def test_unknown_name_refused_before_search(mdrn):
    mdrn._request.add(200, FIELDS).add(200, FIELDS)
    with pytest.raises(ValueError, match="unknown field 'Biling'"):
        server.search_issues("key = ENG-3", fields=["Biling"])
    assert [c["endpoint"] for c in mdrn._request.calls] == ["/rest/api/3/field"] * 2   # refetched once, no search


def test_new_field_found_after_refetch(mdrn):
    mdrn._request.add(200, FIELDS).add(200, HIT).add(200, FIELDS + [{"id": "customfield_30000", "name": "Rolled-up hours"}]).add(200, HIT)
    server.search_issues("key = ENG-3", fields=["Billing"])
    server.search_issues("key = ENG-3", fields=["Rolled-up hours"])
    assert mdrn._request.calls[3]["params"]["fields"] == "customfield_30000"


def test_ambiguous_name_refused(mdrn):
    mdrn._request.add(200, FIELDS)
    with pytest.raises(ValueError, match="customfield_20001.*customfield_20002"):
        server.search_issues("key = ENG-3", fields=["DUP"])


def test_field_list_fetched_once_per_client(mdrn):
    mdrn._request.add(200, FIELDS).add(200, HIT).add(200, HIT)
    server.search_issues("key = ENG-3", fields=["Billing"])
    server.search_issues("key = ENG-3", fields=["Client"])
    assert [c["endpoint"] for c in mdrn._request.calls] == ["/rest/api/3/field", "/rest/api/3/search/jql", "/rest/api/3/search/jql"]
