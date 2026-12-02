"""
Library entry points for the CMA loader / sync (spec §2.8 / §2.9) — no MCP tools

create_issue_raw, bulk_create (POST /rest/api/3/issue/bulk, 50 per call),
link (idempotent, direction verified by read-back), get_links, set_rank
(agile rank API), get_property / set_property (issue properties),
list_transitions / transition_raw (transition by id, optional screen fields).
Every call goes through retry.request (429 / 503 backoff with Retry-After).
Nothing here logs request or response bodies.

Lives in its own module per the repo pattern (new capability = new file).
"""

from typing import Any, Optional

from jira_mcp import retry
from jira_mcp.jira_client import JiraClient

BULK_CHUNK = 50
RANK_CHUNK = 50


def _fail(r, what: str) -> None:
    """Raise ValueError with Jira's error fields for 400/404, else raise_for_status."""
    if r.status_code in (400, 404, 409):
        try:
            d = r.json()
        except ValueError:
            d = {}
        raise ValueError(f"{what} failed (HTTP {r.status_code}): "
                         f"errors={d.get('errors', {})} messages={d.get('errorMessages', [])}")
    r.raise_for_status()
    raise ValueError(f"{what}: unexpected HTTP {r.status_code}")


# ---------------------------------------------------------------- create

def create_issue_raw(client: JiraClient, fields: dict[str, Any],
                     update: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """POST /rest/api/3/issue with a ready REST v3 fields dict. Returns {key, id}."""
    body: dict[str, Any] = {"fields": fields}
    if update:
        body["update"] = update
    r = retry.request(client, "POST", "/rest/api/3/issue", json_data=body)
    if r.status_code != 201:
        _fail(r, "create issue")
    d = r.json()
    return {"key": d["key"], "id": d["id"]}


def bulk_create(client: JiraClient, field_dicts: list[dict[str, Any]],
                chunk: int = BULK_CHUNK) -> dict[str, list[dict[str, Any]]]:
    """
    Create many issues, `chunk` (<=50) per call. Partial success is normal: returns
    {"created": [{index, key, id}], "errors": [{index, status, errors, error_messages}]}
    where index is the position in field_dicts. Subtasks need their parent created first.
    """
    chunk = max(1, min(chunk, BULK_CHUNK))
    created: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    for base in range(0, len(field_dicts), chunk):
        part = field_dicts[base:base + chunk]
        r = retry.request(client, "POST", "/rest/api/3/issue/bulk",
                          json_data={"issueUpdates": [{"fields": f} for f in part]})
        if r.status_code not in (200, 201, 400):
            _fail(r, "bulk create")
        d = r.json()
        if r.status_code == 400 and not d.get("errors"):
            _fail(r, "bulk create")
        failed: dict[int, dict[str, Any]] = {}
        for e in d.get("errors", []) or []:
            n = e.get("failedElementNumber")
            if n is None:
                raise ValueError(f"bulk create: error without failedElementNumber (status {e.get('status')})")
            ee = e.get("elementErrors") or {}
            failed[int(n)] = {"index": base + int(n), "status": e.get("status"),
                              "errors": ee.get("errors", {}), "error_messages": ee.get("errorMessages", [])}
        ok_idx = [i for i in range(len(part)) if i not in failed]
        issues = d.get("issues", []) or []
        if len(issues) != len(ok_idx):
            raise ValueError(f"bulk create: {len(issues)} issues returned for {len(ok_idx)} successful elements")
        for i, iss in zip(ok_idx, issues):
            created.append({"index": base + i, "key": iss["key"], "id": iss["id"]})
        errors.extend(failed[k] for k in sorted(failed))
    return {"created": created, "errors": errors}


# ---------------------------------------------------------------- links

# How POST /rest/api/3/issueLink maps outwardIssue/inwardIssue onto the link.
# None = not yet observed; link() calibrates it on the first asymmetric link by read-back.
# False: payload outwardIssue = the issue that reads with the outward phrase.
# True:  payload inwardIssue  = that issue (Jira's "source").
_payload_swapped: Optional[bool] = None
DEFAULT_SWAPPED = True


def get_links(client: JiraClient, issue_key: str) -> list[dict[str, Any]]:
    """Links of an issue from its own side: link_id, type, direction, phrase, issue."""
    r = retry.request(client, "GET", f"/rest/api/3/issue/{issue_key}", params={"fields": "issuelinks"})
    if r.status_code != 200:
        _fail(r, f"issue {issue_key}")
    out = []
    for l in r.json().get("fields", {}).get("issuelinks", []) or []:
        t = l["type"]
        if "outwardIssue" in l:
            out.append({"link_id": l["id"], "type": t["name"], "direction": "outward",
                        "phrase": t.get("outward"), "issue": l["outwardIssue"]["key"],
                        "symmetric": t.get("outward") == t.get("inward")})
        if "inwardIssue" in l:
            out.append({"link_id": l["id"], "type": t["name"], "direction": "inward",
                        "phrase": t.get("inward"), "issue": l["inwardIssue"]["key"],
                        "symmetric": t.get("outward") == t.get("inward")})
    return out


def _match(links: list[dict[str, Any]], link_type: str, other: str, direction: Optional[str]):
    for l in links:
        if l["type"].lower() == link_type.lower() and l["issue"] == other:
            if direction is None or l["symmetric"] or l["direction"] == direction:
                return l
    return None


def link(client: JiraClient, link_type: str, outward_key: str, inward_key: str) -> dict[str, Any]:
    """
    Idempotent link: outward_key <outward phrase> inward_key, e.g.
    link(c, "Blocks", "IT-1", "IT-2") -> IT-1 blocks IT-2. Depends-on (A depends on B)
    = link(c, "Blocks", B, A). Duplicate (A duplicates B) = link(c, "Duplicate", A, B).
    Returns {"created": bool, "link_id", "type", "outward", "inward"}.
    Reads back after create; a link that came out reversed is deleted (this call made it),
    the payload orientation is flipped for the rest of the run, and the link re-created.
    """
    global _payload_swapped
    existing = _match(get_links(client, outward_key), link_type, inward_key, "outward")
    if existing:
        return {"created": False, "link_id": existing["link_id"], "type": link_type,
                "outward": outward_key, "inward": inward_key}

    def _post(swapped: bool) -> None:
        a, b = (inward_key, outward_key) if swapped else (outward_key, inward_key)
        r = retry.request(client, "POST", "/rest/api/3/issueLink", json_data={
            "type": {"name": link_type}, "outwardIssue": {"key": a}, "inwardIssue": {"key": b}})
        if r.status_code not in (200, 201):
            _fail(r, f"link {link_type} {outward_key} -> {inward_key}")

    swapped = DEFAULT_SWAPPED if _payload_swapped is None else _payload_swapped
    _post(swapped)
    after = get_links(client, outward_key)
    got = _match(after, link_type, inward_key, "outward")
    if got:
        if not got["symmetric"]:
            _payload_swapped = swapped
        return {"created": True, "link_id": got["link_id"], "type": link_type,
                "outward": outward_key, "inward": inward_key}
    rev = _match(after, link_type, inward_key, "inward")
    if rev is None:
        raise ValueError(f"link {link_type} {outward_key} -> {inward_key}: not found on read-back")
    if _payload_swapped is not None:
        raise ValueError(f"link {link_type} {outward_key} -> {inward_key}: came out reversed although "
                         f"orientation was already calibrated (link {rev['link_id']} left in place)")
    r = retry.request(client, "DELETE", f"/rest/api/3/issueLink/{rev['link_id']}")
    if r.status_code not in (200, 204):
        _fail(r, f"delete reversed link {rev['link_id']}")
    _payload_swapped = not swapped
    _post(_payload_swapped)
    got = _match(get_links(client, outward_key), link_type, inward_key, "outward")
    if not got:
        raise ValueError(f"link {link_type} {outward_key} -> {inward_key}: not found after re-create")
    return {"created": True, "link_id": got["link_id"], "type": link_type,
            "outward": outward_key, "inward": inward_key}


# ---------------------------------------------------------------- rank

def set_rank(client: JiraClient, issue_keys: list[str], rank_before: Optional[str] = None,
             rank_after: Optional[str] = None, rank_field_id: Optional[int] = None) -> dict[str, Any]:
    """
    Rank issue_keys, in the given order, before or after an anchor issue (exactly one).
    Chunks of 50; with rank_after, each later chunk goes after the previous chunk's last key.
    To order N issues: set_rank(c, keys[1:], rank_after=keys[0]).
    Returns {"ranked": [keys], "errors": [{key, status, errors}]}  (HTTP 207 partials).
    """
    if (rank_before is None) == (rank_after is None):
        raise ValueError("set_rank: give exactly one of rank_before / rank_after")
    ranked: list[str] = []
    errors: list[dict[str, Any]] = []
    after = rank_after
    for base in range(0, len(issue_keys), RANK_CHUNK):
        part = issue_keys[base:base + RANK_CHUNK]
        body: dict[str, Any] = {"issues": part}
        if after is not None:
            body["rankAfterIssue"] = after
        else:
            body["rankBeforeIssue"] = rank_before
        if rank_field_id is not None:
            body["rankCustomFieldId"] = int(rank_field_id)
        r = retry.request(client, "PUT", "/rest/agile/1.0/issue/rank", json_data=body)
        if r.status_code == 204:
            ranked.extend(part)
        elif r.status_code == 207:
            bad = {}
            for e in r.json().get("entries", []):
                if e.get("status") not in (200, 204):
                    bad[e.get("issueKey")] = {"key": e.get("issueKey"), "status": e.get("status"),
                                              "errors": e.get("errors", [])}
            ranked.extend(k for k in part if k not in bad)
            errors.extend(bad.values())
        else:
            _fail(r, "set rank")
        if after is not None:
            # anchor the next chunk on the last key of this chunk that actually ranked (a 207 can leave
            # failed keys at their old position); none ranked -> keep the previous anchor
            done = [k for k in part if k in set(ranked)]
            if done:
                after = done[-1]
    return {"ranked": ranked, "errors": errors}


# ---------------------------------------------------------------- issue properties

def get_property(client: JiraClient, issue_key: str, prop: str) -> Any:
    """Value of an issue property, or None when it is not set."""
    r = retry.request(client, "GET", f"/rest/api/3/issue/{issue_key}/properties/{prop}")
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        _fail(r, f"get property {prop} on {issue_key}")
    return r.json().get("value")


def set_property(client: JiraClient, issue_key: str, prop: str, value: Any) -> None:
    """Create or replace an issue property (JSON value)."""
    r = retry.request(client, "PUT", f"/rest/api/3/issue/{issue_key}/properties/{prop}", json_data=value)
    if r.status_code not in (200, 201, 204):
        _fail(r, f"set property {prop} on {issue_key}")


# ---------------------------------------------------------------- transitions

def list_transitions(client: JiraClient, issue_key: str) -> list[dict[str, Any]]:
    """Available transitions: id, name, to_status, to_status_id, has_screen."""
    r = retry.request(client, "GET", f"/rest/api/3/issue/{issue_key}/transitions")
    if r.status_code != 200:
        _fail(r, f"transitions of {issue_key}")
    return [{"id": t["id"], "name": t["name"], "to_status": (t.get("to") or {}).get("name"),
             "to_status_id": (t.get("to") or {}).get("id"), "has_screen": t.get("hasScreen", False)}
            for t in r.json().get("transitions", [])]


def transition_raw(client: JiraClient, issue_key: str, transition_id: str,
                   fields: Optional[dict[str, Any]] = None,
                   update: Optional[dict[str, Any]] = None) -> None:
    """Run a transition by id, with optional screen fields (REST v3 shapes)."""
    body: dict[str, Any] = {"transition": {"id": str(transition_id)}}
    if fields:
        body["fields"] = fields
    if update:
        body["update"] = update
    r = retry.request(client, "POST", f"/rest/api/3/issue/{issue_key}/transitions", json_data=body)
    if r.status_code not in (200, 204):
        _fail(r, f"transition {transition_id} on {issue_key}")
