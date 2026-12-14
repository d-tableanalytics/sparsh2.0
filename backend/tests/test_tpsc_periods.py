"""TPSC — M6 month lifecycle: publish, lock, snapshot, reopen, republish.

In-memory collections; drives the route functions with the sample workbook's data.
Run from backend/:   PYTHONPATH=. python tests/test_tpsc_periods.py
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


async def expect(label, coro, code, fragment=None):
    try:
        await coro
        check(f"{label} -> {code}", False)
    except Exception as e:
        ok = getattr(e, "status_code", 0) == code
        if fragment:
            ok = ok and fragment in str(getattr(e, "detail", ""))
        check(f"{label} -> {code}" + (f" ('{fragment}')" if fragment else ""), ok)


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

    cfg = workbook_config()
    cfg["verticals"][0]["department_ids"] = [D_TOOL]
    cfg["rules"]["hod_visibility"] = "own_vertical"
    for m in cfg["metrics"]:
        if m["key"] == "team_development":
            m["required"] = True
            m["entry_user_ids"] = [str(TRAINER["_id"])]
    await T.save_draft(M.ConfigDraftIn(**{k: cfg[k] for k in ("verticals", "metrics", "nodes", "rules")}), None, MD)
    await T.activate_draft(M.ActivateIn(effective_from="2026-06"), None, MD)

    async def enter(month, skip=()):
        cells = [dict(c, note="Sample workbook") for c in workbook_cells(month) if c["metric_key"] not in skip]
        await T.put_entries(M.EntriesIn(period=month, cells=cells), None, MD)

    section("Publish June")
    await enter("2026-06")
    r = await T.publish_period("2026-06", M.PublishIn(), None, MD)
    check(f"June published as revision 1 with Company TPSC 66.55 (got {r['company_score']})",
          r["status"] == "published" and r["revision"] == 1 and r["company_score"] == 66.55 and not r["incomplete"])
    check("hand-entered COLA overrides survived the pre-publish sync",
          next(c for c in (await T.get_entries("2026-06", None, MD))["cells"]
               if c["metric_key"] == "cola_culture" and c["vertical_id"] == "mld")["origin"] == "override")
    await expect("publishing it again", T.publish_period("2026-06", M.PublishIn(), None, MD), 409, "already published")

    section("A published month is locked")
    one = {"vertical_id": "mld", "metric_key": "kpi_csi", "value": 1, "status": "ok"}
    await expect("saving a value", T.put_entries(M.EntriesIn(period="2026-06", cells=[one]), None, MD), 409)
    await expect("syncing", T.sync_entries("2026-06", None, MD), 409)
    await T.new_draft(M.NewDraftIn(), None, MD)
    await expect("a configuration taking effect on it", T.activate_draft(M.ActivateIn(effective_from="2026-06"), None, MD), 409)
    sc = await T.get_scorecard(None, "2026-06", None, None, MD)
    m = sc["months"][0]
    check("scorecard reads the frozen snapshot", m["source"] == "snapshot" and m["revision"] == 1
          and not m["provisional"] and m["result"]["company"]["score"] == 66.55)

    section("The snapshot does not move")
    # Something changes underneath (a stray write, a module re-run): the released number holds.
    for d in store["tpsc_values"].docs:
        if d["period"] == "2026-06" and d["metric_key"] == "drm_it":
            d["value"] = 0
    sc = await T.get_scorecard(None, "2026-06", None, None, MD)
    check("released June still reads 66.55", sc["months"][0]["result"]["company"]["score"] == 66.55)
    for d in store["tpsc_values"].docs:
        if d["period"] == "2026-06" and d["metric_key"] == "drm_it":
            d["value"] = 100

    section("Reopen, correct, republish")
    try:
        M.ReopenIn(reason="x")
        check("a reopen without a real reason is refused by the model", False)
    except Exception:
        check("a reopen without a real reason is refused by the model", True)
    await expect("reopening a month that is not published",
                 T.reopen_period("2026-07", M.ReopenIn(reason="typo fix"), None, MD), 409)
    r = await T.reopen_period("2026-06", M.ReopenIn(reason="IT DRM score corrected"), None, MD)
    check("June reopened", r["status"] == "open" and r["revision"] == 1)
    await T.put_entries(M.EntriesIn(period="2026-06", cells=[
        {"vertical_id": None, "metric_key": "drm_it", "value": 84, "status": "ok"}]), None, MD)
    sc = await T.get_scorecard(None, "2026-06", None, None, MD)
    live = sc["months"][0]["result"]["company"]["score"]
    check(f"while open, the scorecard is live and provisional (66.55 -> 65.55, got {live})",
          sc["months"][0]["source"] == "live" and sc["months"][0]["provisional"] and live == 65.55)
    r = await T.publish_period("2026-06", M.PublishIn(), None, MD)
    check("republished as revision 2", r["revision"] == 2 and r["company_score"] == 65.55)
    snaps = (await T.get_snapshots("2026-06", None, MD))["snapshots"]
    check("both revisions kept, newest first, each with its own score",
          [(s["revision"], s["company_score"]) for s in snaps] == [(2, 65.55), (1, 66.55)])
    s1 = await T.get_snapshot("2026-06", 1, None, MD)
    check("revision 1 still holds the old IT value and configuration version",
          next(c for c in s1["values"] if c["metric_key"] == "drm_it")["value"] == 100 and s1["config_version"] == 1)
    check("snapshot carries the frozen configuration", s1["config"]["rules"]["company_method"] == "flat_rows"
          and len(s1["config"]["metrics"]) == len(cfg["metrics"]))
    await expect("a revision that does not exist", T.get_snapshot("2026-06", 9, None, MD), 404)

    section("Required values")
    await enter("2026-07", skip=("team_development",))
    r = None
    try:
        await T.publish_period("2026-07", M.PublishIn(), None, MD)
        check("publishing with required training pending -> 422", False)
    except Exception as e:
        detail = getattr(e, "detail", {})
        check("publishing with required training pending -> 422 listing the 3 cells",
              getattr(e, "status_code", 0) == 422 and len(detail.get("missing", [])) == 3
              and {x["vertical"] for x in detail["missing"]} == {"MLD", "CBL", "SPM"})
    await expect("allow_incomplete without a reason",
                 T.publish_period("2026-07", M.PublishIn(allow_incomplete=True), None, MD), 422, "reason")
    r = await T.publish_period("2026-07", M.PublishIn(allow_incomplete=True, reason="Training data due next week"), None, MD)
    check("published as incomplete with the reason recorded", r["incomplete"] and len(r["missing"]) == 3)
    snap = (await T.get_snapshots("2026-07", None, MD))["snapshots"][0]
    check("snapshot records it was incomplete and why", snap["incomplete"] and snap["reason"] == "Training data due next week")
    await enter("2026-09")
    r = await T.publish_period("2026-09", M.PublishIn(), None, MD)
    check(f"September: training marked NA counts as answered -> complete (Company 73.19, got {r['company_score']})",
          not r["incomplete"] and r["company_score"] == 73.19)
    await expect("a month with no configuration", T.publish_period("2026-05", M.PublishIn(), None, MD), 409)
    await expect("malformed month", T.publish_period("jun26", M.PublishIn(), None, MD), 422)

    section("Periods list")
    ps = (await T.get_periods(None, MD))["periods"]
    check("newest first with status, revision, completeness and reopen count",
          [(p["period"], p["status"], p["revision"], p["incomplete"], p["reopened"]) for p in ps]
          == [("2026-09", "published", 1, False, 0), ("2026-07", "published", 1, True, 0),
              ("2026-06", "published", 2, False, 1)])

    section("Who may publish, and what others see")
    await expect("entry user publishing", T.publish_period("2026-08", M.PublishIn(), None, TRAINER), 403)
    await expect("HOD publishing", T.publish_period("2026-08", M.PublishIn(), None, HOD), 403)
    await expect("HOD reopening", T.reopen_period("2026-06", M.ReopenIn(reason="please reopen"), None, HOD), 403)
    await expect("HOD reading snapshots", T.get_snapshots("2026-06", None, HOD), 403)
    sc = await T.get_scorecard(None, "2026-06", None, None, HOD)
    res = sc["months"][0]["result"]
    check("HOD sees the frozen result filtered to their vertical, without company totals",
          sc["months"][0]["source"] == "snapshot" and [v["id"] for v in res["verticals"]] == ["mld"]
          and res["company"] is None)
    ps = (await T.get_periods(None, HOD))["periods"]
    check("HOD can list month statuses", len(ps) == 3)

    section("Audit")
    actions = [a["action"] for a in store["tpsc_audit"].docs]
    check("publishes and the reopen audited", actions.count("period_published") == 4 and actions.count("period_reopened") == 1)
    reo = next(a for a in store["tpsc_audit"].docs if a["action"] == "period_reopened")
    check("reopen audit keeps the reason", reo["detail"]["reason"] == "IT DRM score corrected")

    from main import app
    paths = {r.path for r in app.routes}
    for p in ("/api/tpsc/periods", "/api/tpsc/periods/{period}/publish", "/api/tpsc/periods/{period}/reopen",
              "/api/tpsc/periods/{period}/snapshots", "/api/tpsc/periods/{period}/snapshots/{revision}"):
        check(f"mounted: {p}", p in paths)

    passed = sum(1 for r in results if r)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
