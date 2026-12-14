"""TPSC — M4 values: entry grid, saving cells, live scorecard.

End to end through the route functions on in-memory collections: the sample workbook's
configuration is saved and activated over the config API, the workbook's June and July
values are entered over the entries API, and the scorecard must return the workbook's
Company TPSC. Then permissions, validation, locking and overrides.
Run from backend/:   PYTHONPATH=. python tests/test_tpsc_entries.py
"""
import asyncio
import os as _os
import sys

from bson import ObjectId

from app.services.hrms.tests.test_phase2_employee import check, results, section

sys.path.insert(0, _os.path.dirname(__file__))
from test_inter_department_feedback import Coll, refused  # noqa: E402
from test_tpsc_engine import cells as workbook_cells, workbook_config  # noqa: E402


def _person(cid, name, **kw):
    return {"_id": ObjectId(), "company_id": cid, "role": "clientuser", "full_name": name,
            "email": f"{name.lower().replace(' ', '.')}@co.test", "is_active": True, **kw}


async def main():
    import app.db.mongodb as mongo
    store = {}
    mongo.get_collection = lambda name: store.setdefault(name, Coll())
    import app.routes.tpsc as T
    from app.models import tpsc as M
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "get_collection"):
            mod.get_collection = mongo.get_collection

    CA = str(ObjectId())
    store["companies"] = Coll([{"_id": ObjectId(CA), "name": "Sample Co", "tpsc_enabled": True}])
    D_TOOL = str(ObjectId())
    store["hrms_departments"] = Coll([{"_id": ObjectId(D_TOOL), "company_id": CA, "name": "Tool Room", "active": True}])
    MD = _person(CA, "Md Sample", role="clientadmin")
    TRAINER = _person(CA, "Trainer", governance_role="HR")
    HOD = _person(CA, "Tool Head", governance_role="HOD", department_id=D_TOOL)
    store["learners"] = Coll([MD, TRAINER, HOD])

    section("Set up the workbook configuration over the API")
    cfg = workbook_config()
    cfg["verticals"][0]["department_ids"] = [D_TOOL]          # MLD holds the Tool Room HOD
    cfg["rules"]["hod_visibility"] = "own_vertical"
    for m in cfg["metrics"]:
        if m["key"] == "team_development":
            m["entry_user_ids"] = [str(TRAINER["_id"])]
            m["required"] = True
    r = await T.save_draft(M.ConfigDraftIn(**{k: cfg[k] for k in ("verticals", "metrics", "nodes", "rules")}), None, MD)
    check("workbook configuration valid as a draft", r["validation"]["valid"])
    await T.activate_draft(M.ActivateIn(effective_from="2026-06"), None, MD)

    section("Empty grid")
    g = await T.get_entries("2026-06", None, MD)
    # 13 default metrics: 10 vertical-scope x 3 verticals + 3 company cells; departments per applies_to.
    dept_cells = 3 + 2 + 2 + 3 + 2 + 6 * 1
    check(f"MD grid has {30 + 3 + dept_cells} cells, all pending",
          g["summary"]["cells"] == 30 + 3 + dept_cells and g["summary"]["pending"] == g["summary"]["cells"])
    check("required training cells are counted as pending", g["summary"]["pending_required"] == 3)
    check("every metric editable for the MD", all(m["editable"] for m in g["metrics"]))
    check("company-wide metric has one cell without vertical",
          [c["vertical_id"] for c in g["cells"] if c["metric_key"] == "drm_it"] == [None])
    check("Marketing only in SPM", [c["vertical_id"] for c in g["cells"] if c["metric_key"] == "dept_marketing"] == ["spm"])
    sc = await T.get_scorecard(None, "2026-06", None, None, MD)
    check("scorecard with no values: company score NA (None)", sc["months"][0]["result"]["company"]["score"] is None)

    section("Enter the workbook's June and July")
    note = "Sample workbook"
    for month in ("2026-06", "2026-07"):
        body = M.EntriesIn(period=month, cells=[dict(c, note=note) for c in workbook_cells(month)])
        r = await T.put_entries(body, None, MD)
        check(f"{month}: {len(body.cells)} cells saved, no warnings", r["saved"] == len(body.cells) and not r["warnings"])
    sc = await T.get_scorecard(None, None, "2026-06", "2026-07", MD)
    got = [m["result"]["company"]["score"] for m in sc["months"]]
    check(f"Company TPSC Jun/Jul = 66.55 / 81.98, as the Company sheet (got {got})", got == [66.55, 81.98])
    mld = sc["months"][0]["result"]["verticals"][0]
    check(f"MLD Jun TPSC = 68.73 (got {mld['score']})", mld["score"] == 68.73)
    check("months not published are provisional", all(m["provisional"] for m in sc["months"]))
    g = await T.get_entries("2026-06", None, MD)
    cell = next(c for c in g["cells"] if c["metric_key"] == "cola_culture" and c["vertical_id"] == "mld")
    check("a module-fed metric entered by hand is an override", cell["origin"] == "override" and cell["note"] == note)
    cell = next(c for c in g["cells"] if c["metric_key"] == "kpi_cost" and c["vertical_id"] == "cbl")
    check("NA is stored as NA with no value", cell["status"] == "na" and cell["value"] is None)
    cell = next(c for c in g["cells"] if c["metric_key"] == "kpi_csi" and c["vertical_id"] == "mld")
    check("manual metric records who entered it", cell["origin"] == "manual" and cell["updated_by_name"] == "Md Sample")
    r = await T.put_entries(M.EntriesIn(period="2026-06", cells=[dict(workbook_cells("2026-06")[0], note=note)]), None, MD)
    check("re-saving an unchanged cell writes nothing", r["saved"] == 0 and r["unchanged"] == 1)

    section("Validation (all-or-nothing)")
    def one(**kw):
        base = {"vertical_id": "mld", "metric_key": "kpi_csi", "value": 9, "status": "ok"}
        base.update(kw)
        return base

    async def bad(label, cells, fragment, user=MD, period="2026-08"):
        try:
            await T.put_entries(M.EntriesIn(period=period, cells=cells), None, user)
            check(f"{label} -> refused", False)
        except Exception as e:
            detail = getattr(e, "detail", {})
            errs = detail.get("errors", []) if isinstance(detail, dict) else [str(detail)]
            check(f"{label} -> 422 '{fragment}'", getattr(e, "status_code", 0) == 422
                  and any(fragment in x for x in errs))

    await bad("negative value", [one(value=-1)], "negative")
    await bad("OK without a value", [one(value=None)], "value is required")
    await bad("unknown metric", [one(metric_key="ghost")], "unknown or inactive metric")
    await bad("unknown vertical", [one(vertical_id="xyz")], "unknown or inactive vertical")
    await bad("metric not applicable to the vertical", [one(metric_key="dept_marketing", vertical_id="mld")], "does not apply")
    await bad("company metric given a vertical", [one(metric_key="drm_it")], "company-wide")
    await bad("same cell twice", [one(), one(value=8)], "twice")
    await bad("override without a reason", [one(metric_key="cola_culture", value=70)], "needs a reason")
    await bad("unknown status", [one(status="maybe")], "unknown status")
    store_before = len(store["tpsc_values"].docs)
    await bad("one bad cell stops the good ones", [one(), one(vertical_id="cbl", value=-5)], "negative")
    check("…and nothing was written", len(store["tpsc_values"].docs) == store_before)
    r = await T.put_entries(M.EntriesIn(period="2026-08", cells=[one(metric_key="kpi_cost", value=20.37)]), None, MD)
    check("above max is saved with a warning (no 'capped': the workbook config turns cap off for Cost)",
          r["saved"] == 1 and "above the maximum" in r["warnings"][0] and "capped" not in r["warnings"][0])
    r = await T.put_entries(M.EntriesIn(period="2026-08", cells=[one(metric_key="kpi_tei", value=12)]), None, MD)
    check("a capped metric above max says it will be capped", "will be capped" in r["warnings"][0])
    g = await T.get_entries("2026-08", None, MD)
    stamp = next(c for c in g["cells"] if c["metric_key"] == "kpi_cost" and c["vertical_id"] == "mld")["updated_at"]
    await T.put_entries(M.EntriesIn(period="2026-08", cells=[one(metric_key="kpi_cost", value=19, expected_updated_at=stamp)]), None, MD)
    await bad("stale expected_updated_at", [one(metric_key="kpi_cost", value=18, expected_updated_at=stamp)], "someone else")
    try:
        M.EntriesIn(period="2026-08", cells=[])
        check("an empty batch is refused by the model", False)
    except Exception:
        check("an empty batch is refused by the model", True)

    section("Clearing an override hands the cell back to the module")
    await T.put_entries(M.EntriesIn(period="2026-08", cells=[one(metric_key="cola_culture", value=70, note="HR review")]), None, MD)
    await T.put_entries(M.EntriesIn(period="2026-08", cells=[one(metric_key="cola_culture", value=None, status="pending")]), None, MD)
    c = next(c for c in (await T.get_entries("2026-08", None, MD))["cells"]
             if c["metric_key"] == "cola_culture" and c["vertical_id"] == "mld")
    check("override cleared: origin auto, pending until the module supplies a value",
          c["origin"] == "auto" and c["status"] == "pending" and c["value"] is None)

    section("Assigned entry user")
    g = await T.get_entries("2026-08", None, TRAINER)
    check("sees only the metric assigned to them, in every vertical",
          {m["key"] for m in g["metrics"]} == {"team_development"} and len(g["cells"]) == 3)
    check("…and may edit it", g["metrics"][0]["editable"])
    r = await T.put_entries(M.EntriesIn(period="2026-08", cells=[one(metric_key="team_development", value=80)]), None, TRAINER)
    check("saves their metric", r["saved"] == 1)
    await bad("writing a metric not assigned to them", [one(metric_key="kpi_csi")], "not assigned", user=TRAINER)
    await refused("entry user opening the scorecard", T.get_scorecard(None, "2026-08", None, None, TRAINER), 403)

    section("HOD (hod_visibility own_vertical)")
    g = await T.get_entries("2026-06", None, HOD)
    check("HOD grid shows only MLD and company-wide cells",
          {c["vertical_id"] for c in g["cells"]} == {"mld", None} and [v["id"] for v in g["verticals"]] == ["mld"])
    check("…read-only", not any(m["editable"] for m in g["metrics"]))
    sc = await T.get_scorecard(None, "2026-06", None, None, HOD)
    res = sc["months"][0]["result"]
    check("HOD scorecard: own vertical only, no company totals",
          [v["id"] for v in res["verticals"]] == ["mld"] and res["company"] is None)
    await refused("HOD saving", T.put_entries(M.EntriesIn(period="2026-06", cells=[one()]), None, HOD), 403)

    section("Months without configuration, and published months")
    g = await T.get_entries("2026-05", None, MD)
    check("a month before the configuration says so", g["config_version"] is None and g["message"])
    try:
        await T.put_entries(M.EntriesIn(period="2026-05", cells=[one()]), None, MD)
        check("saving before the configuration -> 409", False)
    except Exception as e:
        check("saving before the configuration -> 409", getattr(e, "status_code", 0) == 409)
    store["tpsc_periods"] = Coll([{"company_id": CA, "period": "2026-07", "status": M.PERIOD_PUBLISHED, "revision": 1}])
    g = await T.get_entries("2026-07", None, MD)
    check("published month: nothing editable", g["period_status"]["status"] == "published"
          and not any(m["editable"] for m in g["metrics"]))
    try:
        await T.put_entries(M.EntriesIn(period="2026-07", cells=[one()]), None, MD)
        check("saving a published month -> 409", False)
    except Exception as e:
        check("saving a published month -> 409", getattr(e, "status_code", 0) == 409)
    sc = await T.get_scorecard(None, "2026-07", None, None, MD)
    check("published month is not provisional", sc["months"][0]["provisional"] is False)

    section("Scorecard range checks")
    sc = await T.get_scorecard(None, None, "2026-06", "2026-09", MD)
    check("four months returned in order", [m["period"] for m in sc["months"]] == ["2026-06", "2026-07", "2026-08", "2026-09"])
    await refused("from after to", T.get_scorecard(None, None, "2026-09", "2026-06", MD), 422)
    await refused("more than 24 months", T.get_scorecard(None, None, "2024-01", "2026-06", MD), 422)
    await refused("no period at all", T.get_scorecard(None, None, None, None, MD), 422)

    section("Audit")
    rows = [a for a in store["tpsc_audit"].docs if a["action"] == "values_saved"]
    check("each save is audited with its changes",
          rows and rows[0]["detail"]["period"] == "2026-06" and rows[0]["changes"][0]["new"]["status"] in ("ok", "na"))

    from main import app
    paths = {r.path for r in app.routes}
    check("mounted: /api/tpsc/entries and /api/tpsc/scorecard",
          "/api/tpsc/entries" in paths and "/api/tpsc/scorecard" in paths)

    passed = sum(1 for r in results if r)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
