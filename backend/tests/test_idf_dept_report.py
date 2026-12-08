"""Inter-Departmental Feedback — the Department Report (one department's full results).

Who may open which department, company (tenant) isolation, completed-cycle-only for HODs, the
numbers equal compute(), the HOD never receives another department's scores, Setup ▸ Department
report (hidden rater names, rank, feedback given), and the PDF.
Self-contained: in-memory collections, no real email.
Run from backend/:   PYTHONPATH=. python tests/test_idf_dept_report.py
"""
import asyncio
import json
import re
import sys
from datetime import date

from bson import ObjectId

from app.services.hrms.tests.test_phase2_employee import check, results, section
import os as _os
sys.path.insert(0, _os.path.dirname(__file__))
from test_inter_department_feedback import Coll, refused  # noqa: E402


def _person(cid, name, **kw):
    return {"_id": ObjectId(), "company_id": cid, "role": "clientuser", "full_name": name,
            "email": f"{name.lower().replace(' ', '.')}@co.test", "is_active": True, **kw}


async def main():
    import app.db.mongodb as mongo
    store = {}
    mongo.get_collection = lambda name: store.setdefault(name, Coll())
    import app.services.idf_service as S
    import app.services.idf_analysis as A
    import app.services.idf_dept_report as DR
    import app.services.smtp_delivery as smtp
    import app.services.notification_service as ns
    from app.config.settings import settings
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "get_collection"):
            mod.get_collection = mongo.get_collection

    async def fake_email(*a, **k):
        return True

    async def fake_send(msg, rcpt):
        return True, None

    async def no_log(*a, **k):
        return None
    ns.send_email_notification, smtp.send_message, ns.log_notification = fake_email, fake_send, no_log
    settings.SMTP_USERNAME, settings.SMTP_PASSWORD = "noreply@test", "x"

    # Two client companies (tenants), each with HR / Sales / Ops.
    CA, CB = str(ObjectId()), str(ObjectId())
    store["companies"] = Coll([{"_id": ObjectId(CA), "name": "Alpha Co"}, {"_id": ObjectId(CB), "name": "Beta Co"}])
    names = ("HR", "Sales", "Ops")
    DA = {n: ObjectId() for n in names}
    DB = {n: ObjectId() for n in names}
    store["hrms_departments"] = Coll([{"_id": DA[n], "company_id": CA, "name": n, "active": True} for n in names]
                                     + [{"_id": DB[n], "company_id": CB, "name": n, "active": True} for n in names])
    MD = _person(CA, "Md Alpha", role="clientadmin", governance_role="MD")
    HRM = _person(CA, "Hr Alpha", governance_role="HR")
    ADMIN = _person(CA, "Client Admin", role="clientadmin")
    EMP = _person(CA, "Sales Exec", department="Implementor", department_id=str(DA["Sales"]))
    HOD = {n: _person(CA, f"{n} Head", department="HOD", department_id=str(DA[n])) for n in names}
    HOD_B = {n: _person(CB, f"{n} Head B", department="HOD", department_id=str(DB[n])) for n in names}
    MD_B = _person(CB, "Md Beta", role="clientadmin", governance_role="MD")
    SUPER = {"_id": ObjectId(), "role": "superadmin", "full_name": "Sparsh Admin", "email": "sa@sparsh.test"}
    store["learners"] = Coll([MD, HRM, ADMIN, EMP, *HOD.values(), *HOD_B.values(), MD_B])

    period = date.today().strftime("%Y-%m")
    others = {n: [g for g in names if g != n] for n in names}
    cyc = await S.start_cycle(HRM, None, {"period": period, "reviews": [
        {"receiver_dept_id": str(DA[r]), "giver_dept_ids": [str(DA[g]) for g in others[r]]} for r in names]})
    cid_a = cyc["id"]

    section("Access flag and who may open the report")
    check("an HOD gets the Department Report menu", (await S.access(HOD["Sales"]))["can_dept_report"])
    check("the MD gets it", (await S.access(MD))["can_dept_report"])
    check("HR and an ordinary employee do not", not (await S.access(HRM))["can_dept_report"]
          and not (await S.access(EMP))["can_dept_report"])
    await refused("HR opens a department report", DR.department_report(HRM, str(DA["Sales"]), None, None), 403)
    await refused("the Client Admin opens one", DR.department_report(ADMIN, str(DA["Sales"]), None, None), 403)
    await refused("an employee opens one", DR.department_report(EMP, str(DA["Sales"]), None, None), 403)
    await refused("a Sparsh Admin without choosing a company", DR.department_report(SUPER, str(DA["Sales"]), None, None), 400)

    section("While feedback is still being collected")
    early = await DR.department_report(HOD["Sales"], str(DA["Sales"]), None, None)
    check("the HOD sees no results yet (no completed cycle)", early["cycle"] is None and "message" in early)
    await refused("the HOD asks for the open cycle by id", DR.department_report(HOD["Sales"], str(DA["Sales"]), cid_a, None), 409)
    prov = await DR.department_report(MD, str(DA["Sales"]), None, None)
    check("the MD sees the open cycle, marked provisional", prov["cycle"]["provisional"] is True)

    ratings = {("Sales", "HR"): [4, 4, 4, 4], ("Ops", "HR"): [5, 4, 4, 3],
               ("HR", "Sales"): [2, 2, 2, 2], ("Ops", "Sales"): [4, 4, 4, 4],
               ("HR", "Ops"): [4, 4, 4, 4], ("Sales", "Ops"): [3, 3, 3, 3]}
    codes = ["information", "planning", "task_closure", "ownership"]
    for (g, r), vals in ratings.items():
        rt = dict(zip(codes, vals))
        cm = {c: f"Reason for {v} from {g}" for c, v in rt.items() if v in (1, 2, 5)}
        await S.submit(HOD[g], {"giver_dept_id": str(DA[g]), "receiver_dept_id": str(DA[r]), "ratings": rt,
                                "comments": cm, "strength": f"{g} says {r} replies fast",
                                "improvement": f"{g} wants earlier plans"})
    check("the cycle completed", store["idf_cycles"].docs[0]["status"] == "Completed")

    section("The numbers are compute()'s")
    cycle_doc = store["idf_cycles"].docs[0]
    truth = A.compute(cycle_doc, await A.submissions_for(cycle_doc))
    sales_truth = next(d for d in truth["departments"] if d["name"] == "Sales")
    rep = await DR.department_report(MD, str(DA["Sales"]), None, None)
    check("Sales 60.0% Amber, same as compute()", rep["score"]["pct"] == sales_truth["pct"] == 60.0
          and rep["score"]["band"] == "Amber")
    check("per-parameter scores equal compute()", rep["score"]["param_pct"] == sales_truth["param_pct"])
    check("raters lowest first: HR 40% (Red) then Ops 80%",
          [(r["from"], r["pct"]) for r in rep["raters"]] == [("HR", 40.0), ("Ops", 80.0)])
    check("lowest rater HR, rank 3 of 3, company score included",
          rep["score"]["lowest_rater"] == "HR" and (rep["score"]["rank"], rep["score"]["rank_of"]) == (3, 3)
          and rep["company"]["pct"] == truth["company"]["pct"])
    check("2 of 2 raters submitted, nobody pending", (rep["raters_submitted"], rep["raters_total"]) == (2, 2)
          and rep["pending_raters"] == [])
    check("the department's actions: a Red relationship repair (from HR) and the Amber strengthen",
          sorted((a["type"], a["band"]) for a in rep["actions"]) == [("Relationship repair", "Red"), ("Strengthen", "Amber")])
    check("strengths, improvements and the comments on the 2s are there",
          len(rep["feedback"]["strengths"]) == 2 and len(rep["feedback"]["comments"]) == 4)
    check("you said, we did is pending for Sales", rep["you_said"]["status"] == "Pending")
    check("feedback Sales gave: HR 80% and Ops 60%",
          [(g["to"], g["pct"]) for g in rep["given"]] == [("HR", 80.0), ("Ops", 60.0)])
    check("the trend has this cycle", rep["trend"] == [{"period": period, "pct": 60.0, "company_pct": truth["company"]["pct"]}])

    section("An HOD: only their own department, never others' scores")
    own = await DR.department_report(HOD["Sales"], str(DA["Sales"]), None, None)
    check("the Sales HOD opens Sales (same numbers as the MD)", own["score"]["pct"] == 60.0 and own["role"] == "hod")
    check("the picker offers only Sales", [d["name"] for d in own["departments"]] == ["Sales"])
    check("no other department's score is in the response",
          "relationships" not in own and all(set(d) == {"id", "name"} for d in own["departments"])
          and set(own["company"]) == {"pct", "band", "stage", "param_pct", "weakest_param", "weakest_param_pct", "previous_pct"})
    await refused("the Sales HOD opens HR", DR.department_report(HOD["Sales"], str(DA["HR"]), None, None), 403)
    opts = await DR.report_options(HOD["Sales"], None)
    check("options: only Sales, only completed cycles", [d["name"] for d in opts["departments"]] == ["Sales"]
          and all(c["status"] == "Completed" for c in opts["cycles"]))
    md_opts = await DR.report_options(MD, None)
    check("the MD's options: every department, the lowest-scoring one first", len(md_opts["departments"]) == 3
          and md_opts["default_department_id"] == str(DA["Sales"]))

    section("Company (tenant) isolation")
    await refused("Beta's HOD opens Alpha's Sales by id", DR.department_report(HOD_B["Sales"], str(DA["Sales"]), None, None), 404)
    await refused("…even naming Alpha as the company", DR.department_report(HOD_B["Sales"], str(DA["Sales"]), None, CA), 404)
    await refused("Beta's HOD opens their own Sales with Alpha's cycle", DR.department_report(HOD_B["Sales"], str(DB["Sales"]), cid_a, None), 404)
    await refused("Beta's MD opens Alpha's Sales", DR.department_report(MD_B, str(DA["Sales"]), None, CA), 404)
    b = await DR.department_report(HOD_B["Sales"], str(DB["Sales"]), None, None)
    check("Beta's HOD sees their own department, with no cycles of Alpha", b["cycle"] is None and b["cycles"] == [])
    sa = await DR.department_report(SUPER, str(DA["Sales"]), None, CA)
    check("the Sparsh Admin opens Alpha's Sales by naming Alpha", sa["score"]["pct"] == 60.0 and sa["role"] == "admin")

    section("Setup ▸ Department report: hide rater names, rank and feedback given (HOD only)")
    st = await S.save_setup(HRM, None, {"dept_report": {"hod_rater_names": False, "hod_rank": False, "hod_given": False}})
    check("saved", st["dept_report"] == {"hod_rater_names": False, "hod_rank": False, "hod_given": False})
    hid = await DR.department_report(HOD["Sales"], str(DA["Sales"]), None, None)
    blob = json.dumps({k: hid[k] for k in ("raters", "feedback", "actions", "pending_raters", "you_said")}, default=str) \
        + str(hid["score"]["lowest_rater"])
    check("raters become Department A / B", [r["from"] for r in hid["raters"]] == ["Department A", "Department B"])
    check("the names HR and Ops appear nowhere in raters, feedback, actions, lowest rater or you said",
          not re.search(r"(?<!\w)Ops(?!\w)", blob) and not re.search(r"Reason for \d from HR|HR says|from HR", blob)
          and hid["score"]["lowest_rater"] == "Department A")
    red = next(a for a in hid["actions"] if a["band"] == "Red")
    check("the Red steps name the alias but keep the role 'MD and HR'",
          "(Department A)" in red["steps"][0] and "the MD and HR hold" in red["steps"][0] and red["feedback_from"] == "Department A")
    check("no rank, no feedback given", hid["score"]["rank"] is None and hid["given"] is None)
    md2 = await DR.department_report(MD, str(DA["Sales"]), None, None)
    check("the MD still sees everything", md2["raters"][0]["from"] == "HR" and md2["score"]["rank"] == 3 and md2["given"])

    section("PDF")
    fname, pdf = await DR.department_pdf(HOD["Sales"], str(DA["Sales"]), None, None)
    check("the HOD downloads their department PDF", pdf[:4] == b"%PDF" and fname == f"Department_Report_Sales_{period}.pdf")
    check("the download is audited", any(a["action"] == "department report downloaded" for a in store["idf_audit"].docs))
    await refused("the HOD downloads HR's", DR.department_pdf(HOD["Sales"], str(DA["HR"]), None, None), 403)

    print(f"\n=== {sum(results)}/{len(results)} checks passed ===")
    if sum(results) != len(results):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
