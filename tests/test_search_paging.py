import pytest

from jira_mcp.search_paging import search_all, search_page


def test_search_all_follows_tokens(cma):
    cma._request.add(200, {"issues": [{"key": "IT-1"}, {"key": "IT-2"}], "nextPageToken": "t1", "isLast": False})
    cma._request.add(200, {"issues": [{"key": "IT-3"}], "nextPageToken": "t2", "isLast": False})
    cma._request.add(200, {"issues": [{"key": "IT-4"}], "isLast": True})
    out = search_all(cma, "project = IT", ["summary"], page_size=2)
    assert [i["key"] for i in out] == ["IT-1", "IT-2", "IT-3", "IT-4"]
    calls = cma._request.calls
    assert [c["method"] for c in calls] == ["POST"] * 3
    assert all(c["endpoint"] == "/rest/api/3/search/jql" for c in calls)
    assert "nextPageToken" not in calls[0]["json"]
    assert calls[1]["json"]["nextPageToken"] == "t1" and calls[2]["json"]["nextPageToken"] == "t2"
    assert calls[0]["json"]["maxResults"] == 2 and calls[0]["json"]["fields"] == ["summary"]


def test_search_page_islast_overrides_token(cma):
    cma._request.add(200, {"issues": [], "nextPageToken": "stale", "isLast": True})
    assert search_page(cma, "x")["next_page_token"] is None


def test_search_all_repeated_token_aborts(cma):
    cma._request.add(200, {"issues": [], "nextPageToken": "same", "isLast": False})
    cma._request.add(200, {"issues": [], "nextPageToken": "same", "isLast": False})
    with pytest.raises(RuntimeError):
        search_all(cma, "x")


def test_search_page_bad_jql(cma):
    cma._request.add(400, {"errorMessages": ["bad"], "errors": {}})
    with pytest.raises(ValueError, match="Invalid JQL"):
        search_page(cma, "nope =")


def test_search_page_retries_429(cma, no_sleep):
    cma._request.add(429, {}, {"Retry-After": "3"})
    cma._request.add(200, {"issues": [{"key": "IT-1"}], "isLast": True})
    assert len(search_page(cma, "x")["issues"]) == 1
    assert no_sleep == [3.0]


def test_client_search_issues_token(pwp):
    pwp._request.add(200, {"issues": [{"key": "ITHELP-1", "fields": {"summary": "s"}}],
                           "nextPageToken": "abc", "isLast": False})
    r = pwp.search_issues("project = ITHELP", max_results=1)
    assert r["next_page_token"] == "abc" and r["total"] == 1
    assert "nextPageToken" not in pwp._request.calls[0]["params"]
    pwp._request.add(200, {"issues": [], "isLast": True})
    r = pwp.search_issues("project = ITHELP", next_page_token="abc")
    assert r["next_page_token"] is None
    assert pwp._request.calls[1]["params"]["nextPageToken"] == "abc"
    assert pwp._request.calls[1]["method"] == "GET"
