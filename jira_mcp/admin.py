"""
Site admin tools (handoff 2026-12-09_1313 items 1-7): select options, saved filters, screens.

list_field_options, add_field_option, set_field_option, order_field_options,
update_filter, delete_filter, list_screens, add_field_to_screen.

Every write previews by default and applies only with confirm=True (delete_filter: confirm_delete=True).
No option delete (history must stay readable): disable instead. Billing is never alpha-sorted (its order follows
meaning); it takes only an explicit order. Writes need Jira administrator rights.

Lives in its own module per ~/dev/_claude/rules/mcp-source.md (new capability = new file).
"""

from typing import Any, Optional, Union

from jira_mcp import resolve
from jira_mcp.jira_client import JiraClient
from jira_mcp.jql import validate_jql

NO_ALPHA = {"billing"}   # field names (casefold) whose option order follows meaning, never A-Z


def _check(response, what: str) -> None:
    if response.status_code == 404:
        raise ValueError(f"{what}: not found")
    if response.status_code in (400, 403):
        try:
            body = response.json()
        except ValueError:
            body = response.text
        raise ValueError(f"{what} failed ({response.status_code}): {body}")
    response.raise_for_status()


def _paged(client: JiraClient, path: str, params: Optional[dict[str, Any]] = None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while True:
        r = client._request("GET", path, params=dict(params or {}, startAt=len(out), maxResults=100))
        _check(r, path)
        d = r.json()
        vals = d.get("values", [])
        out += vals
        if d.get("isLast", True) or not vals:
            return out


def _preview(**kw: Any) -> dict[str, Any]:
    return dict(kw, result="preview", note="preview only; call again with confirm=True to apply")


# ---------------- select options

def _field(client: JiraClient, field: str) -> tuple[str, str]:
    """(id, name) of a custom field given by id or name."""
    fid, name = _any_field(client, field)
    if not fid.startswith("customfield_"):
        raise ValueError(f"{field} ({fid}) is not a custom field")
    return fid, name


def _any_field(client: JiraClient, field: str) -> tuple[str, str]:
    """(id, name) of any field given by id or name (any case); refetches the field list once if not found."""
    for refresh in (False, True):
        fl = client._all_fields(refresh)
        hit = [f for f in fl if f.get("id") == field] or \
              [f for f in fl if str(f.get("name", "")).casefold() == field.strip().casefold()]
        if len(hit) > 1:
            raise ValueError(f"field name '{field}' is ambiguous: {', '.join(sorted(f['id'] for f in hit))}; pass the id")
        if hit:
            return hit[0]["id"], hit[0].get("name", hit[0]["id"])
    # GET /field lags behind a just-created field (seen 2026-12-09, cf 10144); /field/search has it at once
    r = client._request("GET", "/rest/api/3/field/search", params={"query": field.strip()} if not field.startswith("customfield_")
                        else {"id": field})
    if r.status_code == 200:
        hit = [f for f in r.json().get("values") or []
               if f.get("id") == field or str(f.get("name", "")).casefold() == field.strip().casefold()]
        if len(hit) == 1:
            return hit[0]["id"], hit[0].get("name", hit[0]["id"])
    raise ValueError(f"unknown field '{field}': pass a field id or its exact name (list_fields)")


def _contexts(client: JiraClient, fid: str) -> list[dict[str, Any]]:
    return _paged(client, f"/rest/api/3/field/{fid}/context")


def _context(client: JiraClient, fid: str, context: Optional[str]) -> dict[str, Any]:
    ctxs = _contexts(client, fid)
    if context is not None:
        hit = [c for c in ctxs if str(c["id"]) == str(context) or c.get("name", "").casefold() == str(context).casefold()]
        if len(hit) != 1:
            raise ValueError(f"context '{context}' not found; contexts: " + ", ".join(f"{c['id']} {c.get('name')}" for c in ctxs))
        return hit[0]
    if len(ctxs) != 1:
        raise ValueError(f"{fid} has {len(ctxs)} contexts; pass context= one of: "
                         + ", ".join(f"{c['id']} {c.get('name')}" for c in ctxs))
    return ctxs[0]


def _options(client: JiraClient, fid: str, cid: str) -> list[dict[str, Any]]:
    return [{"id": o["id"], "value": o["value"], "disabled": o.get("disabled", False)}
            for o in _paged(client, f"/rest/api/3/field/{fid}/context/{cid}/option")]


def _alpha(values: list[str], pin_last: Optional[list[str]]) -> list[str]:
    pins = [p for p in (pin_last or []) if p in values]
    return sorted([v for v in values if v not in pins], key=str.casefold) + pins


def _move(client: JiraClient, fid: str, cid: str, ids: list[str], **where: Any) -> None:
    r = client._request("PUT", f"/rest/api/3/field/{fid}/context/{cid}/option/move",
                        json_data=dict({"customFieldOptionIds": ids}, **where))
    if r.status_code not in (200, 204, 303):
        _check(r, "move options")


def _list_field_options(client: JiraClient, field: str) -> dict[str, Any]:
    fid, name = _field(client, field)
    return {"field": name, "field_id": fid, "contexts": [
        {"id": c["id"], "name": c.get("name"), "global": c.get("isGlobalContext"),
         "options": [dict(o, order=i) for i, o in enumerate(_options(client, fid, c["id"]))]}
        for c in _contexts(client, fid)]}


def _add_field_option(client: JiraClient, field: str, value: str, context: Optional[str], position: Optional[str],
                      pin_last: Optional[list[str]], confirm: bool) -> dict[str, Any]:
    value = (value or "").strip()
    if not value:
        raise ValueError("value is empty")
    fid, name = _field(client, field)
    ctx = _context(client, fid, context)
    opts = _options(client, fid, ctx["id"])
    dup = [o for o in opts if o["value"].casefold() == value.casefold()]
    if dup:
        raise ValueError(f"{name} already has '{dup[0]['value']}' (option {dup[0]['id']}"
                         + (", disabled: enable it with set_field_option" if dup[0]["disabled"] else "") + ")")
    values = [o["value"] for o in opts]
    if position in (None, "last"):
        after, new_order = (values[-1] if values else None), values + [value]
    elif position == "alpha":
        if name.casefold() in NO_ALPHA:
            raise ValueError(f"{name} is never alpha-sorted: pass position=<option to follow> or 'last'")
        new_order = _alpha(values + [value], pin_last)
        if values != _alpha(values, pin_last):
            raise ValueError(f"{name} is not A-Z today (pin_last {pin_last or []}); run order_field_options first, "
                             "or pass position=<option to follow>")
        i = new_order.index(value)
        after = new_order[i - 1] if i else None
    else:
        hit = [v for v in values if v.casefold() == position.casefold()]
        if not hit:
            raise ValueError(f"position '{position}' is not an option of {name}; use an option value, 'last' or 'alpha'")
        after = hit[0]
        new_order = values[:values.index(after) + 1] + [value] + values[values.index(after) + 1:]
    out = {"field": name, "field_id": fid, "context": ctx["id"], "value": value, "after": after, "new_order": new_order}
    if not confirm:
        return _preview(**out)
    r = client._request("POST", f"/rest/api/3/field/{fid}/context/{ctx['id']}/option", json_data={"options": [{"value": value}]})
    _check(r, f"add option {value}")
    resolve.invalidate(client)  # LG-0757: allowed values are cached 10 min
    new_id = r.json()["options"][0]["id"]
    if position not in (None, "last"):
        if after is None:
            _move(client, fid, ctx["id"], [new_id], position="First")
        else:
            _move(client, fid, ctx["id"], [new_id], after=next(o["id"] for o in opts if o["value"] == after))
    return dict(out, result="added", option_id=new_id)


def _set_field_option(client: JiraClient, field: str, value: str, disabled: Optional[bool], new_value: Optional[str],
                      context: Optional[str], confirm: bool) -> dict[str, Any]:
    if disabled is None and new_value is None:
        raise ValueError("nothing to change: pass disabled=True/False and/or new_value")
    fid, name = _field(client, field)
    ctx = _context(client, fid, context)
    opts = _options(client, fid, ctx["id"])
    hit = [o for o in opts if o["value"].casefold() == value.casefold()]
    if not hit:
        raise ValueError(f"'{value}' is not an option of {name}: " + ", ".join(o["value"] for o in opts))
    o = hit[0]
    body: dict[str, Any] = {"id": o["id"], "value": o["value"], "disabled": o["disabled"]}
    if new_value is not None:
        nv = new_value.strip()
        if not nv:
            raise ValueError("new_value is empty")
        clash = [x for x in opts if x["id"] != o["id"] and x["value"].casefold() == nv.casefold()]
        if clash:
            raise ValueError(f"{name} already has '{clash[0]['value']}' (option {clash[0]['id']})")
        body["value"] = nv
    if disabled is not None:
        body["disabled"] = bool(disabled)
    out = {"field": name, "field_id": fid, "context": ctx["id"], "option_id": o["id"],
           "old": {"value": o["value"], "disabled": o["disabled"]}, "new": {"value": body["value"], "disabled": body["disabled"]}}
    if out["old"] == out["new"]:
        return dict(out, result="unchanged")
    if not confirm:
        return _preview(**out)
    r = client._request("PUT", f"/rest/api/3/field/{fid}/context/{ctx['id']}/option", json_data={"options": [body]})
    _check(r, f"update option {o['value']}")
    resolve.invalidate(client)  # LG-0757
    return dict(out, result="updated")


def _order_field_options(client: JiraClient, field: str, order: Optional[list[str]], sort: str,
                         pin_last: Optional[list[str]], context: Optional[str], confirm: bool) -> dict[str, Any]:
    fid, name = _field(client, field)
    ctx = _context(client, fid, context)
    opts = _options(client, fid, ctx["id"])
    values = [o["value"] for o in opts]
    if order is not None:
        by_cf = {v.casefold(): v for v in values}
        unknown = [v for v in order if v.casefold() not in by_cf]
        if unknown:
            raise ValueError(f"not options of {name}: {unknown}")
        head = [by_cf[v.casefold()] for v in order]
        if len(set(head)) != len(head):
            raise ValueError("order names an option twice")
        new = head + [v for v in values if v not in head]   # unnamed options keep their order, at the end
    elif sort == "alpha":
        if name.casefold() in NO_ALPHA:
            raise ValueError(f"{name} is never alpha-sorted (its order follows meaning): pass an explicit order")
        missing = [p for p in (pin_last or []) if p not in values]
        if missing:
            raise ValueError(f"pin_last values are not options of {name}: {missing}")
        new = _alpha(values, pin_last)
    else:
        raise ValueError("pass order=[...] or sort='alpha'")
    out = {"field": name, "field_id": fid, "context": ctx["id"], "old_order": values, "new_order": new}
    if new == values:
        return dict(out, result="unchanged")
    if not confirm:
        return _preview(**out)
    ids = {o["value"]: o["id"] for o in opts}
    _move(client, fid, ctx["id"], [ids[v] for v in new], position="First")
    after = [o["value"] for o in _options(client, fid, ctx["id"])]
    return dict(out, result="ordered" if after == new else "not_applied", read_back=after)


def _field_description(client: JiraClient, fid: str) -> str:
    r = client._request("GET", "/rest/api/3/field/search", params={"id": fid})
    _check(r, f"field {fid}")
    vals = r.json().get("values") or []
    if not vals:
        raise ValueError(f"field {fid}: not found")
    return vals[0].get("description") or ""


def _set_field_description(client: JiraClient, field: str, text: str, confirm: bool) -> dict[str, Any]:
    fid, name = _field(client, field)
    if text is None:
        raise ValueError("text is required ('' clears the description)")
    old = _field_description(client, fid)
    out = {"field": name, "field_id": fid, "old": old, "new": text}
    if old == text:
        return dict(out, result="unchanged")
    if not confirm:
        return _preview(**out)
    r = client._request("PUT", f"/rest/api/3/field/{fid}", json_data={"description": text})
    _check(r, f"update field {fid}")
    back = _field_description(client, fid)
    return dict(out, result="updated" if back == text else "not_applied", read_back=back)


# ---------------- filters

def _get_filter(client: JiraClient, filter_id: str) -> dict[str, Any]:
    r = client._request("GET", f"/rest/api/3/filter/{filter_id}", params={"expand": "jql,description"})
    _check(r, f"filter {filter_id}")
    d = r.json()
    return {"id": str(d["id"]), "name": d["name"], "jql": d.get("jql"), "description": d.get("description") or ""}


def _boards_on_filter(client: JiraClient, filter_id: str) -> list[dict[str, Any]]:
    r = client._request("GET", f"/rest/agile/1.0/board/filter/{filter_id}", params={"maxResults": 50})
    _check(r, f"boards on filter {filter_id}")
    return [{"id": b["id"], "name": b.get("name")} for b in r.json().get("values", [])]


def _update_filter(client: JiraClient, filter_id: str, jql: Optional[str], name: Optional[str],
                   description: Optional[str], confirm: bool) -> dict[str, Any]:
    if jql is None and name is None and description is None:
        raise ValueError("nothing to change: pass jql, name and/or description")
    cur = _get_filter(client, filter_id)
    if jql is not None:
        v = validate_jql(client, [jql])[0]
        if not v["valid"]:
            raise ValueError(f"invalid JQL, nothing changed: {v['errors']}")
    new = {"name": cur["name"] if name is None else name.strip(), "jql": cur["jql"] if jql is None else jql,
           "description": cur["description"] if description is None else description}
    if not new["name"]:
        raise ValueError("name is empty")
    old = {k: cur[k] for k in ("name", "jql", "description")}
    out = {"filter_id": cur["id"], "old": old, "new": new}
    if old == new:
        return dict(out, result="unchanged")
    if not confirm:
        return _preview(**out)
    r = client._request("PUT", f"/rest/api/3/filter/{cur['id']}", params={"expand": "jql,description"}, json_data=new)
    _check(r, f"update filter {cur['id']}")
    back = _get_filter(client, cur["id"])
    got = {k: back[k] for k in ("name", "jql", "description")}
    return dict(out, result="updated" if got == new else "not_applied", read_back=got)


def _delete_filter(client: JiraClient, filter_id: str, confirm_delete: bool) -> dict[str, Any]:
    cur = _get_filter(client, filter_id)
    boards = _boards_on_filter(client, cur["id"])
    out = dict(cur, boards=boards)
    if boards:
        raise ValueError(f"filter {cur['id']} '{cur['name']}' is used by board(s) "
                         + ", ".join(f"{b['id']} {b['name']}" for b in boards) + "; move or delete the board first")
    if not confirm_delete:
        return dict(out, result="preview", note="preview only; call again with confirm_delete=True to delete")
    r = client._request("DELETE", f"/rest/api/3/filter/{cur['id']}")
    _check(r, f"delete filter {cur['id']}")
    return dict(out, result="deleted")


# ---------------- screens

def _screen_fields(client: JiraClient, sid: Any) -> list[dict[str, Any]]:
    r = client._request("GET", f"/rest/api/3/screens/{sid}/tabs")
    _check(r, f"screen {sid} tabs")
    tabs = []
    for t in r.json():
        rf = client._request("GET", f"/rest/api/3/screens/{sid}/tabs/{t['id']}/fields")
        _check(rf, f"screen {sid} tab {t['id']} fields")
        tabs.append({"id": t["id"], "name": t["name"], "fields": [{"id": f["id"], "name": f.get("name")} for f in rf.json()]})
    return tabs


def _project_screens(client: JiraClient, project_key: str) -> dict[Any, dict[str, Any]]:
    """screen id -> {name, uses: ["<issue type id or default>: <create|edit|view|default>"]} for the project."""
    r = client._request("GET", f"/rest/api/3/project/{project_key}")
    _check(r, f"project {project_key}")
    p = r.json()
    types = {t["id"]: t["name"] for t in p.get("issueTypes", [])}
    itss = _paged(client, "/rest/api/3/issuetypescreenscheme/project", {"projectId": p["id"]})
    if not itss:
        raise ValueError(f"{project_key}: no issue type screen scheme (team-managed project?)")
    sid = itss[0]["issueTypeScreenScheme"]["id"]
    maps = _paged(client, "/rest/api/3/issuetypescreenscheme/mapping", {"issueTypeScreenSchemeId": sid})
    out: dict[Any, dict[str, Any]] = {}
    for m in maps:
        for ss in _paged(client, "/rest/api/3/screenscheme", {"id": m["screenSchemeId"]}):
            for op, scr in (ss.get("screens") or {}).items():
                t = types.get(m["issueTypeId"], m["issueTypeId"])
                out.setdefault(scr, {"uses": []})["uses"].append(f"{t}: {op}")
    return out


def _list_screens(client: JiraClient, project_key: Optional[str], name_contains: Optional[str],
                  with_fields: Optional[bool]) -> list[dict[str, Any]]:
    params = {"queryString": name_contains} if name_contains else None
    allscr = {s["id"]: s for s in _paged(client, "/rest/api/3/screens", params)}
    if project_key:
        used = _project_screens(client, project_key)
        rows = [{"id": k, "name": (allscr.get(k) or {}).get("name"), "uses": v["uses"]} for k, v in used.items()
                if not name_contains or k in allscr]
    else:
        rows = [{"id": s["id"], "name": s["name"]} for s in allscr.values()]
    if with_fields if with_fields is not None else bool(project_key or name_contains):
        for row in rows:
            row["tabs"] = _screen_fields(client, row["id"])
    return rows


def _screen(client: JiraClient, screen: Union[str, int]) -> dict[str, Any]:
    if str(screen).isdigit():
        hit = [s for s in _paged(client, "/rest/api/3/screens", {"id": str(screen)}) if str(s["id"]) == str(screen)]
    else:
        hit = [s for s in _paged(client, "/rest/api/3/screens", {"queryString": str(screen)})
               if s["name"].casefold() == str(screen).casefold()]
    if len(hit) != 1:
        raise ValueError(f"screen '{screen}' not found (exact name or id; list_screens to find it)")
    return hit[0]


def _add_field_to_screen(client: JiraClient, screen: Union[str, int], field: str, tab: Optional[str],
                         confirm: bool) -> dict[str, Any]:
    s = _screen(client, screen)
    fid, _ = _any_field(client, field)
    tabs = _screen_fields(client, s["id"])
    if not tabs:
        raise ValueError(f"screen {s['id']} has no tabs")
    there = [t["name"] for t in tabs if any(f["id"] == fid for f in t["fields"])]
    if there:
        raise ValueError(f"{field} ({fid}) is already on screen {s['id']} '{s['name']}' (tab {there[0]})")
    if tab is None:
        t = tabs[0]
    else:
        ts = [t for t in tabs if str(t["id"]) == str(tab) or t["name"].casefold() == str(tab).casefold()]
        if not ts:
            raise ValueError(f"tab '{tab}' not on screen {s['id']}: " + ", ".join(t["name"] for t in tabs))
        t = ts[0]
    out = {"screen_id": s["id"], "screen": s["name"], "tab_id": t["id"], "tab": t["name"], "field": field, "field_id": fid}
    if not confirm:
        return _preview(**out)
    r = client._request("POST", f"/rest/api/3/screens/{s['id']}/tabs/{t['id']}/fields", json_data={"fieldId": fid})
    _check(r, f"add {fid} to screen {s['id']}")
    resolve.invalidate(client)  # LG-0757: edit / create screens are cached 10 min
    return dict(out, result="added")


def register(mcp: Any, get_client) -> None:
    """Register the site admin tools with the FastMCP app."""

    @mcp.tool()
    def list_field_options(field: str) -> dict[str, Any]:
        """A select field's contexts and each context's options (id, value, disabled, order). field = name or id."""
        return _list_field_options(get_client(), field)

    @mcp.tool()
    def add_field_option(field: str, value: str, context: Optional[str] = None, position: Optional[str] = None,
                         pin_last: Optional[list[str]] = None, confirm: bool = False) -> dict[str, Any]:
        """
        Add an option to a select field. Preview by default; confirm=True applies.

        Refuses a duplicate (case-insensitive, disabled ones too: enable those with set_field_option).
        context: id or name; omitted = the only context (refused if there are several).
        position: None / "last" = at the end; "<option value>" = right after it; "alpha" = in its A-Z place,
        before the pin_last values (refused when the field is not A-Z today, and on Billing).
        """
        return _add_field_option(get_client(), field, value, context, position, pin_last, confirm)

    @mcp.tool()
    def set_field_option(field: str, value: str, disabled: Optional[bool] = None, new_value: Optional[str] = None,
                         context: Optional[str] = None, confirm: bool = False) -> dict[str, Any]:
        """
        Disable / enable and/or rename a select option. Preview by default; confirm=True applies.
        No delete: a disabled option stays readable on old issues.
        """
        return _set_field_option(get_client(), field, value, disabled, new_value, context, confirm)

    @mcp.tool()
    def order_field_options(field: str, order: Optional[list[str]] = None, sort: str = "alpha",
                            pin_last: Optional[list[str]] = None, context: Optional[str] = None,
                            confirm: bool = False) -> dict[str, Any]:
        """
        Reorder a select field's options. Preview (old vs new order) by default; confirm=True applies and reads back.

        order: explicit list of values first, the rest keep their order after them. Otherwise sort="alpha":
        A-Z (case-insensitive) with the pin_last values at the end in the order given. Billing takes only an
        explicit order.
        """
        return _order_field_options(get_client(), field, order, sort, pin_last, context, confirm)

    @mcp.tool()
    def set_field_description(field: str, text: str, confirm: bool = False) -> dict[str, Any]:
        """
        Set a custom field's description (field = name or id; '' clears). Preview (old vs new) by default;
        confirm=True applies and reads back. Filter descriptions: update_filter(description=).
        """
        return _set_field_description(get_client(), field, text, confirm)

    @mcp.tool()
    def update_filter(filter_id: str, jql: Optional[str] = None, name: Optional[str] = None,
                      description: Optional[str] = None, confirm: bool = False) -> dict[str, Any]:
        """
        Change a saved filter's JQL, name and/or description. JQL is validated first. Preview (old vs new) by
        default; confirm=True applies and reads back.
        """
        return _update_filter(get_client(), filter_id, jql, name, description, confirm)

    @mcp.tool()
    def delete_filter(filter_id: str, confirm_delete: bool = False) -> dict[str, Any]:
        """
        Delete a saved filter. Without confirm_delete=True: preview (name, JQL, boards). Refused while a board
        uses the filter. Destructive: confirm with the user first.
        """
        return _delete_filter(get_client(), filter_id, confirm_delete)

    @mcp.tool()
    def list_screens(project_key: Optional[str] = None, name_contains: Optional[str] = None,
                     with_fields: Optional[bool] = None) -> list[dict[str, Any]]:
        """
        Screens (id, name). project_key: only that project's screens, with which work type and operation
        (create / edit / view / default) uses each. Tabs and fields are included when project_key or
        name_contains is given (with_fields overrides).
        """
        return _list_screens(get_client(), project_key, name_contains, with_fields)

    @mcp.tool()
    def add_field_to_screen(screen: str, field: str, tab: Optional[str] = None, confirm: bool = False) -> dict[str, Any]:
        """
        Add a field (name or id) to a screen (exact name or id), on its first tab or the named tab. Refused if
        the field is already on the screen. Preview by default; confirm=True applies.
        """
        return _add_field_to_screen(get_client(), screen, field, tab, confirm)
