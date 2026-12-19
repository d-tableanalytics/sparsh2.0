"""TPSC — M5 source adapters and sync: COLA forms and Leadership by vertical.

People reach a vertical through department_id. Culture/Ownership/Accountability ratings are
pooled per vertical with the TPMS formula; Leadership uses published, frozen cycle scores
with an anonymity floor. Sync fills auto cells and never overwrites an override.
In-memory collections; drives the route functions.
Run from backend/:   PYTHONPATH=. python tests/test_tpsc_sources.py
"""
import asyncio
import json
import os as _os
import sys

from bson import ObjectId

from app.services.hrms.tests.test_phase2_employee import check, results, section

sys.path.insert(0, _os.path.dirname(__file__))
from test_inter_department_feedback import Coll, refused  # noqa: E402


def _person(cid, name, **kw):
    return {"_id": ObjectId(), "company_id": cid, "role": "clientuser", "full_name": name,
            "email": f"{name.lower().replace(' ', '.')}@co.test", "is_active": True, **kw}


def near(a, b, tol=0.006):
    return a is not None and abs(a - b) <= tol


async def main():
    import app.db.mongodb as mongo
    store = {}
    mongo.get_collection = lambda name: store.setdefault(name, Coll())
    import app.routes.tpsc as T
    import app.services.irm_service as IRM
    import app.services.form_ratings as FR
    import app.services.tpsc_sources as S
    from app.models import tpsc as M
    from app.services import tpsc_defaults as D
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "get_collection"):
            mod.get_collection = mongo.get_collection

    CA = str(ObjectId())
    store["companies"] = Coll([{"_id": ObjectId(CA), "name": "Alpha Co", "tpsc_enabled": True}])
    D_TOOL, D_QA, D_MKT = (str(ObjectId()) for _ in range(3))
    store["hrms_departments"] = Coll([{"_id": ObjectId(i), "company_id": CA, "name": n, "active": True}
                                      for n, i in (("Tool Room", D_TOOL), ("Quality", D_QA), ("Marketing", D_MKT))])
    MD = _person(CA, "Md Alpha", role="clientadmin")
    HOD = _person(CA, "Tool Head", governance_role="HOD", department_id=D_TOOL)
    TRAINER = _person(CA, "Trainer", governance_role="HR")
    P1 = _person(CA, "P One", department_id=D_TOOL)
    P2 = _person(CA, "P Two", department_id=D_TOOL)
    P3 = _person(CA, "P Three", department_id=D_QA)
    P4 = _person(CA, "P Four", department_id=D_MKT)
    P5 = _person(CA, "P Five")                                         # no department
    P6 = _person(CA, "P Six", department_id=D_MKT, employee_id="EMP6")  # rated by employee id
    # Leaders: four in MLD departments (one has since left), one in Marketing.
    L = [_person(CA, f"Leader {i}", department_id=d) for i, d in enumerate((D_TOOL, D_TOOL, D_QA))]
    LEFT = _person(CA, "Leader Gone", department_id=D_QA, is_active=False)
    L_MKT = _person(CA, "Leader Mkt", department_id=D_MKT)
    store["learners"] = Coll([MD, HOD, TRAINER, P1, P2, P3, P4, P5, P6, *L, LEFT, L_MKT])

    pid = lambda u: str(u["_id"])  # noqa: E731
    store["tpms_culture"] = Coll([
        {"company_id": CA, "period": "2026-08", "hod_id": "h1", "ratings": {
            "C1": {pid(P1): {"rating": 4}, pid(P2): {"rating": 5}, pid(P5): {"rating": 3}},
            "C2": {pid(P1): {"rating": 3}, "EMP6": {"rating": 2}}}},
        # Legacy period spelling must be read too.
        {"company_id": CA, "period": "aug26", "hod_id": "h2", "ratings": {"C1": {pid(P3): {"rating": 5}}}},
        # Another company's ratings never count.
        {"company_id": str(ObjectId()), "period": "2026-08", "hod_id": "x",
         "ratings": {"C1": {pid(P1): {"rating": 0}}}},
    ])
    store["tpms_leadership_cycles"] = Coll([
        {"company_id": CA, "cycle": "2026-C4", "status": "published"},   # Jul-Aug
        {"company_id": CA, "cycle": "2026-C5", "status": "computed"},    # Sep-Oct, not yet released
    ])
    store["tpms_leadership_scores"] = Coll(
        [{"company_id": CA, "cycle": "2026-C4", "subject_id": pid(u), "leadership_score": s}
         for u, s in zip([*L, LEFT, L_MKT], (60, 70, 80, 90, 50))]
        + [{"company_id": CA, "cycle": "2026-C4", "subject_id": pid(P1), "leadership_score": None}]
        + [{"company_id": CA, "cycle": "2026-C5", "subject_id": pid(L[0]), "leadership_score": 99}])

    section("Shared form helper")
    check("IRM reads ratings through the shared helper", IRM._form_totals is FR.form_totals)

    section("Configuration")
    cfg = D.default_structure()
    cfg["verticals"] = [
        {"id": "mld", "code": "MLD", "name": "MLD", "order": 0, "active": True, "department_ids": [D_TOOL, D_QA]},
        {"id": "spm", "code": "SPM", "name": "SPM", "order": 1, "active": True, "department_ids": [D_MKT]},
    ]
    cfg["rules"]["hod_visibility"] = "own_vertical"
    cfg["metrics"] += [
        # Not in the tree (warnings only): a company-wide pooled culture score, and a broken one.
        dict(cfg["metrics"][6], key="culture_company", label="Culture (company)", scope="company"),
        dict(cfg["metrics"][6], key="culture_bad", label="Broken", source={"type": "cola_forms", "params": {"form_type": "bogus"}}),
    ]
    for m in cfg["metrics"]:
        if m["key"] == "team_development":
            m["entry_user_ids"] = [pid(TRAINER)]
    r = await T.save_draft(M.ConfigDraftIn(**{k: cfg[k] for k in ("verticals", "metrics", "nodes", "rules")}), None, MD)
    check("configuration valid", r["validation"]["valid"])
    await T.activate_draft(M.ActivateIn(effective_from="2026-07"), None, MD)

    section("Sync August")
    rep = await T.sync_entries("2026-08", None, MD)
    by = {m["metric_key"]: m for m in rep["metrics"]}
    check("every module-fed metric is reported",
          set(by) == {"cola_leadership", "cola_culture", "cola_ownership", "cola_accountability",
                      "culture_company", "culture_bad"})
    check("a broken adapter is reported, the others still ran",
          by["culture_bad"]["error"] and "form_type" in by["culture_bad"]["error"] and by["cola_culture"]["ok"] == 2)
    g = await T.get_entries("2026-08", None, MD)
    cell = lambda k, v: next(c for c in g["cells"] if c["metric_key"] == k and c["vertical_id"] == v)  # noqa: E731

    c = cell("cola_culture", "mld")
    check(f"Culture MLD = (4+5+3+5)/(4×5) = 85.0 (got {c['value']})", near(c["value"], 85.0)
          and c["status"] == "ok" and c["origin"] == "auto")
    # MLD's departments hold P1, P2, P3, the Tool Room HOD and three active leaders: 7 people,
    # 3 of them rated (P3 only through the legacy "aug26" document).
    check("MLD coverage 3 of 7 rated, legacy period spelling included",
          c["auto_detail"]["members"] == 7 and c["auto_detail"]["rated"] == 3 and c["auto_detail"]["coverage"] == 42.9)
    check("a rated person in no vertical is counted as unmapped", c["auto_detail"]["unmapped_rated"] == 1)
    c = cell("cola_culture", "spm")
    check(f"Culture SPM = 2/5 = 40.0 via employee-id alias, 1 of 3 rated (got {c['value']})",
          near(c["value"], 40.0) and c["auto_detail"]["members"] == 3 and c["auto_detail"]["coverage"] == 33.3)
    c = next(x for x in g["cells"] if x["metric_key"] == "culture_company")
    check(f"company-wide pooled culture = 22/30 = 73.33 (got {c['value']})", near(c["value"], 73.33))
    c = cell("cola_ownership", "mld")
    check("no ownership ratings -> pending (no_ratings), not 0",
          c["status"] == "pending" and c["value"] is None and c["auto_detail"]["reason"] == "no_ratings")

    c = cell("cola_leadership", "mld")
    check(f"Leadership MLD = mean(60,70,80,90) = 75.0, a leader who left still counts (got {c['value']})",
          near(c["value"], 75.0) and c["auto_detail"]["leaders"] == 4 and c["auto_detail"]["cycle"] == "2026-C4")
    c = cell("cola_leadership", "spm")
    check("one leader in SPM is below the anonymity floor -> NA",
          c["status"] == "na" and c["value"] is None and c["auto_detail"]["reason"] == "anonymity_floor")
    check("leadership detail never names a leader",
          all(pid(u) not in json.dumps(x["auto_detail"]) for u in [*L, LEFT, L_MKT]
              for x in g["cells"] if x["metric_key"] == "cola_leadership"))

    sc = await T.get_scorecard(None, "2026-08", None, None, MD)
    mld = sc["months"][0]["result"]["verticals"][0]["results"]
    check(f"MLD COLA = mean(Leadership 75, Culture 85) = 80.0 (got {mld['cola']['value']})",
          near(mld["cola"]["value"], 80.0) and mld["cola"]["available"] == 2)

    section("Leadership month mapping")
    await T.sync_entries("2026-07", None, MD)
    c = next(x for x in (await T.get_entries("2026-07", None, MD))["cells"]
             if x["metric_key"] == "cola_leadership" and x["vertical_id"] == "mld")
    check("both_months: July carries the Jul-Aug cycle", near(c["value"], 75.0))
    await T.sync_entries("2026-09", None, MD)
    c = next(x for x in (await T.get_entries("2026-09", None, MD))["cells"]
             if x["metric_key"] == "cola_leadership" and x["vertical_id"] == "mld")
    check("a computed but unpublished cycle stays pending (HR still reviewing)",
          c["status"] == "pending" and c["auto_detail"]["reason"] == "cycle_not_published")
    ctx = S.SourceContext(company_id=CA, period="2026-07", verticals=cfg["verticals"],
                          rules={"leadership": {"month_mapping": "closing_month", "min_leaders": 3}},
                          targets=["mld"])
    r = await S.fetch_leadership(ctx, {})
    check("closing_month: July (opening month) is NA", r["mld"]["status"] == "na"
          and r["mld"]["detail"]["reason"] == "not_cycle_closing_month")
    ctx.period = "2026-08"
    check("closing_month: August carries it", near((await S.fetch_leadership(ctx, {}))["mld"]["value"], 75.0))
    ctx.rules = {"leadership": {"min_leaders": 5}}
    check("min_leaders 5 hides MLD's four", (await S.fetch_leadership(ctx, {}))["mld"]["status"] == "na")

    section("Overrides survive a sync")
    await T.put_entries(M.EntriesIn(period="2026-08", cells=[
        {"vertical_id": "mld", "metric_key": "cola_culture", "value": 90, "status": "ok", "note": "HR calibration"}]), None, MD)
    store["tpms_culture"].docs.append({"company_id": CA, "period": "2026-08", "hod_id": "h3",
                                       "ratings": {"C3": {pid(P2): {"rating": 0}}}})
    rep = await T.sync_entries("2026-08", None, MD)
    c = next(x for x in (await T.get_entries("2026-08", None, MD))["cells"]
             if x["metric_key"] == "cola_culture" and x["vertical_id"] == "mld")
    check("override keeps its value and reason", c["value"] == 90 and c["origin"] == "override" and c["note"] == "HR calibration")
    check(f"…while the fresh module value sits beside it: 17/25 = 68.0 (got {c['auto_value']})", near(c["auto_value"], 68.0))
    check("sync reports the override it kept", rep["totals"]["overrides_kept"] == 1)
    await T.put_entries(M.EntriesIn(period="2026-08", cells=[
        {"vertical_id": "mld", "metric_key": "cola_culture", "status": "pending"}]), None, MD)
    c = next(x for x in (await T.get_entries("2026-08", None, MD))["cells"]
             if x["metric_key"] == "cola_culture" and x["vertical_id"] == "mld")
    check("clearing the override restores the module value", near(c["value"], 68.0)
          and c["status"] == "ok" and c["origin"] == "auto")

    section("Who may sync, and when")
    await refused("assigned entry user syncing", T.sync_entries("2026-08", None, TRAINER), 403)
    await refused("HOD syncing", T.sync_entries("2026-08", None, HOD), 403)
    await refused("a month before the configuration", T.sync_entries("2026-06", None, MD), 409)
    store["tpsc_periods"] = Coll([{"company_id": CA, "period": "2026-08", "status": M.PERIOD_PUBLISHED}])
    await refused("a published month", T.sync_entries("2026-08", None, MD), 409)
    await refused("malformed period", T.sync_entries("aug26", None, MD), 422)
    rows = [a for a in store["tpsc_audit"].docs if a["action"] == "values_synced"]
    check("sync audited with totals and failing metrics",
          rows and rows[0]["detail"]["errors"] == ["culture_bad"] and rows[0]["detail"]["ok"] >= 4)

    from main import app
    check("mounted: POST /api/tpsc/entries/sync", "/api/tpsc/entries/sync" in {r.path for r in app.routes})

    passed = sum(1 for r in results if r)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
