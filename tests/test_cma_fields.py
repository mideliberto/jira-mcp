import datetime

import pytest

from jira_mcp import field_mappings
from jira_mcp.cma_fields import FieldResolver, get_resolver, is_cma
from tests.conftest import SITE_FIELDS, field


def test_is_cma(cma, pwp):
    assert is_cma(cma)
    assert not is_cma(pwp)


def test_resolve_and_encode_each_type(cma):
    cma._request.add(200, SITE_FIELDS)
    r = FieldResolver(cma)
    assert r.id("vault_id") == "customfield_10100"
    assert r.id("Vault ID") == "customfield_10100"  # exact Jira name works too
    assert r.encode("vault_id", "ISS-0001") == ("customfield_10100", "ISS-0001")
    fid, adf = r.encode("current_state", "line1\nline2")
    assert fid == "customfield_10101" and adf["type"] == "doc" and len(adf["content"]) == 2
    assert r.encode("waiting_on", "Vendor")[1] == {"value": "Vendor"}
    assert r.encode("systems", "ERP")[1] == [{"value": "ERP"}]
    assert r.encode("systems", ["ERP", "AD"])[1] == [{"value": "ERP"}, {"value": "AD"}]
    assert r.encode("gate", ["G1"])[1] == [{"value": "G1"}]
    assert r.encode("knowledge_refs", ["pk-ross", "kb-1"])[1] == ["pk-ross", "kb-1"]
    assert r.encode("vault_created", "2026-10-01")[1] == "2026-10-01"
    assert r.encode("vault_created", datetime.date(2026, 10, 2))[1] == "2026-10-02"
    assert r.encode("cost_usd", "12.5")[1] == 12.5
    assert r.encode("waiting_on", None) == ("customfield_10103", None)
    # one GET /field only
    assert len(cma._request.calls) == 1


def test_encode_rejects_bad_values(cma):
    cma._request.add(200, SITE_FIELDS)
    r = FieldResolver(cma)
    with pytest.raises(ValueError):
        r.encode("knowledge_refs", ["has space"])
    with pytest.raises(ValueError):
        r.encode("vault_created", "10/01/2026")
    with pytest.raises(ValueError):
        r.encode("rank", "x")


def test_missing_names_tolerated(cma):
    cma._request.add(200, SITE_FIELDS)
    r = FieldResolver(cma).load()
    assert "change_class" in r.missing and "risk" in r.missing
    assert not r.has("change_class")
    with pytest.raises(KeyError):
        r.id("change_class")
    with pytest.raises(KeyError):
        r.id("not a field at all")


def test_jsm_change_type_not_mapped(cma):
    # site has JSM's built-in "Change type" (customfield_10005): never resolve it as a CMA field;
    # change_type is the CMA field "CHG type" (Phase 2 CHM)
    cma._request.add(200, SITE_FIELDS + [field("customfield_10005", "Change type", "select"),
                                         field("customfield_10006", "Change risk", "select")])
    r = FieldResolver(cma).load()
    assert not r.has("change_type") and not r.has("Change type") and not r.has("chg_risk")
    with pytest.raises(KeyError, match="Unknown CMA field"):
        r.encode("Change type", "Normal")
    with pytest.raises(KeyError, match="does not exist on the site"):
        r.encode("change_type", "Normal")


def test_phase2_chm_fields_resolve(cma):
    # 18 new + 4 restored Phase 2 fields by exact name (ids as created 2026-10-31)
    p2 = [("customfield_10160", "CHG type", "select"), ("customfield_10161", "Change class", "select"),
          ("customfield_10162", "CHG risk", "select"), ("customfield_10163", "Data / financial impact", "select"),
          ("customfield_10164", "Verification", "textarea"), ("customfield_10165", "Implemented on", "datepicker"),
          ("customfield_10166", "Window note", "textfield"), ("customfield_10167", "Pre-change backup", "textfield"),
          ("customfield_10168", "Outcome note", "textfield"),
          ("customfield_10169", "Executed as / alias IDs", "textfield"),
          ("customfield_10170", "Approver", "userpicker"), ("customfield_10171", "Code layer", "multiselect"),
          ("customfield_10172", "Program / procedure", "textfield"), ("customfield_10173", "Occurrence", "select"),
          ("customfield_10174", "Interim control", "textarea"), ("customfield_10175", "Detector refs", "labels"),
          ("customfield_10176", "Case file", "textfield"), ("customfield_10177", "Fix owner", "multiselect"),
          ("customfield_10140", "Planned start", "datetime"), ("customfield_10141", "Planned end", "datetime"),
          ("customfield_10142", "Implementation plan", "textarea"),
          ("customfield_10143", "Rollback plan", "textarea")]
    cma._request.add(200, SITE_FIELDS + [field(i, n, t) for i, n, t in p2]
                     + [field("customfield_10005", "Change type", "select")])
    r = FieldResolver(cma).load()
    for fid, name, _ in p2:
        assert r.id(name) == fid
    assert r.id("change_type") == "customfield_10160"
    assert r.id("chg_risk") == "customfield_10162"
    assert r.id("executed_as") == "customfield_10169"
    assert r.id("program_procedure") == "customfield_10172"
    assert r.id("rollback_plan") == "customfield_10143"
    assert r.encode("change_type", "Emergency") == ("customfield_10160", {"value": "Emergency"})
    assert r.encode("fix_owner", ["Mike", "Vendor"])[1] == [{"value": "Mike"}, {"value": "Vendor"}]
    assert r.encode("detector_refs", ["DET-01"])[1] == ["DET-01"]
    assert r.encode("implemented_on", "2026-10-15")[1] == "2026-10-15"
    assert "risk" in r.missing  # GRC "Risk" is Phase 3
    assert not r.duplicates


def test_duplicate_name_errors_on_use(cma):
    cma._request.add(200, SITE_FIELDS + [field("customfield_19999", "Waiting on", "select")])
    r = FieldResolver(cma).load()
    assert r.duplicates["waiting_on"] == ["customfield_10103", "customfield_19999"]
    with pytest.raises(ValueError, match="not unique"):
        r.id("waiting_on")
    assert r.id("vault_id") == "customfield_10100"  # others unaffected


def test_encode_many_and_decode(cma):
    cma._request.add(200, SITE_FIELDS)
    r = FieldResolver(cma)
    enc = r.encode_many({"vault_id": "ENH-0003", "Waiting on": "Mike", "systems": ["ERP"],
                         "current_state": "ok"})
    assert enc["customfield_10100"] == "ENH-0003"
    assert enc["customfield_10103"] == {"value": "Mike"}
    raw = dict(enc, customfield_99999="other", customfield_10106=[{"value": "ERP", "id": "1"}],
               customfield_10113=None)
    dec = r.decode(raw)
    assert dec == {"vault_id": "ENH-0003", "waiting_on": "Mike", "systems": ["ERP"], "current_state": "ok"}


def test_bundle_fields_resolve_and_encode(cma):
    # O-21 bundle: exec summary (textarea), costs (float), approval date (date), date confidence (select)
    cma._request.add(200, SITE_FIELDS + [
        field("customfield_10154", "Executive summary", "textarea"),
        field("customfield_10155", "Est. one-time cost (USD)", "float"),
        field("customfield_10156", "Est. recurring cost (USD/yr)", "float"),
        field("customfield_10157", "Approved (USD)", "float"),
        field("customfield_10158", "Approval date", "datepicker"),
        field("customfield_10159", "Date confidence", "select")])
    r = FieldResolver(cma)
    adf = {"type": "doc", "version": 1, "content": []}
    assert r.encode("exec_summary", adf) == ("customfield_10154", adf)   # ADF dict passes through
    assert r.encode("cost_once", 63969.47) == ("customfield_10155", 63969.47)
    assert r.encode("cost_recurring", "80508.6")[1] == 80508.6
    assert r.encode("approved_usd", 0) == ("customfield_10157", 0.0)
    assert r.encode("approved_date", "2026-09-08") == ("customfield_10158", "2026-09-08")
    assert r.encode("date_confidence", "Target") == ("customfield_10159", {"value": "Target"})
    with pytest.raises(ValueError):
        r.encode("approved_date", "Sept 8")


def test_get_resolver_cached(cma):
    cma._request.add(200, SITE_FIELDS)
    a = get_resolver(cma)
    a.load()
    assert get_resolver(cma) is a
    assert len(cma._request.calls) == 1


def test_pwp_mappings_unchanged():
    assert field_mappings.reverse_map_fields("ITCM", {"risk_level": {"value": "Low"}}) == \
        {"customfield_10059": {"value": "Low"}}
    assert field_mappings.reverse_map_fields("ITHELP", {"work_type": 1}) == {"customfield_10055": 1}
    assert field_mappings.get_field_mapping("ITCM")["customfield_10068"] == "approval_date"
    assert set(field_mappings.PROJECT_FIELDS) == {"ITHELP", "ITCM", "ITPROJ", "ITPMO"}
    m = field_mappings.map_custom_fields("ITCM", {"customfield_10059": "x", "customfield_1": "y", "summary": "s"})
    assert m == {"risk_level": "x", "custom_fields": {"customfield_1": "y"}}


def test_user_and_datetime_encode(cma):
    """RV2-27: userpicker -> {accountId}; datetime needs a full ISO datetime with offset."""
    cma._request.add(200, SITE_FIELDS + [field("customfield_10170", "Approver", "userpicker"),
                                         field("customfield_10140", "Planned start", "datetime")])
    r = FieldResolver(cma)
    assert r.encode("approver", "acc-1") == ("customfield_10170", {"accountId": "acc-1"})
    assert r.encode("approver", {"accountId": "acc-1"})[1] == {"accountId": "acc-1"}
    assert r.encode("planned_start", "2026-11-02T09:00:00.000-0600")[1] == "2026-11-02T09:00:00.000-0600"
    tz = datetime.timezone(datetime.timedelta(hours=-6))
    assert r.encode("planned_start", datetime.datetime(2026, 11, 2, 9, 0, tzinfo=tz))[1] == "2026-11-02T09:00:00.000-0600"
    for bad in ("2026-11-02", datetime.datetime(2026, 11, 2, 9, 0), datetime.date(2026, 11, 2), 5):
        with pytest.raises(ValueError):
            r.encode("planned_start", bad)
    with pytest.raises(ValueError):
        r.encode("approver", "")


def test_decode_keeps_line_breaks_and_tables(cma):
    """RV2-26: decode uses adf_to_text (md_to_adf round trip)."""
    from jira_mcp.adf import md_to_adf
    cma._request.add(200, SITE_FIELDS)
    r = FieldResolver(cma)
    dec = r.decode({"customfield_10101": md_to_adf("line1\nline2\n\n- a\n  - nested\n\n| a | b |\n|---|---|\n| 1 | 2 |")})
    assert dec["current_state"].startswith("line1\nline2")
    assert "a | b\n1 | 2" in dec["current_state"] and "nested" in dec["current_state"]


def test_missing_field_refreshed_after_interval(cma, monkeypatch):
    """RV2-29: a field missing at the first GET /field is found after REFRESH_S without a restart."""
    from jira_mcp import cma_fields
    t = [1000.0]
    monkeypatch.setattr(cma_fields.time, "monotonic", lambda: t[0])
    cma._request.add(200, SITE_FIELDS)
    r = FieldResolver(cma).load()
    assert not r.has("change_class")                      # within the interval: no second GET
    assert len(cma._request.calls) == 1
    t[0] += cma_fields.REFRESH_S
    cma._request.add(200, SITE_FIELDS + [field("customfield_10161", "Change class", "select")])
    assert r.id("change_class") == "customfield_10161"
    assert len(cma._request.calls) == 2


def test_phase3_grc_and_assets_fields(cma):
    # Phase 3 (PHASE3-PLAN §4.5 / §5.3): GRC selects + date, Assets object fields (cmdb), Write-up URL
    cmdb = lambda fid, name: {"id": fid, "name": name, "custom": True,
                              "schema": {"type": "array", "items": "any",
                                         "custom": "com.atlassian.jira.plugins.cmdb:cmdb-object-cftype"}}
    cma._request.add(200, SITE_FIELDS + [
        field("customfield_10300", "Risk rating", "select"), field("customfield_10301", "Risk category", "select"),
        field("customfield_10302", "Risk likelihood", "select"), field("customfield_10303", "Risk impact", "select"),
        field("customfield_10304", "Treatment", "select"), field("customfield_10305", "Review date", "datepicker"),
        field("customfield_10306", "Finding severity", "select"), field("customfield_10307", "Source review", "select"),
        field("customfield_10308", "Raised to", "select"), field("customfield_10309", "Write-up", "url"),
        cmdb("customfield_10310", "Affected CIs"), cmdb("customfield_10311", "Affected agreements"),
        cmdb("customfield_10312", "Business service"),
        field("customfield_10004", "Impact", "select"), field("customfield_10055", "Severity", "select")])
    r = FieldResolver(cma).load()
    for k in ("risk_rating", "risk_category", "risk_likelihood", "risk_impact", "treatment", "review_date",
              "finding_severity", "source_review", "raised_to", "affected_cis", "affected_agreements",
              "business_service", "write_up"):
        assert r.has(k), k
    assert r.id("risk_impact") == "customfield_10303" and r.id("finding_severity") == "customfield_10306"
    assert not r.has("Impact") and not r.has("Severity")                 # JSM 10004 / 10055 never resolve
    assert r.encode("risk_rating", "High") == ("customfield_10300", {"value": "High"})
    assert r.encode("review_date", "2026-12-01") == ("customfield_10305", "2026-12-01")
    assert r.encode("write_up", "https://x/y") == ("customfield_10309", "https://x/y")
    want = [{"workspaceId": "ws", "id": "ws:88", "objectId": "88"}]
    assert r.encode("affected_cis", "ws:88") == ("customfield_10310", want)
    assert r.encode("affected_cis", [{"workspaceId": "ws", "objectId": "88"}])[1] == want
    assert r.encode("affected_cis", [{"id": "ws:88"}, "ws:89"])[1] == want + [
        {"workspaceId": "ws", "id": "ws:89", "objectId": "89"}]
    assert r.encode("affected_agreements", [])[1] == []
    with pytest.raises(ValueError):
        r.encode("affected_cis", "88")                                   # no workspace
    dec = r.decode({"customfield_10310": [{"workspaceId": "ws", "id": "ws:88", "objectId": "88"}, {"id": "ws:90"}],
                    "customfield_10300": {"value": "High", "id": "1"}})
    assert dec == {"affected_cis": ["ws:88", "ws:90"], "risk_rating": "High"}
