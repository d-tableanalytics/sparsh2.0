"""TPSC — M1 foundation: company flag, access flags, company scoping, config resolution.

Self-contained: in-memory collections.
Run from backend/:   PYTHONPATH=. python tests/test_tpsc_access.py
"""
import asyncio
import os as _os
import sys

from bson import ObjectId

from app.services.hrms.tests.test_phase2_employee import check, results, section

sys.path.insert(0, _os.path.dirname(__file__))
from test_inter_department_feedback import Coll, refused  # noqa: E402


def _person(cid, name, **kw):
    return {"_id": ObjectId(), "company_id": cid, "role": "clientuser", "full_name": name,
            "email": f"{name.lower().replace(' ', '.')}@co.test", "is_active": True, **kw}


async def main():
    import app.db.mongodb as mongo
    store = {}
    mongo.get_collection = lambda name: store.setdefault(name, Coll())
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "get_collection"):
            mod.get_collection = mongo.get_collection

    import app.utils.tpsc_access as A
    import app.services.tpsc_config_service as CS
    import app.services.tpsc_audit as AU
    from app.models import tpsc as M
    for mod in (A, CS, AU):
        mod.get_collection = mongo.get_collection

    CA, CB, CC = str(ObjectId()), str(ObjectId()), str(ObjectId())
    store["companies"] = Coll([
        {"_id": ObjectId(CA), "name": "Alpha Co", "tpsc_enabled": True},
        {"_id": ObjectId(CB), "name": "Beta Co", "tpsc_enabled": True},
        {"_id": ObjectId(CC), "name": "Gamma Co"},  # flag missing -> OFF
    ])
    D_TOOL, D_QA, D_HR = str(ObjectId()), str(ObjectId()), str(ObjectId())

    SUPER = {"_id": ObjectId(), "role": "superadmin", "full_name": "Sparsh Admin"}
    ADMIN = {"_id": ObjectId(), "role": "admin", "full_name": "Sparsh Ops"}
    COACH = {"_id": ObjectId(), "role": "coach", "full_name": "A Coach"}
    CLIENTADMIN = _person(CA, "Client Admin", role="clientadmin")
    MD = _person(CA, "Md Alpha", governance_role="MD")
    HOD_TOOL = _person(CA, "Tool Head", governance_role="HOD", department_id=D_TOOL)
    HOD_HR = _person(CA, "Hr Head", governance_role="HOD", department_id=D_HR)
    ENTRY = _person(CA, "Trainer", governance_role="HR")
    EMP = _person(CA, "Worker")
    MD_C = _person(CC, "Md Gamma", governance_role="MD")
    ORPHAN = {"_id": ObjectId(), "role": "clientadmin", "full_name": "No Company"}

    section("Model helpers")
    check("valid period 2026-07", M.valid_period("2026-07"))
    check("invalid period 2026-13", not M.valid_period("2026-13"))
    check("invalid legacy period jul26", not M.valid_period("jul26"))
    check("every index names a known collection",
          all(c.startswith("tpsc_") for c, _k, _o in M.TPSC_INDEXES))
    check("value cell is unique on (company, period, vertical, metric)",
          any(o.get("unique") and [k for k, _ in keys] == ["company_id", "period", "vertical_id", "metric_key"]
              for _c, keys, o in M.TPSC_INDEXES))

    section("Company flag")
    check("enabled company reads ON", await A.is_tpsc_enabled(CA))
    check("missing flag reads OFF", not await A.is_tpsc_enabled(CC))
    check("bad id reads OFF", not await A.is_tpsc_enabled("not-an-id"))
    check("enabled id list", await A.tpsc_enabled_company_ids() == {CA, CB})

    section("Company scoping")
    check("client user pinned to own company even when asking for another",
          A.resolve_company(MD, CB) == CA)
    check("staff acts on the company it names", A.resolve_company(SUPER, CB) == CB)
    for label, user, cid, code in (
            ("staff without company_id", SUPER, None, 400),
            ("staff with malformed company_id", ADMIN, "xyz", 400),
            ("client without a company", ORPHAN, None, 400),
            ("coach role", COACH, CA, 403)):
        try:
            A.resolve_company(user, cid)
            check(f"{label} -> refused", False)
        except Exception as e:
            check(f"{label} -> refused ({code})", getattr(e, "status_code", None) == code)

    section("Access flags without any configuration")
    f = await A.access_flags(SUPER)
    check("staff without a company sees the module", f["can_view"] and f["is_staff"] and f["company_id"] is None)
    f = await A.access_flags(ADMIN, CC)
    check("staff can set up a disabled company", f["can_configure"] and f["enabled"] is False)
    f = await A.access_flags(CLIENTADMIN)
    check("clientadmin is MD-level: view/configure/enter/publish",
          f["is_md"] and f["can_view"] and f["can_configure"] and f["can_enter"] and f["can_publish"])
    check("clientadmin cannot manage global templates", not f["can_manage_templates"])
    f = await A.access_flags(MD, CB)
    check("governance MD is MD-level and pinned to own company", f["is_md"] and f["company_id"] == CA)
    f = await A.access_flags(EMP)
    check("ordinary employee has no access", not any(f[c] for c in A.CAPABILITIES))
    f = await A.access_flags(HOD_TOOL)
    check("HOD sees nothing by default (hod_visibility none)", not f["can_view"])
    f = await A.access_flags(MD_C)
    check("MD of a disabled company has no access", not f["can_view"] and f["enabled"] is False)
    f = await A.access_flags(COACH, CA)
    check("coach role has no access", not f["can_view"])

    section("Config resolution by period")
    V_MLD, V_SPM = "v-mld", "v-spm"
    base = {"company_id": CA, "nodes": [], "metrics": [
        {"key": "training", "active": True, "entry_user_ids": [str(ENTRY["_id"])]},
        {"key": "old_metric", "active": False, "entry_user_ids": [str(EMP["_id"])]},
    ]}
    store["tpsc_configs"] = Coll([
        {**base, "version": 1, "status": M.CONFIG_SUPERSEDED, "effective_from": "2026-06",
         "verticals": [{"id": V_MLD, "active": True, "department_ids": [D_TOOL]}],
         "rules": {"hod_visibility": "own_vertical"}},
        {**base, "version": 2, "status": M.CONFIG_ACTIVE, "effective_from": "2026-09",
         "verticals": [{"id": V_MLD, "active": True, "department_ids": [D_TOOL, D_QA]},
                       {"id": V_SPM, "active": True, "department_ids": [D_TOOL]}],
         "rules": {"hod_visibility": "own_vertical", "client_can_configure": False}},
        {**base, "version": 3, "status": M.CONFIG_DRAFT, "effective_from": "2026-05",
         "verticals": [], "rules": {}},
        {**base, "company_id": CB, "version": 1, "status": M.CONFIG_ACTIVE,
         "effective_from": "2026-01", "verticals": [], "rules": {}},
    ])
    check("current = active version", (await CS.config_for_period(CA))["version"] == 2)
    check("Jul 2026 -> v1 (superseded still governs its months)",
          (await CS.config_for_period(CA, "2026-07"))["version"] == 1)
    check("Oct 2026 -> v2", (await CS.config_for_period(CA, "2026-10"))["version"] == 2)
    check("May 2026 -> none (a draft never governs)", await CS.config_for_period(CA, "2026-05") is None)
    check("other company's config never leaks",
          (await CS.config_for_period(CB, "2026-07"))["company_id"] == CB)
    try:
        await CS.config_for_period(CA, "jul26")
        check("malformed period refused", False)
    except ValueError:
        check("malformed period refused", True)

    section("Access flags driven by the active configuration")
    f = await A.access_flags(ENTRY)
    check("assigned entry user may enter and view", f["can_enter"] and f["can_view"]
          and f["assigned_metrics"] == ["training"])
    check("assigned entry user may not publish or configure",
          not f["can_publish"] and not f["can_configure"])
    f = await A.access_flags(EMP)
    check("assignment on an inactive metric grants nothing", not f["can_enter"])
    f = await A.access_flags(HOD_TOOL)
    check("HOD sees the verticals containing their department (own_vertical)",
          f["can_view"] and sorted(f["visible_verticals"]) == sorted([V_MLD, V_SPM]))
    check("HOD still cannot enter or publish", not f["can_enter"] and not f["can_publish"])
    f = await A.access_flags(HOD_HR)
    check("HOD of a department in no vertical sees nothing", not f["can_view"])
    f = await A.access_flags(CLIENTADMIN)
    check("client_can_configure=false removes MD configuration", not f["can_configure"] and f["can_publish"])

    section("require()")
    check("MD passes can_publish", (await A.require(MD, None, "can_publish"))["company_id"] == CA)
    await refused("HOD asking can_enter", A.require(HOD_TOOL, None, "can_enter"), 403)
    await refused("client of disabled company", A.require(MD_C, None, "can_view"), 403)
    await refused("staff without company_id", A.require(SUPER, None, "can_view"), 400)
    check("staff passes on a disabled company", (await A.require(SUPER, CC, "can_configure"))["company_id"] == CC)
    try:
        await A.require(MD, None, "can_fly")
        check("unknown capability is a programming error", False)
    except ValueError:
        check("unknown capability is a programming error", True)

    section("Audit")
    await AU.audit(CA, MD, "test_action", "company", {"x": 1})
    rows = store["tpsc_audit"].docs
    check("audit row written with company and actor",
          len(rows) == 1 and rows[0]["company_id"] == CA and rows[0]["actor"]["name"] == "Md Alpha")

    section("Route and response model wiring")
    from app.models.user import UserResponse
    check("tpsc_enabled declared on UserResponse", "tpsc_enabled" in UserResponse.model_fields)
    from app.models.company import CompanyBase
    check("tpsc_enabled defaults OFF on companies", CompanyBase.model_fields["tpsc_enabled"].default is False)
    from main import app
    paths = {r.path for r in app.routes}
    check("GET /api/tpsc/access mounted", "/api/tpsc/access" in paths)
    check("PATCH /api/companies/{company_id}/tpsc-access mounted",
          "/api/companies/{company_id}/tpsc-access" in paths)

    passed = sum(1 for r in results if r)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
