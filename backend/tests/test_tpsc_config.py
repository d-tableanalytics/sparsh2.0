"""TPSC — M3 configuration: drafts, validation, activation, versions, copy-from, templates.

Drives the route functions directly (so request bodies are parsed by the real Pydantic
models and access is enforced exactly as over HTTP), on in-memory collections.
Run from backend/:   PYTHONPATH=. python tests/test_tpsc_config.py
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
    import app.routes.tpsc as T  # noqa: F401  (imports every module it uses)
    import app.services.tpsc_config_service as CS
    import app.services.tpsc_engine as E
    from app.models import tpsc as M
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "get_collection"):
            mod.get_collection = mongo.get_collection

    CA, CB = str(ObjectId()), str(ObjectId())
    store["companies"] = Coll([{"_id": ObjectId(CA), "name": "Alpha Co", "tpsc_enabled": True},
                               {"_id": ObjectId(CB), "name": "Beta Co", "tpsc_enabled": True}])
    A = {n: str(ObjectId()) for n in ("Tool Room", "Production", "Quality", "Marketing")}
    B = {n: str(ObjectId()) for n in ("Tool Room", "Production", "Marketing")}  # no Quality
    store["hrms_departments"] = Coll(
        [{"_id": ObjectId(i), "company_id": CA, "name": n, "active": True} for n, i in A.items()]
        + [{"_id": ObjectId(i), "company_id": CB, "name": n, "active": True} for n, i in B.items()])

    SUPER = {"_id": ObjectId(), "role": "superadmin", "full_name": "Sparsh Admin"}
    MD = _person(CA, "Md Alpha", role="clientadmin")
    MD_B = _person(CB, "Md Beta", role="clientadmin")
    HOD = _person(CA, "Tool Head", governance_role="HOD", department_id=A["Tool Room"])
    TRAINER = _person(CA, "Trainer", governance_role="HR")
    OUTSIDER = _person(CB, "Beta Trainer", governance_role="HR")
    store["learners"] = Coll([MD, MD_B, HOD, TRAINER, OUTSIDER])

    def body(draft, **changes):
        """A ConfigDraftIn built from a draft payload, with fields replaced."""
        d = {k: draft[k] for k in ("verticals", "metrics", "nodes", "rules")}
        d.update(changes)
        return M.ConfigDraftIn(**d)

    section("Drafts")
    r = await T.get_draft(None, MD)
    check("no draft at first", r["draft"] is None)
    r = await T.new_draft(M.NewDraftIn(), None, MD)
    d = r["draft"]
    check("draft from 'active' falls back to the default structure",
          d["origin"] == "default" and d["version"] == 1 and d["status"] == M.CONFIG_DRAFT)
    check("default draft carries the 13 default metrics and 5 nodes",
          len(d["metrics"]) == 13 and len(d["nodes"]) == 5)
    check("default draft validates with only a 'no vertical' warning",
          r["validation"]["valid"] and any("No active vertical" in w for w in r["validation"]["warnings"]))
    await refused("second draft without replace", T.new_draft(M.NewDraftIn(), None, MD), 409)
    r = await T.new_draft(M.NewDraftIn(source="default", replace=True), None, MD)
    check("replace=true gives a fresh draft", r["draft"]["status"] == M.CONFIG_DRAFT)
    check("only one draft is ever stored",
          len([x for x in store["tpsc_configs"].docs if x["status"] == M.CONFIG_DRAFT]) == 1)

    section("Saving a draft")
    d = r["draft"]
    verticals = [
        {"code": "mld", "name": " MLD ", "order": 0, "department_ids": [A["Tool Room"], A["Quality"], A["Quality"]]},
        {"code": "SPM", "name": "SPM", "order": 1, "department_ids": [A["Tool Room"], A["Marketing"]]},
    ]
    r = await T.save_draft(body(d, verticals=verticals, expected_updated_at=d["updated_at"]), None, MD)
    d = r["draft"]
    v_ids = [v["id"] for v in d["verticals"]]
    check("vertical ids generated", all(v_ids) and len(set(v_ids)) == 2)
    check("vertical code upper-cased and name trimmed",
          d["verticals"][0]["code"] == "MLD" and d["verticals"][0]["name"] == "MLD")
    check("duplicate department ids collapsed", len(d["verticals"][0]["department_ids"]) == 2)
    check("a department in two verticals is a warning",
          any("several verticals" in w for w in r["validation"]["warnings"]))
    await refused("stale expected_updated_at",
                  T.save_draft(body(d, expected_updated_at="2000-01-01T00:00:00"), None, MD), 409)

    metrics = d["metrics"] + [
        {"key": "dept_tool_room", "label": "Tool Room", "department_id": A["Tool Room"],
         "applies_to": v_ids, "entry_user_ids": [str(TRAINER["_id"])]},
        {"key": "dept_quality", "label": "Quality", "department_id": A["Quality"], "applies_to": [v_ids[0]]},
    ]
    for m in metrics:
        if m["key"] == "drm_it":
            m["applies_to"] = [v_ids[0]]  # company-scope must apply to all -> normalised
    nodes = d["nodes"]
    other = next(n for n in nodes if n["key"] == "other")
    other["children"] = ["team_development", "dept_tool_room", "dept_quality", "drm_accounts", "drm_hr", "drm_it"]
    r = await T.save_draft(body(d, metrics=metrics, nodes=nodes, rules={"company_method": "flat_rows"}), None, MD)
    d = r["draft"]
    check("draft with departments is valid", r["validation"]["valid"])
    check("company-scope metric forced to apply to all",
          next(m for m in d["metrics"] if m["key"] == "drm_it")["applies_to"] == "all")
    check("omitted rules fall back to defaults",
          d["rules"]["root"] == "tpsc" and d["rules"]["leadership"]["min_leaders"] == 3
          and d["rules"]["flat_rows"])

    section("Company reference checks")
    bad_v = [dict(verticals[0], department_ids=[B["Tool Room"]]), verticals[1]]
    r = await T.save_draft(body(d, verticals=[dict(v, id=i) for v, i in zip(bad_v, v_ids)]), None, MD)
    check("a department from another company is an error (draft still saved)",
          not r["validation"]["valid"] and any("not in this company" in e for e in r["validation"]["errors"]))
    await refused("activating a draft with errors",
                  T.activate_draft(M.ActivateIn(effective_from="2026-06"), None, MD), 422)
    bad_m = [dict(m, entry_user_ids=[str(OUTSIDER["_id"])]) if m["key"] == "dept_quality" else m for m in d["metrics"]]
    r = await T.save_draft(body(d, metrics=bad_m), None, MD)
    check("assigning a person from another company is an error",
          any("outside this company" in e for e in r["validation"]["errors"]))
    r = await T.save_draft(body(d), None, MD)
    check("restoring the good structure makes it valid again", r["validation"]["valid"])
    try:
        M.ConfigDraftIn(metrics=[{"key": "Bad Key", "label": "x"}])
        check("a malformed metric key is refused by the model", False)
    except Exception:
        check("a malformed metric key is refused by the model", True)

    section("Activation and versions")
    await refused("malformed effective_from", T.activate_draft(M.ActivateIn(effective_from="jun26"), None, MD), 422)
    r = await T.activate_draft(M.ActivateIn(effective_from="2026-06", note="first"), None, MD)
    check("v1 active from 2026-06", r["config"]["version"] == 1 and r["config"]["status"] == M.CONFIG_ACTIVE
          and r["config"]["effective_from"] == "2026-06")
    check("no draft left", (await T.get_draft(None, MD))["draft"] is None)
    await refused("activating with no draft", T.activate_draft(M.ActivateIn(effective_from="2026-07"), None, MD), 404)

    r = await T.new_draft(M.NewDraftIn(), None, MD)
    d = r["draft"]
    check("a new draft copies the active version", d["based_on_version"] == 1 and d["version"] == 2
          and [v["id"] for v in d["verticals"]] == v_ids)
    rules = dict(d["rules"], company_method="avg_of_verticals")
    await T.save_draft(body(d, rules=rules), None, MD)
    await refused("effective before the active version", T.activate_draft(M.ActivateIn(effective_from="2026-05"), None, MD), 409)
    r = await T.activate_draft(M.ActivateIn(effective_from="2026-09"), None, MD)
    check("v2 active from 2026-09", r["config"]["version"] == 2)
    vers = (await T.get_versions(None, MD))["versions"]
    check("versions listed newest first: v2 active, v1 superseded",
          [(v["version"], v["status"]) for v in vers] == [(2, "active"), (1, "superseded")])
    check("Jul 2026 still governed by v1", (await T.get_config(None, "2026-07", MD))["config"]["version"] == 1)
    oct_cfg = (await T.get_config(None, "2026-10", MD))["config"]
    check("Oct 2026 governed by v2", oct_cfg["version"] == 2
          and oct_cfg["rules"]["company_method"] == "avg_of_verticals")
    await refused("malformed period on GET /config", T.get_config(None, "2026-13", MD), 422)

    store["tpsc_periods"] = Coll([{"company_id": CA, "period": "2026-10", "status": M.PERIOD_PUBLISHED}])
    await T.new_draft(M.NewDraftIn(), None, MD)
    await refused("effective on a published month", T.activate_draft(M.ActivateIn(effective_from="2026-10"), None, MD), 409)
    r = await T.activate_draft(M.ActivateIn(effective_from="2026-11"), None, MD)
    check("effective the month after the last published one", r["config"]["version"] == 3)

    section("The active configuration scores")
    cfg = await CS.config_for_period(CA)
    res = E.compute(cfg, [{"vertical_id": v_ids[0], "metric_key": "dept_tool_room", "value": 80, "status": "ok"}], "2026-11")
    check("engine scores the stored configuration",
          res["verticals"][0]["results"]["dept_tool_room"]["value"] == 80.0)

    section("Who may configure")
    await refused("HOD creating a draft", T.new_draft(M.NewDraftIn(), None, HOD), 403)
    await refused("HOD reading the config (hod_visibility none)", T.get_config(None, None, HOD), 403)
    r = await T.get_config(None, None, TRAINER)
    check("assigned entry user may read the config but sees no draft info",
          r["config"]["version"] == 3 and r["has_draft"] is False)
    check("…and not who else is assigned to enter what",
          all("entry_user_ids" not in m for m in r["config"]["metrics"]))
    r = await T.get_config(None, None, MD)
    check("the MD does see assignments",
          any(m.get("entry_user_ids") for m in r["config"]["metrics"]))
    await refused("entry user reading versions", T.get_versions(None, TRAINER), 403)
    await refused("staff without company_id", T.get_draft(None, SUPER), 400)
    r = await T.get_draft(CA, SUPER)
    check("staff reads any company's draft", "draft" in r)
    await refused("MD of another company is pinned to their own (no config there)",
                  T.activate_draft(M.ActivateIn(effective_from="2026-12"), CA, MD_B), 404)
    off = await T.new_draft(M.NewDraftIn(), None, MD)
    rules = dict(off["draft"]["rules"], client_can_configure=False)
    await T.save_draft(body(off["draft"], rules=rules), None, MD)
    await T.activate_draft(M.ActivateIn(effective_from="2026-12"), None, MD)
    await refused("MD once client_can_configure is off", T.new_draft(M.NewDraftIn(), None, MD), 403)
    r = await T.new_draft(M.NewDraftIn(), CA, SUPER)
    check("staff still configures it", r["draft"]["version"] == 5)
    await T.discard_draft(CA, SUPER)
    await refused("discarding when there is none", T.discard_draft(CA, SUPER), 404)

    section("Copy from another company (staff)")
    await refused("client MD copying", T.copy_from(M.CopyFromIn(source_company_id=CA), None, MD_B), 403)
    r = await T.copy_from(M.CopyFromIn(source_company_id=CA), CB, SUPER)
    d = r["draft"]
    check("draft created in the target company", d["company_id"] == CB and d["origin"].startswith("copy:"))
    check("departments matched by name, Quality reported unmatched",
          r["unmatched_departments"] == ["Quality"])
    check("Tool Room mapped onto Beta's own id",
          d["verticals"][0]["department_ids"] == [B["Tool Room"]])
    check("metric assignments cleared", all(not m["entry_user_ids"] for m in d["metrics"]))
    check("unmatched department metric loses its department",
          next(m for m in d["metrics"] if m["key"] == "dept_quality")["department_id"] is None)
    await refused("copy onto itself", T.copy_from(M.CopyFromIn(source_company_id=CB), CB, SUPER), 400)
    await refused("copy from a company with no configuration",
                  T.copy_from(M.CopyFromIn(source_company_id=str(ObjectId()), replace=True), CB, SUPER), 404)

    section("Templates")
    await refused("MD whose company switched client configuration off cannot list templates",
                  T.get_templates(None, MD), 403)
    t = (await T.get_templates(None, MD_B))["templates"]
    check("MD can list templates; built-in default first", t[0]["id"] == "default" and t[0]["builtin"])
    await refused("MD creating a template", T.create_template(M.TemplateIn(name="X"), MD_B), 403)
    tpl = await T.create_template(M.TemplateIn(name="Alpha layout", source_company_id=CA), SUPER)
    check("template from a company stores department names, not ids",
          tpl["verticals"][0]["department_names"] == ["Tool Room", "Quality"]
          and "department_ids" not in tpl["verticals"][0])
    await refused("duplicate template name", T.create_template(M.TemplateIn(name="alpha LAYOUT"), SUPER), 409)
    r = await T.apply_template(M.ApplyTemplateIn(template_id=tpl["id"], replace=True), None, MD_B)
    check("MD applies a template to their own company",
          r["draft"]["company_id"] == CB and r["unmatched_departments"] == ["Quality"])
    r = await T.apply_template(M.ApplyTemplateIn(template_id="default", replace=True), None, MD_B)
    check("built-in template applies", r["draft"]["origin"] == "template:default" and not r["draft"]["verticals"])
    tpl2 = await T.update_template(tpl["id"], M.TemplateUpdateIn(description="Two verticals"), SUPER)
    check("template updated", tpl2["description"] == "Two verticals")
    await refused("built-in template cannot be deleted", T.delete_template("default", SUPER), 400)
    await T.delete_template(tpl["id"], SUPER)
    await refused("deleted template is gone", T.apply_template(M.ApplyTemplateIn(template_id=tpl["id"]), None, MD_B), 404)

    section("Departments and audit")
    deps = (await T.get_departments(CA, SUPER))["departments"]
    check("setup sees only that company's departments", {x["id"] for x in deps} == set(A.values()))
    deps = (await T.get_departments(CA, MD_B))["departments"]
    check("a client MD asking for another company gets their own", {x["id"] for x in deps} == set(B.values()))
    ppl = (await T.get_people(CA, SUPER))["people"]
    check("people list: the company's active users only, sorted",
          {p["name"] for p in ppl} == {"Md Alpha", "Tool Head", "Trainer"} and ppl == sorted(ppl, key=lambda p: p["name"].lower()))
    await refused("HOD listing people", T.get_people(None, HOD), 403)
    actions = [a["action"] for a in store["tpsc_audit"].docs]
    for a in ("config_draft_created", "config_draft_saved", "config_activated",
              "config_draft_discarded", "template_created", "template_deleted"):
        check(f"audited: {a}", a in actions)
    act = next(a for a in store["tpsc_audit"].docs if a["action"] == "config_activated")
    check("activation audit names version and month",
          act["detail"]["version"] == 1 and act["detail"]["effective_from"] == "2026-06")

    from main import app
    paths = {r.path for r in app.routes}
    for p in ("/api/tpsc/config", "/api/tpsc/config/draft", "/api/tpsc/config/draft/activate",
              "/api/tpsc/config/copy-from", "/api/tpsc/templates", "/api/tpsc/departments"):
        check(f"mounted: {p}", p in paths)

    passed = sum(1 for r in results if r)
    print(f"\n=== {passed}/{len(results)} checks passed ===")
    if passed != len(results):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
