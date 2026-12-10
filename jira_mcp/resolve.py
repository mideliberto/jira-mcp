"""
Value resolution for create_issue / update_issue, every site (DEV-0054).

The caller passes plain values; this module checks them against what the project
actually accepts (createmeta / editmeta) and refuses BEFORE Jira is called, naming
the allowed values, so a vault's first try works or its second try is right.

- issue type, priority, select / multi-select / radio / checkbox options:
  case-insensitive; unique prefix ("mdrn" -> "MDRN (internal)"); priority aliases
  (high <-> P2, medium <-> P3, low <-> P4, highest <-> P1, urgent/critical -> top)
- fields={"Client": "MCF"}: names (or ids) resolved on the project's screen,
  values encoded by type (cma_fields.encode_value)
- parent: one key for epics, tasks and sub-tasks, checked against hierarchy levels
- JIRA_DEFAULTS env per registration: {"fields": {...}, "projects": {"KEY": {...}}}
- Jira 400s come back with the failing fields' allowed values
- describe_create tool: what a project / issue type accepts

Lives in its own module per the repo pattern (new capability = new file).
"""

import json
import os
import re
import time
from typing import Any, Callable, Optional

from jira_mcp import retry
from jira_mcp.cma_fields import encode_value
from jira_mcp.jira_client import JiraClient, JiraFieldError

TTL_S = 600.0

# Arguments that have their own create_issue / update_issue parameter.
RESERVED = {"project": "project", "issuetype": "issue_type", "issue type": "issue_type", "summary": "summary",
            "description": "description", "priority": "priority", "parent": "parent"}

_PAIRS = {"highest": "p1", "high": "p2", "medium": "p3", "low": "p4"}
_ALIASES = {**_PAIRS, **{v: k for k, v in _PAIRS.items()}}
_TOP = {"urgent", "critical", "blocker", "highest", "top"}
_BOTTOM = {"lowest", "trivial"}

# system schema type -> cma_fields.encode_value type
_SYSTEM_TYPES = {"string": "textfield", "number": "float", "date": "datepicker", "datetime": "datetime",
                 "user": "userpicker"}


# --- metadata (cached per client) -----------------------------------------

def _cached(client: JiraClient, key: str, loader: Callable[[], Any]) -> Any:
    cache = client.__dict__.setdefault("_meta_cache", {})
    hit = cache.get(key)
    if hit and time.monotonic() - hit[0] < TTL_S:
        return hit[1]
    value = loader()
    cache[key] = (time.monotonic(), value)
    return value


def invalidate(client: JiraClient) -> None:
    client.__dict__.pop("_meta_cache", None)


def _get(client: JiraClient, endpoint: str, params: Optional[dict[str, Any]] = None) -> Any:
    r = retry.request(client, "GET", endpoint, params=params)
    if r.status_code == 404:
        raise ValueError(f"not_found: {endpoint}")
    r.raise_for_status()
    return r.json()


def _paged(client: JiraClient, endpoint: str, *keys: str) -> list[dict[str, Any]]:
    out, start = [], 0
    while True:
        d = _get(client, endpoint, {"startAt": start, "maxResults": 50})
        page = next((d[k] for k in keys if k in d), [])
        out.extend(page)
        start += len(page)
        if not page or start >= d.get("total", start):
            return out


def issue_types(client: JiraClient, project: str) -> list[dict[str, Any]]:
    """[{id, name, level, subtask}] creatable in the project."""
    def load():
        raw = _paged(client, f"/rest/api/3/issue/createmeta/{project}/issuetypes", "issueTypes", "values")
        return [{"id": t["id"], "name": t["name"], "level": t.get("hierarchyLevel"),
                 "subtask": t.get("subtask", False)} for t in raw]
    return _cached(client, f"types:{project}", load)


def _norm(fd: dict[str, Any], fid: Optional[str] = None) -> dict[str, Any]:
    schema = fd.get("schema") or {}
    custom = schema.get("custom") or ""
    return {"id": fid or fd.get("fieldId") or fd.get("key"), "name": fd.get("name", ""),
            "required": fd.get("required", False), "schema": schema,
            "custom_type": custom.rsplit(":", 1)[-1] if custom else "",
            "allowed": fd.get("allowedValues"), "has_default": fd.get("hasDefaultValue", False)}


def create_fields(client: JiraClient, project: str, type_id: str) -> list[dict[str, Any]]:
    """Fields on the create screen for project + issue type id."""
    return _cached(client, f"create:{project}:{type_id}", lambda: [
        _norm(fd) for fd in _paged(client, f"/rest/api/3/issue/createmeta/{project}/issuetypes/{type_id}",
                                   "fields", "values")])


def edit_fields(client: JiraClient, issue_key: str) -> list[dict[str, Any]]:
    """Fields on the edit screen of an issue."""
    return _cached(client, f"edit:{issue_key}", lambda: [
        _norm(fd, fid) for fid, fd in (_get(client, f"/rest/api/3/issue/{issue_key}/editmeta").get("fields") or {}).items()])


def issue_info(client: JiraClient, issue_key: str) -> dict[str, Any]:
    d = _get(client, f"/rest/api/3/issue/{issue_key}", {"fields": "issuetype,project"})
    f = d.get("fields") or {}
    t = f.get("issuetype") or {}
    return {"key": d.get("key", issue_key), "project": (f.get("project") or {}).get("key"),
            "type": t.get("name"), "level": t.get("hierarchyLevel")}


# --- matching ---------------------------------------------------------------

def _label(v: dict[str, Any]) -> Optional[str]:
    return v.get("value") if v.get("value") is not None else v.get("name")


def match_issue_type(types: list[dict[str, Any]], given: str, project: str) -> dict[str, Any]:
    g = given.strip().lower()
    hits = [t for t in types if t["name"].lower() == g]
    if not hits and g:
        hits = [t for t in types if t["name"].lower().startswith(g)]
    if len(hits) == 1:
        return hits[0]
    raise ValueError(f"invalid_value: issue type {given!r} for {project}; allowed: {[t['name'] for t in types]}")


def match_allowed(f: dict[str, Any], given: Any, where: str) -> dict[str, Any]:
    """One allowed value of field f for a plain value: exact (any case), priority alias, unique prefix."""
    if isinstance(given, dict):
        return given
    allowed = [a for a in (f["allowed"] or []) if _label(a) is not None]
    labels = [_label(a) for a in allowed]
    g = str(given).strip()
    gl = g.lower()
    for a, lab in zip(allowed, labels):
        if lab.lower() == gl:
            return a
    if f["id"] == "priority" and allowed:
        if gl in _TOP:
            return allowed[0]
        if gl in _BOTTOM:
            return allowed[-1]
        for a, lab in zip(allowed, labels):
            if gl in _ALIASES and lab.lower() == _ALIASES[gl]:
                return a
    prefix = [a for a, lab in zip(allowed, labels) if gl and lab.lower().startswith(gl)]
    if len(prefix) == 1:
        return prefix[0]
    raise ValueError(f"invalid_value: {f['name']} {g!r} for {where}; allowed: {labels}")


def find_field(fields: list[dict[str, Any]], name_or_id: str, where: str) -> Optional[dict[str, Any]]:
    """Field on the screen by id or name (any case). None = not on the screen. Ambiguous name raises."""
    for f in fields:
        if f["id"] == name_or_id:
            return f
    n = name_or_id.strip().lower()
    hits = [f for f in fields if f["name"].lower() == n]
    if len(hits) > 1:
        raise ValueError(f"ambiguous_field: {name_or_id!r} matches {[h['id'] for h in hits]} on {where}; pass the id")
    return hits[0] if hits else None


def resolve_priority(fields: list[dict[str, Any]], given: str, where: str) -> str:
    f = find_field(fields, "priority", where)
    if f is None:
        raise ValueError(f"unknown_field: priority is not on the {where} screen (leave priority unset)")
    return _label(match_allowed(f, given, where))


# --- encoding ---------------------------------------------------------------

_DURATION_RE = re.compile(r"^\s*(\d+(\.\d+)?\s*[wdhm]\s*)+$", re.IGNORECASE)
TT_KEYS = ("originalEstimate", "remainingEstimate")


def encode_timetracking(value: Any, where: str) -> dict[str, Optional[str]]:
    """Time tracking value -> {originalEstimate / remainingEstimate: Jira duration, or None = clear}.
    "3h" = {"originalEstimate": "3h"}; None or "" (whole value or per key) = clear."""
    if value is None or value == "":
        return {"originalEstimate": None}
    if isinstance(value, str):
        value = {"originalEstimate": value}
    if not isinstance(value, dict) or not value:
        raise ValueError(f"invalid_value: Time tracking {value!r} for {where}; give \"3h\" or "
                         f"{{\"originalEstimate\": \"3h\", \"remainingEstimate\": \"2h\"}} (\"\" or null clears)")
    bad = [k for k in value if k not in TT_KEYS]
    if bad:
        raise ValueError(f"invalid_value: Time tracking keys {bad} for {where}; allowed: {list(TT_KEYS)}")
    out: dict[str, Optional[str]] = {}
    for k, v in value.items():
        if v is None or (isinstance(v, str) and not v.strip()):
            out[k] = None
        elif isinstance(v, str) and _DURATION_RE.match(v):
            out[k] = " ".join(v.split())
        else:
            raise ValueError(f"invalid_value: Time tracking {k} {v!r} for {where}; a Jira duration with units "
                             f"w/d/h/m, e.g. \"3h\", \"1d 4h\", \"30m\" (a bare number is refused: its unit is a "
                             f"site setting)")
    return out


def _encode(client: JiraClient, f: dict[str, Any], value: Any, where: str) -> Any:
    schema = f["schema"]
    if schema.get("type") == "timetracking":
        return encode_timetracking(value, where)
    if value is None:
        return None
    if f["allowed"]:
        if schema.get("type") == "array":
            vals = [value] if isinstance(value, (str, dict)) else list(value)
            return [_ref(match_allowed(f, v, where)) for v in vals]
        return _ref(match_allowed(f, value, where))
    ct = f["custom_type"]
    if not ct:
        if f["id"] in ("description", "environment"):
            ct = "textarea"
        elif schema.get("type") == "array" and schema.get("items") == "string":
            ct = "labels"
        else:
            ct = _SYSTEM_TYPES.get(schema.get("type"), "")
    return encode_value(client, {"id": f["id"], "name": f["name"], "custom_type": ct}, value)[1]


def _ref(a: dict[str, Any]) -> dict[str, Any]:
    """Reference an allowed value by id (valid for options, priorities, components, versions)."""
    if a.get("id"):
        return {"id": str(a["id"])}
    return {"value": a["value"]} if a.get("value") is not None else {"name": a.get("name")}


def encode_fresh(client: JiraClient, load: Callable[[], list[dict[str, Any]]], values: dict[str, Any],
                 where: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """encode_fields against load() (a cached screen); on unknown_field / invalid_value, drop the cache and try once
    more with a fresh screen, so a field or option added since (by a tool, the UI or another session) is seen at once
    (LG-0757). Returns (screen, encoded)."""
    screen = load()
    try:
        return screen, encode_fields(client, screen, values, where)
    except ValueError as e:
        msg = str(e)
        if not (msg.startswith("unknown_field") or (msg.startswith("invalid_value") and "Time tracking" not in msg)):
            raise   # format errors (time tracking, reserved names, parent) are not a stale screen
    invalidate(client)
    screen = load()
    return screen, encode_fields(client, screen, values, where)


def encode_fields(client: JiraClient, fields: list[dict[str, Any]], values: dict[str, Any],
                  where: str) -> dict[str, Any]:
    """{field name or id: plain value} -> {field id: REST value}. Unknown / reserved names refused."""
    out: dict[str, Any] = {}
    for name, value in (values or {}).items():
        arg = RESERVED.get(name.strip().lower())
        if arg:
            raise ValueError(f"reserved_field: set {name!r} with the {arg} argument, not fields=")
        f = find_field(fields, name, where)
        if f is None:
            names = sorted(x["name"] for x in fields if x["id"] not in ("project", "issuetype"))
            raise ValueError(f"unknown_field: {name!r} is not on the {where} screen; fields: {names}")
        out[f["id"]] = _encode(client, f, value, where)
    return out


# --- parent -----------------------------------------------------------------

def pick_parent(parent: Optional[str], parent_key: Optional[str], epic_link: Optional[str]) -> Optional[str]:
    given = {v.strip() for v in (parent, parent_key, epic_link) if v and v.strip()}
    if len(given) > 1:
        raise ValueError(f"parent, parent_key and epic_link name different issues: {sorted(given)}; pass one parent")
    return given.pop() if given else None


def check_parent(client: JiraClient, types: list[dict[str, Any]], level: Optional[int], type_name: str,
                 parent: Optional[str], where: str) -> None:
    """Sub-task needs a parent; a parent must sit one hierarchy level above. Unknown levels are not checked."""
    if level is None:
        return
    if parent is None:
        if level < 0:
            raise ValueError(f"missing_parent: a {type_name} needs parent=<issue key> ({where})")
        return
    want = level + 1
    p = issue_info(client, parent)
    if p["level"] is not None and p["level"] != want:
        fits = [t["name"] for t in types if t["level"] == want]
        raise ValueError(f"invalid_parent: a {type_name} goes under a level-{want} issue "
                         f"({', '.join(fits) or 'none in this project'}); {parent} is a {p['type']} "
                         f"(level {p['level']}) [{where}]")


# --- per-registration defaults ----------------------------------------------

def load_defaults() -> dict[str, Any]:
    raw = os.environ.get("JIRA_DEFAULTS", "").strip()
    if not raw:
        return {"fields": {}, "projects": {}}
    try:
        d = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"JIRA_DEFAULTS is not valid JSON: {e}") from e
    if not isinstance(d, dict) or set(d) - {"fields", "projects"}:
        raise ValueError('JIRA_DEFAULTS must be {"fields": {name: value}, "projects": {"KEY": {name: value}}}')
    return {"fields": d.get("fields") or {}, "projects": d.get("projects") or {}}


def defaults_for(project: str) -> dict[str, Any]:
    d = load_defaults()
    return {**d["fields"], **(d["projects"].get(project) or {})}


def apply_defaults(client: JiraClient, fields: list[dict[str, Any]], project: str, already: dict[str, Any],
                   where: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Defaults for fields on this screen the caller did not set -> ({id: REST value}, {name: plain value})."""
    enc, applied = {}, {}
    for name, value in defaults_for(project).items():
        f = find_field(fields, name, where)
        if f is None or f["id"] in already:
            continue
        enc[f["id"]] = _encode(client, f, value, where)
        applied[f["name"]] = value
    return enc, applied


# --- errors -----------------------------------------------------------------

def explain(err: JiraFieldError, fields: Optional[list[dict[str, Any]]]) -> str:
    """Jira's 400 text plus allowed values for each failing field."""
    extra = []
    for fid in (err.errors or {}):
        f = next((x for x in fields or [] if x["id"] == fid), None)
        if f is None:
            if fields:
                extra.append(f"{fid} is not on this screen")
        elif f["allowed"]:
            extra.append(f"{f['name']} allowed: {[_label(a) for a in f['allowed']][:50]}")
    return str(err) + (" | " + "; ".join(extra) if extra else "")


# --- describe_create tool -----------------------------------------------------

def describe(client: JiraClient, project: str, issue_type: Optional[str] = None) -> dict[str, Any]:
    types = issue_types(client, project)
    out: dict[str, Any] = {"project": project,
                           "issue_types": [{"name": t["name"], "level": t["level"]} for t in types],
                           "defaults": defaults_for(project)}
    if not issue_type:
        return out
    t = match_issue_type(types, issue_type, project)
    fields = create_fields(client, project, t["id"])
    out["issue_type"] = t["name"]
    out["parent"] = "required" if (t["level"] or 0) < 0 else "optional"
    out["parent_types"] = [x["name"] for x in types if t["level"] is not None and x["level"] == t["level"] + 1]
    out["fields"] = [{"name": f["name"], "id": f["id"], "required": f["required"],
                      "type": f["custom_type"] or f["schema"].get("type"),
                      **({"allowed": [_label(a) for a in f["allowed"]][:100]} if f["allowed"] else {})}
                     for f in fields if f["id"] not in ("project", "issuetype")]
    pri = find_field(fields, "priority", project)
    out["priorities"] = [_label(a) for a in (pri["allowed"] or [])] if pri else []
    return out


def register(mcp: Any, get_client) -> None:
    @mcp.tool()
    def describe_create(project: str, issue_type: Optional[str] = None) -> dict[str, Any]:
        """
        What a project accepts, before create_issue. Without issue_type: its issue types (with
        hierarchy level: 1 epic, 0 standard, -1 sub-task) and this server's JIRA_DEFAULTS for the
        project. With issue_type: every field on the create screen (name, id, required, type,
        allowed values), the priority list, and which issue types can be the parent.
        """
        return describe(get_client(), project, issue_type)
