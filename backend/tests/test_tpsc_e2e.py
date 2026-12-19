"""TPSC — end to end, as a company would use it.

Sparsh admin switches TPSC on → the MD starts from the built-in template, sets up two
verticals with departments, adds a department score, assigns training to HR and activates →
TPMS culture ratings are synced → HR enters training → the MD imports KPIs from Excel →
the HOD looks at their vertical → the month is published and frozen → scorecard and export →
TPSC switched off. Plus the two races the database guards (two drafts, two publishes).
In-memory collections; drives the real route functions.
Run from backend/:   PYTHONPATH=. python tests/test_tpsc_e2e.py
"""
import asyncio
import io
import os as _os
import sys

from bson import ObjectId
from openpyxl import Workbook, load_workbook
from pymongo.errors import DuplicateKeyError

from app.services.hrms.tests.test_phase2_employee import check, results, section

sys.path.insert(0, _os.path.dirname(__file__))
from test_inter_department_feedback import Coll, refused  # noqa: E402


def _person(cid, name, **kw):
    return {"_id": ObjectId(), "company_id": cid, "role": "clientuser", "full_name": name,
            "email": f"{name.lower().replace(' ', '.')}@co.test", "is_active": True, **kw}


class Upload:
    def __init__(self, data):
        self._data = data

    async def read(self):
        return self._data


def near(a, b, tol=0.006):
    return a is not None and abs(a - b) <= tol


async def main():
    import app.db.mongodb as mongo
    store = {}
    mongo.get_collection = lambda name: store.setdefault(name, Coll())
    import app.routes.tpsc as T
    import app.routes.company as CR
    import app.services.tpsc_period_service as PS
    from app.models import tpsc as M
    from app.services.tpsc_engine import compute
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "get_collection"):
            mod.get_collection = mongo.get_collection

    async def no_log(*a, **k):
        return None
    CR.log_activity = no_log

    CA = str(ObjectId())
    store["companies"] = Coll([{"_id": ObjectId(CA), "name": "Acme Engineering"}])
    D = {n: str(ObjectId()) for n in ("Tool Room", "Production", "Marketing", "Design")}
    store["hrms_departments"] = Coll([{"_id": ObjectId(i), "company_id": CA, "name": n, "active": True} for n, i in D.items()])
    SUPER = {"_id": ObjectId(), "role": "superadmin", "full_name": "Sparsh Admin"}
    MD = _person(CA, "Md Acme", role="clientadmin")
    HR = _person(CA, "Hr Acme", governance_role="HR")
    HOD = _person(CA, "Tool Head", governance_role="HOD", department_id=D["Tool Room"])
    W = [_person(CA, f"Worker {i}", department_id=d) for i, d in
         enumerate((D["Tool Room"], D["Production"], D["Marketing"], D["Design"]))]
    store["learners"] = Coll([MD, HR, HOD, *W])

    section("1. Sparsh admin switches TPSC on")
    await refused("MD before it is on", T.get_scorecard(None, "2026-08", None, None, MD), 403)
    await refused("MD switching it on", CR.update_company_tpsc_access(CA, CR.CompanyORMAccessUpdate(enabled=True), MD), 403)
    r = await CR.update_company_tpsc_access(CA, CR.CompanyORMAccessUpdate(enabled=True), SUPER)
    check("switched on", r["tpsc_enabled"] is True)
    a = await T.get_access(None, MD)
    check("MD now has the module", a["enabled"] and a["can_configure"] and a["can_publish"])

    section("2. MD sets the company up")
    r = await T.apply_template(M.ApplyTemplateIn(template_id="default"), None, MD)
    d = r["draft"]
    verticals = [
        {"id": "eng", "code": "ENG", "name": "Engineering", "order": 0, "department_ids": [D["Tool Room"], D["Production"]]},
        {"id": "mkt", "code": "MKT", "name": "Market", "order": 1, "department_ids": [D["Marketing"], D["Design"]]},
    ]
    metrics = d["metrics"] + [
        {"key": "dept_tool_room", "label": "Tool Room", "department_id": D["Tool Room"], "applies_to": ["eng"]},
        {"key": "dept_marketing", "label": "Marketing", "department_id": D["Marketing"], "applies_to": ["mkt"]},
    ]
    for m in metrics:
        if m["key"] == "team_development":
            m.update(entry_user_ids=[str(HR["_id"])], required=True)
    nodes = d["nodes"]
    next(n for n in nodes if n["key"] == "other")["children"][1:1] = ["dept_tool_room", "dept_marketing"]
    rules = dict(d["rules"], hod_visibility="own_vertical")
    r = await T.save_draft(M.ConfigDraftIn(verticals=verticals, metrics=metrics, nodes=nodes, rules=rules,
                                           expected_updated_at=d["updated_at"]), None, MD)
    check("draft valid", r["validation"]["valid"])
    await T.activate_draft(M.ActivateIn(effective_from="2026-08", note="Initial setup"), None, MD)
    check("setup v1 active from August", (await T.get_config(None, "2026-08", MD))["config"]["version"] == 1)

    section("3. Module values: TPMS culture ratings")
    store["tpms_culture"] = Coll([{"company_id": CA, "period": "2026-08", "hod_id": "h", "ratings": {
        "C1": {str(W[0]["_id"]): {"rating": 4}, str(W[1]["_id"]): {"rating": 3}, str(W[2]["_id"]): {"rating": 5}}}}])
    rep = await T.sync_entries("2026-08", None, MD)
    check("sync filled culture for both verticals", next(m for m in rep["metrics"] if m["metric_key"] == "cola_culture")["ok"] == 2)

    section("4. HR enters training")
    await T.put_entries(M.EntriesIn(period="2026-08", cells=[
        {"vertical_id": "eng", "metric_key": "team_development", "value": 90, "status": "ok"},
        {"vertical_id": "mkt", "metric_key": "team_development", "value": 70, "status": "ok"}]), None, HR)
    await refused("HR writing a KPI", T.put_entries(M.EntriesIn(period="2026-08", cells=[
        {"vertical_id": "eng", "metric_key": "kpi_csi", "value": 9, "status": "ok"}]), None, HR), 422)

    section("5. MD imports the KPIs and common functions from Excel")
    wb = Workbook()
    ws = wb.active
    ws.append(["Period", "Vertical", "Metric key", "Metric", "Value", "Status", "Note"])
    for v, vals in (("ENG", (10, 18, 9, 16, 24)), ("MKT", (8, 12, 10, 20, "NA"))):
        for k, val in zip(("kpi_csi", "kpi_cost", "kpi_tei", "kpi_revenue", "kpi_process"), vals):
            ws.append(["2026-08", v, k, None, val, None, None])
    ws.append(["2026-08", "ENG", "dept_tool_room", None, 80, None, None])
    ws.append(["2026-08", "MKT", "dept_marketing", None, 60, None, None])
    for k, val in (("drm_accounts", 85), ("drm_hr", 75), ("drm_it", 95)):
        ws.append(["2026-08", "Company", k, None, val, None, None])
    buf = io.BytesIO()
    wb.save(buf)
    pv = await T.entries_import(Upload(buf.getvalue()), True, None, MD)
    check("preview: 15 values", pv["would_save"] == 15)
    r = await T.entries_import(Upload(buf.getvalue()), False, None, MD)
    check("imported", r["saved"] == 15)

    section("6. The HOD looks at their vertical")
    g = await T.get_entries("2026-08", None, HOD)
    check("HOD sees Engineering only, read-only",
          [v["id"] for v in g["verticals"]] == ["eng"] and not any(m["editable"] for m in g["metrics"]))
    sc = await T.get_scorecard(None, "2026-08", None, None, HOD)
    check("HOD scorecard has no company totals", sc["months"][0]["result"]["company"] is None)

    section("7. Publish and freeze")
    r = await T.publish_period("2026-08", M.PublishIn(), None, MD)
    check("published complete, revision 1", r["revision"] == 1 and not r["incomplete"])
    # Engineering by hand: KPI (10+18+9+16+24)/90 = 85.56; COLA = culture (4+3)/10 = 70 → ORM 77.78;
    # Other = mean(90, 80, 85, 75, 95) = 85 → TPSC (77.78 + 85) / 2 = 81.39.
    sc = await T.get_scorecard(None, "2026-08", None, None, MD)
    eng = next(v for v in sc["months"][0]["result"]["verticals"] if v["id"] == "eng")
    check(f"Engineering TPSC = 81.39 by hand (got {eng['score']})", near(eng["score"], 81.39))
    # Market: KPI (8+12+10+20+0)/90 = 55.56 (Process NA counts 0 under ÷90); COLA 100 → ORM 77.78;
    # Other = mean(70, 60, 85, 75, 95) = 77 → TPSC 77.39.
    mkt = next(v for v in sc["months"][0]["result"]["verticals"] if v["id"] == "mkt")
    check(f"Market TPSC = 77.39 by hand (got {mkt['score']})", near(mkt["score"], 77.39))
    snap = await T.get_snapshot("2026-08", 1, None, MD)
    again = compute(snap["config"], snap["values"], "2026-08")
    check("the snapshot recomputes to exactly what it stored (self-contained record)",
          again["company"]["score"] == snap["result"]["company"]["score"])
    await refused("editing the published month", T.put_entries(M.EntriesIn(period="2026-08", cells=[
        {"vertical_id": "eng", "metric_key": "kpi_csi", "value": 1, "status": "ok"}]), None, MD), 409)

    section("8. Export")
    resp = await T.export_xlsx(None, "2026-08", None, None, MD)
    data = b"".join([c async for c in resp.body_iterator])
    wb = load_workbook(io.BytesIO(data))
    check("workbook: Company + ENG + MKT", wb.sheetnames == ["Company", "ENG TPSC", "MKT TPSC"])

    section("9. Races the database guards")
    real = store["tpsc_configs"].insert_one

    async def dup(doc):
        raise DuplicateKeyError("E11000 duplicate key")
    store["tpsc_configs"].insert_one = dup
    await refused("two people starting a draft at once", T.new_draft(M.NewDraftIn(), None, MD), 409)
    store["tpsc_configs"].insert_one = real
    await T.put_entries(M.EntriesIn(period="2026-09", cells=[
        {"vertical_id": "eng", "metric_key": "team_development", "value": 90, "status": "ok"},
        {"vertical_id": "mkt", "metric_key": "team_development", "value": 90, "status": "ok"}]), None, MD)
    real_snap = PS._insert_snapshot

    async def dup_snap(doc):
        raise DuplicateKeyError("E11000 duplicate key")
    PS._insert_snapshot = dup_snap
    await refused("two people publishing the same month at once", T.publish_period("2026-09", M.PublishIn(), None, MD), 409)
    PS._insert_snapshot = real_snap
    check("…and the month was not marked published", (await T.get_entries("2026-09", None, MD))["period_status"]["status"] == "open")

    section("10. Switched off")
    await CR.update_company_tpsc_access(CA, CR.CompanyORMAccessUpdate(enabled=False), SUPER)
    await refused("MD after it is off", T.get_scorecard(None, "2026-08", None, None, MD), 403)
    sc = await T.get_scorecard(CA, "2026-08", None, None, SUPER)
    check("data kept; Sparsh admin still sees it", near(sc["months"][0]["result"]["verticals"][0]["score"], 81.39))
    acts = {a["action"] for a in store["tpsc_audit"].docs}
    check("the whole story is in the audit trail", {"tpsc_access_toggled", "config_activated", "values_synced",
                                                    "values_saved", "values_imported", "period_published"} <= acts)

    passed = sum(1 for r in results if r)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
