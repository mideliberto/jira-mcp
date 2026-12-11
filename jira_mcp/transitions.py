"""
transition_issue with a resolution (handoff 2026-12-11_0815).

Jira's REST transition does not enforce a transition screen's required Resolution: an issue moved to Done through the
API without one ends Done with an EMPTY resolution (counts as Unresolved; Won't Do / Duplicate impossible). Here:
- resolution="Won't Do" / "Duplicate" / an id: matched (any case) against the values the transition's screen offers;
  refused with the valid list if not offered, or if the transition has no Resolution on its screen;
- no resolution given, the transition goes to a Done-category status and its screen offers Resolution: "Done" is set
  (the first value named Done when the site has duplicates), so the API no longer leaves it empty;
- an issue already in Done can take its Done transition again (the workflows here offer it), which sets or corrects
  the resolution without bouncing the issue through other statuses. Jira sets the resolved date to now.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

from typing import Any, Optional

from jira_mcp.jira_client import JiraClient


def _pick(allowed: list[dict[str, Any]], given: str) -> dict[str, Any]:
    g = str(given).strip()
    hit = [a for a in allowed if str(a.get("id")) == g] or \
          [a for a in allowed if str(a.get("name", "")).casefold() == g.casefold()]
    return hit[0] if hit else {}


def _transition(client: JiraClient, issue_key: str, transition_name: str,
                resolution: Optional[str] = None) -> dict[str, Any]:
    key = issue_key.strip().upper()
    r = client._request("GET", f"/rest/api/3/issue/{key}/transitions", params={"expand": "transitions.fields"})
    if r.status_code == 404:
        raise ValueError(f"Issue not found: {key}")
    r.raise_for_status()
    ts = r.json().get("transitions", [])
    if not ts:
        raise ValueError(f"No transitions available for {key}")
    m = [t for t in ts if t["name"].casefold() == transition_name.strip().casefold()]
    if not m:
        raise ValueError(f"Transition '{transition_name}' not available for {key}. "
                         f"Available: {', '.join(t['name'] for t in ts)}")
    if len(m) > 1:
        raise ValueError(f"Multiple transitions match '{transition_name}': {', '.join(t['name'] for t in m)}")
    t = m[0]
    res_field = (t.get("fields") or {}).get("resolution")
    allowed = (res_field or {}).get("allowedValues") or []
    to_done = ((t.get("to") or {}).get("statusCategory") or {}).get("key") == "done"
    chosen, defaulted = None, False
    if resolution is not None:
        if not res_field:
            raise ValueError(f"transition '{t['name']}' on {key} has no Resolution on its screen; resolution can't be "
                             "set with it")
        chosen = _pick(allowed, resolution)
        if not chosen:
            raise ValueError(f"resolution {resolution!r} not offered by '{t['name']}' on {key}; valid: "
                             f"{sorted({a.get('name') for a in allowed})}")
    elif res_field and to_done:
        chosen, defaulted = _pick(allowed, "Done"), True
    body: dict[str, Any] = {"transition": {"id": t["id"]}}
    if chosen:
        body["fields"] = {"resolution": {"id": str(chosen["id"])}}
    p = client._request("POST", f"/rest/api/3/issue/{key}/transitions", json_data=body)
    if p.status_code == 400:
        raise ValueError(f"Transition failed: {p.json()}")
    p.raise_for_status()
    g = client._request("GET", f"/rest/api/3/issue/{key}", params={"fields": "status,resolution,updated"})
    g.raise_for_status()
    f = g.json().get("fields") or {}
    out = {"key": key, "new_status": (f.get("status") or {}).get("name"), "transitioned": f.get("updated"),
           "resolution": (f.get("resolution") or {}).get("name")}
    if chosen:
        out["resolution_id"] = str(chosen["id"])
        if defaulted:
            out["resolution_defaulted"] = True
        if (f.get("resolution") or {}).get("id") != str(chosen["id"]):
            out["warning"] = f"resolution reads back {out['resolution']!r}, asked {chosen.get('name')!r}"
    return out
