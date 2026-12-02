from jira_mcp import retry


def test_retry_after_honoured(cma, no_sleep):
    cma._request.add(429, {}, {"Retry-After": "5"}).add(429, {}).add(200, {"ok": 1})
    r = retry.request(cma, "GET", "/x")
    assert r.status_code == 200
    assert no_sleep == [5.0, 2.0]  # second: no header -> 2**1


def test_retry_gives_up(cma, no_sleep):
    for _ in range(3):
        cma._request.add(429, {})
    assert retry.request(cma, "GET", "/x", max_retries=2).status_code == 429
    assert len(no_sleep) == 2


def test_503_not_retried_on_post(cma, no_sleep):
    cma._request.add(503, {})
    assert retry.request(cma, "POST", "/x").status_code == 503
    assert no_sleep == []


def test_503_retried_on_get(cma, no_sleep):
    cma._request.add(503, {}).add(200, {})
    assert retry.request(cma, "GET", "/x").status_code == 200
    assert no_sleep == [1.0]


def test_wait_capped(cma, no_sleep):
    cma._request.add(429, {}, {"Retry-After": "600"}).add(200, {})
    retry.request(cma, "GET", "/x")
    assert no_sleep == [60.0]


def test_503_retried_on_read_only_search_post(cma, no_sleep):
    """RV2-30: POST /search/jql and /search/approximate-count are read-only: retried on 503."""
    for ep in ("/rest/api/3/search/jql", "/rest/api/3/search/approximate-count"):
        cma._request.add(503, {}).add(200, {})
        assert retry.request(cma, "POST", ep, json_data={"jql": "x"}).status_code == 200
    assert len(no_sleep) == 2
