"""
CMA custom fields, resolved by NAME (spec §2.1 / §2.2)

The CMA site (your-site.atlassian.net) is configured by script, so its
customfield IDs are not hard-coded: FieldResolver reads GET /rest/api/3/field once,
maps friendly keys (vault_id, waiting_on, ...) to the field with that exact name,
and encodes / decodes values by the field's custom type.

Scoped to the CMA host only (is_cma). SITE-A keeps field_mappings.py unchanged.

Lives in its own module per the repo pattern (new capability = new file).
"""

import datetime
import re
import time
from typing import Any, Optional
from urllib.parse import urlparse

from jira_mcp import retry
from jira_mcp.adf import adf_to_text
from jira_mcp.jira_client import JiraClient

CMA_HOST = "your-site.atlassian.net"

# friendly key -> exact Jira field name
CMA_FIELDS: dict[str, str] = {
    "vault_id": "Vault ID",
    "current_state": "Current state",
    "resolution_notes": "Resolution notes",
    "waiting_on": "Waiting on",
    "wave": "Wave",
    "service": "Service",
    "systems": "Systems",
    "databases": "Databases",
    "erp_failure_type": "ERP failure type",
    "change_id": "Change ID",
    "vendor_ticket": "Vendor ticket #",
    "source": "Source",
    "email_id": "Email ID",
    "knowledge_refs": "Knowledge refs",
    "legacy_refs": "Legacy refs",
    "requester_name": "Requester name",
    "vault_created": "Vault created",
    "vault_closed": "Vault closed",
    "incident_pattern": "Incident pattern",
    "major_incident": "Major incident",
    "erp_document_refs": "ERP document refs",
    "customer_counterparty": "Customer / counterparty",
    "business_impact": "Business impact",
    "root_cause": "Root cause",
    "session_record": "Session record / evidence",
    "person_affected": "Person affected",
    "cost_usd": "Cost (USD)",
    "maintenance_kind": "Maintenance kind",
    "recurrence": "Recurrence",
    "check_result": "Check result",
    "enhancement_category": "Enhancement category",
    "business_value": "Business value",
    "benefit": "Benefit",
    "sponsor": "Sponsor",
    "program": "Program",
    "health": "Health",
    "next_steps": "Next steps",
    "budget_quote": "Budget / quote",
    "phase_order": "Phase order",
    "exit_criteria": "Exit criteria",
    "gate": "Gate",
    "start_date": "Start date",
    # O-21 bundle (2026-10-31): Epic + Enhancement exec / cost fields, Epic + Milestone date confidence
    "exec_summary": "Executive summary",
    "cost_once": "Est. one-time cost (USD)",
    "cost_recurring": "Est. recurring cost (USD/yr)",
    "approved_usd": "Approved (USD)",
    "approved_date": "Approval date",
    "date_confidence": "Date confidence",
    "rank": "Rank",
    "request_type": "Request Type",
    "flagged": "Flagged",
    # Phase 2 CHM (Changes + Problems), created 2026-10-31. "change_type" maps to the CMA field
    # "CHG type", never to JSM's built-in "Change type" (customfield_10005, B-09); "chg_risk" likewise
    # avoids JSM "Change risk" 10006. "risk" stays on "Risk" (GRC, Phase 3: resolves as missing).
    "change_type": "CHG type",
    "chg_risk": "CHG risk",
    "change_class": "Change class",
    "risk": "Risk",
    "data_financial_impact": "Data / financial impact",
    "implementation_plan": "Implementation plan",
    "rollback_plan": "Rollback plan",
    "verification": "Verification",
    "planned_start": "Planned start",
    "planned_end": "Planned end",
    "implemented_on": "Implemented on",
    "approver": "Approver",
    "code_layer": "Code layer",
    "evidence_grade": "Evidence grade",
    "window_note": "Window note",
    "pre_change_backup": "Pre-change backup",
    "outcome_note": "Outcome note",
    "executed_as": "Executed as / alias IDs",
    "program_procedure": "Program / procedure",
    "occurrence": "Occurrence",
    "interim_control": "Interim control",
    "detector_refs": "Detector refs",
    "case_file": "Case file",
    "fix_owner": "Fix owner",
    # Phase 3 GRC register (Risk + Finding; PHASE3-PLAN §5.3). Never JSM "Impact" (10004) / "Severity" (10055).
    "risk_rating": "Risk rating",
    "risk_category": "Risk category",
    "risk_likelihood": "Risk likelihood",
    "risk_impact": "Risk impact",
    "treatment": "Treatment",
    "review_date": "Review date",
    "finding_severity": "Finding severity",
    "source_review": "Source review",
    "raised_to": "Raised to",
    # Phase 3 Assets (PHASE3-PLAN §4.5): Assets object fields + the Write-up URL
    "affected_cis": "Affected CIs",
    "affected_agreements": "Affected agreements",
    "business_service": "Business service",
    "write_up": "Write-up",
}

CMDB_TYPE = "cmdb-object-cftype"   # com.atlassian.jira.plugins.cmdb:cmdb-object-cftype (Assets object field)

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d{1,3})?)?(Z|[+-]\d{2}:?\d{2})$")
REFRESH_S = 60.0   # a field missing at the first GET /field is looked up again at most once per minute


def is_cma(client: JiraClient) -> bool:
    """True when the client points at the CMA site."""
    return (urlparse(client.base_url).hostname or "").lower() == CMA_HOST


def get_resolver(client: JiraClient) -> "FieldResolver":
    """Cached FieldResolver for this client (one GET /field per client)."""
    res = getattr(client, "_cma_resolver", None)
    if res is None:
        res = FieldResolver(client)
        client._cma_resolver = res
    return res


class FieldResolver:
    """Resolve CMA friendly keys / Jira field names to IDs and encode values."""

    def __init__(self, client: JiraClient, names: Optional[dict[str, str]] = None) -> None:
        self.client = client
        self.names = dict(names or CMA_FIELDS)
        self._loaded = False
        self.fields: dict[str, dict[str, Any]] = {}   # friendly -> {id,name,custom_type,schema_type,items}
        self.missing: list[str] = []                  # friendly keys whose name is not on the site
        self.duplicates: dict[str, list[str]] = {}    # friendly -> [ids] when the name is not unique
        self._by_id: dict[str, str] = {}             # field id -> friendly
        self._loaded_at = 0.0

    def load(self) -> "FieldResolver":
        if self._loaded:
            return self
        r = retry.request(self.client, "GET", "/rest/api/3/field")
        if r.status_code != 200:
            r.raise_for_status()
            raise ValueError(f"list fields: HTTP {r.status_code}")
        by_name: dict[str, list[dict[str, Any]]] = {}
        for f in r.json():
            by_name.setdefault(f["name"], []).append(f)
        for key, name in self.names.items():
            hits = by_name.get(name, [])
            if not hits:
                self.missing.append(key)
                continue
            if len(hits) > 1:
                self.duplicates[key] = [h["id"] for h in hits]
                continue
            f = hits[0]
            schema = f.get("schema") or {}
            custom = schema.get("custom") or ""
            self.fields[key] = {"id": f["id"], "name": name,
                                "custom_type": custom.rsplit(":", 1)[-1] if custom else "",
                                "schema_type": schema.get("type"), "items": schema.get("items")}
            self._by_id[f["id"]] = key
        self._loaded = True
        self._loaded_at = time.monotonic()
        return self

    def refresh(self) -> "FieldResolver":
        """Re-read GET /field (fields created after the first load, e.g. while the site is configured by script)."""
        self._loaded, self.fields, self.missing, self.duplicates, self._by_id = False, {}, [], {}, {}
        return self.load()

    def _key(self, key_or_name: str) -> str:
        self.load()
        if key_or_name in self.names:
            key = key_or_name
        else:
            key = next((k for k, n in self.names.items() if n == key_or_name), None)
            if key is None:
                raise KeyError(f"Unknown CMA field: {key_or_name!r}")
        if key in self.missing and time.monotonic() - self._loaded_at >= REFRESH_S:
            self.refresh()   # the field may have been created since the cached GET /field
        if key in self.duplicates:
            raise ValueError(f"Field name {self.names[key]!r} is not unique on the site: {self.duplicates[key]}")
        if key not in self.fields:
            raise KeyError(f"Field {self.names[key]!r} ({key}) does not exist on the site")
        return key

    def has(self, key_or_name: str) -> bool:
        try:
            self._key(key_or_name)
            return True
        except (KeyError, ValueError):
            return False

    def id(self, key_or_name: str) -> str:
        key = self._key(key_or_name)   # first: _key may refresh self.fields
        return self.fields[key]["id"]

    def info(self, key_or_name: str) -> dict[str, Any]:
        key = self._key(key_or_name)
        return dict(self.fields[key])

    def encode(self, key_or_name: str, value: Any) -> tuple[str, Any]:
        """Return (field_id, REST v3 value). None clears the field."""
        key = self._key(key_or_name)
        return encode_value(self.client, self.fields[key], value)

    def encode_many(self, values: dict[str, Any]) -> dict[str, Any]:
        """{friendly key or Jira name: plain value} -> {field_id: REST value}."""
        out: dict[str, Any] = {}
        for k, v in values.items():
            fid, enc = self.encode(k, v)
            out[fid] = enc
        return out

    def decode(self, raw_fields: dict[str, Any]) -> dict[str, Any]:
        """Raw issue fields -> {friendly key: plain value} for the CMA fields present (non-null)."""
        self.load()
        out: dict[str, Any] = {}
        for fid, value in raw_fields.items():
            key = self._by_id.get(fid)
            if key is None or value is None:
                continue
            t = self.fields[key]["custom_type"]
            if t == CMDB_TYPE:
                out[key] = decode_assets(value)
            elif isinstance(value, dict) and value.get("type") == "doc":
                out[key] = adf_to_text(value)   # keeps line breaks, lists and tables written by md_to_adf
            elif t in ("select", "radiobuttons") and isinstance(value, dict):
                out[key] = value.get("value")
            elif isinstance(value, list):
                out[key] = [v.get("value", v.get("name")) if isinstance(v, dict) else v for v in value]
            else:
                out[key] = value
        return out


def encode_value(client: JiraClient, f: dict[str, Any], value: Any) -> tuple[str, Any]:
    """Encode a plain value for field f ({id, name, custom_type}) -> (field_id, REST v3 value). None clears.
    Shared by the CMA FieldResolver and resolve.py (every site)."""
    t = f["custom_type"]
    if value is None:
        return f["id"], None
    if t == "gh-lexo-rank":
        raise ValueError("Rank is set with bulk.set_rank, not as a field value")
    if t in ("textfield", "url"):
        return f["id"], str(value)
    if t == "textarea":
        return f["id"], value if isinstance(value, dict) else client._to_adf(str(value))
    if t in ("select", "radiobuttons"):
        return f["id"], value if isinstance(value, dict) else {"value": str(value)}
    if t in ("multiselect", "multicheckboxes"):
        vals = [value] if isinstance(value, (str, dict)) else list(value)
        return f["id"], [v if isinstance(v, dict) else {"value": str(v)} for v in vals]
    if t == "labels":
        vals = [value] if isinstance(value, str) else list(value)
        bad = [v for v in vals if not isinstance(v, str) or not v or re.search(r"\s", v)]
        if bad:
            raise ValueError(f"{f['name']}: labels cannot be empty or contain spaces: {bad}")
        return f["id"], vals
    if t == "datepicker":
        if isinstance(value, (datetime.date, datetime.datetime)):
            value = value.strftime("%Y-%m-%d")
        if not isinstance(value, str) or not _DATE_RE.match(value):
            raise ValueError(f"{f['name']}: date must be YYYY-MM-DD, got {value!r}")
        return f["id"], value
    if t == "float":
        return f["id"], float(value)
    if t == "userpicker":
        if isinstance(value, dict) and value.get("accountId"):
            return f["id"], value
        if isinstance(value, str) and value.strip():
            return f["id"], {"accountId": value.strip()}
        raise ValueError(f"{f['name']}: user field needs an accountId, got {value!r}")
    if t == "datetime":
        if isinstance(value, datetime.datetime):
            if value.tzinfo is None:
                raise ValueError(f"{f['name']}: datetime needs a time zone, got {value!r}")
            return f["id"], value.strftime("%Y-%m-%dT%H:%M:%S.000%z")
        if not isinstance(value, str) or not _DATETIME_RE.match(value):
            raise ValueError(f"{f['name']}: datetime must be ISO 8601 with time and offset "
                             f"(e.g. 2026-11-02T09:00:00.000-0600), got {value!r}")
        return f["id"], value
    if t == CMDB_TYPE:
        return f["id"], encode_assets(value, f["name"])
    # other types (e.g. JSM Major incident): pass through unchanged
    return f["id"], value


def encode_assets(value: Any, name: str = "Assets field") -> list[dict[str, str]]:
    """Assets object field value -> [{"workspaceId", "id": "<ws>:<objectId>", "objectId"}] (PHASE3-PLAN §4.2 B5).
    Accepts "<ws>:<objectId>" strings or dicts carrying workspaceId + objectId (or id "<ws>:<objectId>"), one or a list.
    [] clears the field."""
    vals = [value] if isinstance(value, (str, dict)) else list(value)
    out = []
    for v in vals:
        if isinstance(v, dict):
            ws, oid = v.get("workspaceId"), v.get("objectId")
            if (not ws or not oid) and ":" in str(v.get("id", "")):
                ws, oid = str(v["id"]).rsplit(":", 1)
        elif isinstance(v, str) and v.count(":") == 1 and all(v.split(":")):
            ws, oid = v.split(":")
        else:
            ws = oid = None
        if not ws or not oid:
            raise ValueError(f"{name}: Assets value needs '<workspaceId>:<objectId>', got {v!r}")
        out.append({"workspaceId": str(ws), "id": f"{ws}:{oid}", "objectId": str(oid)})
    return out


def decode_assets(value: Any) -> list[str]:
    """Raw Assets field value -> ["<ws>:<objectId>", ...] (the inverse of encode_assets)."""
    out = []
    for v in value if isinstance(value, list) else [value]:
        if isinstance(v, dict):
            if v.get("workspaceId") and v.get("objectId"):
                out.append(f"{v['workspaceId']}:{v['objectId']}")
            elif v.get("id"):
                out.append(str(v["id"]))
    return out
