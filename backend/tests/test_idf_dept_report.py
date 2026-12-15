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
          and set(own["company"]) == {"pct", "band", "stage", "param_pct", "weakest_param", "weakest_param_pct",
                                      "strongest_param", "strongest_param_pct", "previous_pct"})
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

    section("An HOD never learns who rated them (2 raters: below the minimum of 3)")
    blob = json.dumps({k: own[k] for k in ("raters", "feedback", "actions", "pending_raters", "you_said")}, default=str) \
        + str(own["score"]["lowest_rater"])
    check("no rater-by-rater table and no lowest rater", own["raters_hidden"] is True and own["raters"] == []
          and own["score"]["lowest_rater"] is None and own["score"]["lowest_rater_pct"] is None)
    check("the totals and the Red count are still there", own["score"]["total"] == 24 and own["score"]["max"] == 40
          and own["red_relationships"] == 1)
    check("the names HR and Ops appear nowhere in raters, feedback, actions, lowest rater or you said",
          not re.search(r"(?<!\w)Ops(?!\w)", blob) and not re.search(r"Reason for \d from HR|HR says|from HR", blob))
    check("every comment is from 'A rating department'",
          {x["from"] for k in ("strengths", "improvements", "comments") for x in own["feedback"][k]} == {"A rating department"})
    red = next(a for a in own["actions"] if a["band"] == "Red")
    check("the Red steps name no rater but keep the role 'MD and HR'",
          "(A rating department)" in red["steps"][0] and "the MD and HR hold" in red["steps"][0]
          and red["feedback_from"] == "A rating department")

    section("Setup ▸ Department report: rank and feedback given (HOD only)")
    st = await S.save_setup(HRM, None, {"dept_report": {"hod_rater_names": True, "hod_rank": False, "hod_given": False}})
    check("saved — the old 'show who rated them' switch is gone", st["dept_report"] == {"hod_rank": False, "hod_given": False})
    hid = await DR.department_report(HOD["Sales"], str(DA["Sales"]), None, None)
    check("…and a stored ON still shows no names", hid["raters"] == [] and hid["show"]["rater_names"] is False)
    check("no rank, no feedback given", hid["score"]["rank"] is None and hid["given"] is None)
    md2 = await DR.department_report(MD, str(DA["Sales"]), None, None)
    check("the MD still sees everything", md2["raters"][0]["from"] == "HR" and md2["score"]["rank"] == 3 and md2["given"]
          and md2["score"]["lowest_rater"] == "HR" and md2["raters_hidden"] is False)

    section("My Actions: the rated HOD sees no rater")
    acts = await A.list_actions(HOD["Sales"], None, {})
    sales_red = [a for a in acts["actions"] if a["department"] == "Sales" and a["band"] == "Red"]
    check("the Sales HOD's Red repair says 'A rating department', not HR",
          sales_red and all(a["feedback_from"] == "A rating department" and "(HR)" not in " ".join(a["steps"])
                            for a in sales_red))
    hr_view = await A.list_actions(HOD["HR"], None, {})
    theirs = [a for a in hr_view["from_our_feedback"] if a["department"] == "Sales"]
    check("HR, who gave that feedback, still sees its own name on it",
          any(a["feedback_from"] == "HR" for a in theirs))
    ops_view = await A.list_actions(HOD["Ops"], None, {})
    check("Ops (another rater of Sales) does not learn that HR gave the Red",
          all(a.get("feedback_from") in (None, "Ops", "A rating department")
              for a in ops_view["from_our_feedback"] if a["department"] == "Sales"))
    md_acts = await A.list_actions(MD, None, {})
    check("the MD sees the rater", any(a["department"] == "Sales" and a["feedback_from"] == "HR" for a in md_acts["actions"]))
    upd = await A.update_action(HOD["Sales"], None, sales_red[0]["id"], {"remark": "Met HR's team"})
    check("an update returns the action still anonymous", upd["feedback_from"] == "A rating department")

    section("Action meetings: the rated HOD's proposal does not pre-invite the rater")
    import app.services.idf_meetings as M
    store.setdefault("idf_settings", Coll())
    prop = await M.get_action_meeting(HOD["Sales"], None, sales_red[0]["id"])
    check("no rater HOD pre-filled, the dialog says so, title without the rater",
          str(HOD["HR"]["_id"]) not in prop["proposal"]["invitee_ids"] and prop["proposal"].get("rater_hidden")
          and "HR" not in prop["proposal"]["title"])
    prop_md = await M.get_action_meeting(MD, None, sales_red[0]["id"])
    check("the MD's proposal invites the rater's HOD", str(HOD["HR"]["_id"]) in prop_md["proposal"]["invitee_ids"])
    opts_m = await M.meeting_options(HOD["Sales"], None)
    check("meeting options for the rated HOD hide the rater",
          all(o["feedback_from"] in (None, "A rating department") for o in opts_m["actions"] if o["department"] == "Sales"))

    section("PDF")
    fname, pdf = await DR.department_pdf(HOD["Sales"], str(DA["Sales"]), None, None)
    check("the HOD downloads their department PDF", pdf[:4] == b"%PDF" and fname == f"Department_Report_Sales_{period}.pdf")
    check("the download is audited", any(a["action"] == "department report downloaded" for a in store["idf_audit"].docs))
    await refused("the HOD downloads HR's", DR.department_pdf(HOD["Sales"], str(DA["HR"]), None, None), 403)
    await refused("an unknown format", DR.department_export(MD, str(DA["Sales"]), None, None, "docx"), 422)
    from pypdf import PdfReader
    import io as _io0
    page = PdfReader(_io0.BytesIO(pdf)).pages[0].mediabox
    check("the PDF is A4 portrait (210 × 297 mm)",
          (round(float(page.width) / 72 * 25.4), round(float(page.height) / 72 * 25.4)) == (210, 297))

    section("An HOD downloads only their own department's report")
    for fmt in ("pdf", "xlsx", "csv"):
        fn, _data, _m = await DR.department_export(HOD["Sales"], str(DA["Sales"]), None, None, fmt)
        check(f"Sales HOD: own report as {fmt.upper()}", fn == f"Department_Report_Sales_{period}.{fmt}")
        for other in ("HR", "Ops"):
            await refused(f"Sales HOD downloads {other}'s as {fmt.upper()}",
                          DR.department_export(HOD["Sales"], str(DA[other]), None, None, fmt), 403)
    await refused("…naming their own company does not help",
                  DR.department_export(HOD["Sales"], str(DA["HR"]), None, CA, "xlsx"), 403)
    await refused("Beta's HOD downloads Alpha's Sales", DR.department_export(HOD_B["Sales"], str(DA["Sales"]), None, CA, "pdf"), 404)
    await refused("Beta's MD downloads Alpha's Sales", DR.department_export(MD_B, str(DA["Sales"]), None, CA, "csv"), 404)
    await refused("HR (no report access) downloads one", DR.department_export(HRM, str(DA["Sales"]), None, None, "pdf"), 403)
    await refused("an employee downloads one", DR.department_export(EMP, str(DA["Sales"]), None, None, "pdf"), 403)
    fn, _d, _m = await DR.department_export(MD, str(DA["HR"]), None, None, "csv")
    check("the MD downloads any department of their company", fn == f"Department_Report_HR_{period}.csv")
    import app.routes.idf as R
    resp = await R.idf_dept_report_pdf(str(DA["Sales"]), None, None, current_user=HOD["Sales"])
    check("the old /pdf route still serves the HOD's own PDF", resp.media_type == "application/pdf")
    resp = await R.idf_dept_report_export(str(DA["Sales"]), None, None, "xlsx", current_user=HOD["Sales"])
    check("/export?format=xlsx serves an Excel file", "spreadsheetml" in resp.media_type
          and f"Department_Report_Sales_{period}.xlsx" in resp.headers["content-disposition"])
    try:
        await R.idf_dept_report_export(str(DA["HR"]), None, None, "pdf", current_user=HOD["Sales"])
        check("/export refuses the Sales HOD HR's report", False)
    except Exception as e:
        check("/export refuses the Sales HOD HR's report (403)", getattr(e, "status_code", None) == 403)
    y, m = map(int, period.split("-"))
    nxt = f"{y + (m == 12)}-{(m % 12) + 1:02d}"
    open_c = await S.start_cycle(HRM, None, {"period": nxt, "reviews": [
        {"receiver_dept_id": str(DA["Sales"]), "giver_dept_ids": [str(DA["HR"]), str(DA["Ops"])]}]})
    await refused("the HOD downloads their own department for a cycle still collecting feedback",
                  DR.department_export(HOD["Sales"], str(DA["Sales"]), open_c["id"], None, "pdf"), 409)
    await refused("the MD downloads a cycle with no results yet",
                  DR.department_export(MD, str(DA["Sales"]), open_c["id"], None, "pdf"), 409)
    await S.submit(HOD["HR"], {"giver_dept_id": str(DA["HR"]), "receiver_dept_id": str(DA["Sales"]),
                               "ratings": dict(zip(codes, [4, 4, 4, 4])), "comments": {},
                               "strength": "Quick replies", "improvement": "Plan earlier"})
    prov = await DR.department_report(MD, str(DA["Sales"]), open_c["id"], None)
    check("the MD sees provisional scores on the page", prov["cycle"]["provisional"] and prov["rated"])
    await refused("…but downloads only a completed cycle (as the page shows no button)",
                  DR.department_export(MD, str(DA["Sales"]), open_c["id"], None, "xlsx"), 409)
    fn, _d, _m = await DR.department_export(HOD["Sales"], str(DA["Sales"]), None, None, "pdf")
    check("with no cycle named, the HOD still gets their latest completed report", fn == f"Department_Report_Sales_{period}.pdf")

    # ─────────────────────────────────────────────────────────────
    # Gamma: 5 departments, HR rated by 4 — aliases, strongest / ties, totals, Excel and CSV.
    # ─────────────────────────────────────────────────────────────
    CG = str(ObjectId())
    store["companies"].docs.append({"_id": ObjectId(CG), "name": "Gamma Co"})
    gnames = ("HR", "Sales", "Ops", "IT", "Design")
    DG = {n: ObjectId() for n in gnames}
    store["hrms_departments"].docs.extend({"_id": DG[n], "company_id": CG, "name": n, "active": True} for n in gnames)
    HG = {n: _person(CG, f"{n} Head G", department="HOD", department_id=str(DG[n])) for n in gnames}
    MDG = _person(CG, "Md Gamma", role="clientadmin", governance_role="MD")
    HRG = _person(CG, "Hr Gamma", governance_role="HR")
    store["learners"].docs.extend([*HG.values(), MDG, HRG])
    raters_hr = ["Sales", "Ops", "IT", "Design"]
    raters_sales = ["HR", "Ops", "IT"]
    await S.start_cycle(HRG, None, {"period": period, "reviews": [
        {"receiver_dept_id": str(DG["HR"]), "giver_dept_ids": [str(DG[g]) for g in raters_hr]},
        {"receiver_dept_id": str(DG["Sales"]), "giver_dept_ids": [str(DG[g]) for g in raters_sales]}]})
    gr = {("Sales", "HR"): [3, 4, 3, 3], ("Ops", "HR"): [4, 4, 4, 4], ("IT", "HR"): [5, 4, 5, 5],
          ("Design", "HR"): [3, 5, 4, 5], ("HR", "Sales"): [2, 2, 2, 2], ("Ops", "Sales"): [3, 3, 3, 3],
          ("IT", "Sales"): [4, 4, 4, 4]}
    for (g, r), vals in gr.items():
        rt = dict(zip(codes, vals))
        cm = {c: f"Reason for {v} from {g}" for c, v in rt.items() if v in (1, 2, 5)}
        await S.submit(HG[g], {"giver_dept_id": str(DG[g]), "receiver_dept_id": str(DG[r]), "ratings": rt,
                               "comments": cm, "strength": f"{g} says {r} replies fast; Ops agrees",
                               "improvement": ("=HYPERLINK(\"http://x\")" if g == "Design" else f"{g} wants earlier plans")})
    gcyc = next(c for c in store["idf_cycles"].docs if c["company_id"] == CG)
    check("Gamma's cycle completed", gcyc["status"] == "Completed")

    section("Strongest parameter, ties and totals")
    g_md = await DR.department_report(MDG, str(DG["HR"]), None, None)
    gs = g_md["score"]
    # HR: Information 3+4+5+3=15/20 75.0 · Planning 4+4+4+5=17 85.0 · Task 3+4+5+4=16 80.0 · Ownership 3+4+5+5=17 85.0
    check("parameter totals 15 / 17 / 16 / 17, each of 4 ratings",
          gs["param_total"] == {"information": 15, "planning": 17, "task_closure": 16, "ownership": 17}
          and set(gs["param_count"].values()) == {4})
    check("overall 65 of 80 points, 16 ratings, avg 4.06, 81.3%",
          (gs["total"], gs["max"], gs["count"], gs["avg"], gs["pct"]) == (65, 80, 16, 4.06, 81.3))
    pn = {p["code"]: p["name"] for p in g_md["parameters"]}
    check("weakest: Information 75%", gs["weakest_param"] == pn["information"] and gs["weakest_param_pct"] == 75.0
          and gs["weakest_params"] == [pn["information"]])
    check("strongest: a tie — Planning and Ownership at 85%, the first one named",
          gs["strongest_params"] == [pn["planning"], pn["ownership"]] and gs["strongest_param"] == pn["planning"]
          and gs["strongest_param_pct"] == 85.0 and gs["params_equal"] is False)
    rows = {r["from"]: r for r in g_md["raters"]}
    check("each rater row has its total: Sales 13 of 20 points = 65%",
          (rows["Sales"]["total"], rows["Sales"]["max"], rows["Sales"]["pct"]) == (13, 20, 65.0))
    check("a rater who gave all 4s: all equal, no single weakest / strongest", rows["Ops"]["all_equal"] is True
          and rows["IT"]["all_equal"] is False and rows["IT"]["strongest_params"] == [pn["information"], pn["task_closure"], pn["ownership"]])
    g_sales = await DR.department_report(MDG, str(DG["Sales"]), None, None)
    check("Sales (2,2,2,2 / 3,3,3,3 / 4,4,4,4): every parameter equal at 60%",
          g_sales["score"]["params_equal"] is True and g_sales["score"]["pct"] == 60.0)
    check("the company has a strongest parameter too", g_md["company"]["strongest_param"] is not None)

    section("With 4 raters the HOD sees aliases — not alphabetical, the same everywhere")
    g_hod = await DR.department_report(HG["HR"], str(DG["HR"]), None, None)
    labels = [r["from"] for r in g_hod["raters"]]
    check("4 rows, labelled Department A–D", sorted(labels) == ["Department A", "Department B", "Department C", "Department D"]
          and g_hod["raters_hidden"] is False)
    md_order = [r["from"] for r in g_md["raters"]]           # the same rows, same order (lowest first)
    alias_of = dict(zip(md_order, labels))
    import hashlib
    import hmac
    salt = f"{gcyc['_id']}:{DG['HR']}:".encode()
    dealt = sorted(raters_hr, key=lambda n: hmac.new(settings.SECRET_KEY.encode(), salt + n.encode(),
                                                     hashlib.sha256).hexdigest())
    check("the letters are dealt by a keyed hash of (cycle, department, rater), not alphabetically",
          alias_of == {n: f"Department {chr(65 + i)}" for i, n in enumerate(dealt)})
    check("lowest rater shown by the same alias", g_hod["score"]["lowest_rater"] == alias_of["Sales"])
    check("comments carry the same alias, other raters' names in the text are hidden too",
          all(x["from"] in labels for x in g_hod["feedback"]["strengths"])
          and not any(re.search(r"(?<!\w)(Ops|Sales|IT|Design)(?!\w)", x["text"]) for x in g_hod["feedback"]["strengths"]))
    from app.services import idf_anon
    check("the alias is stable (same call, same answer)", idf_anon.alias_map(gcyc, str(DG["HR"])) ==
          idf_anon.alias_map(gcyc, str(DG["HR"])))
    # Gamma's Sales (3 raters: HR 40% Red, Ops 60%, IT 80%) has a Red repair from HR.
    s_md = await DR.department_report(MDG, str(DG["Sales"]), None, None)
    s_hod = await DR.department_report(HG["Sales"], str(DG["Sales"]), None, None)
    s_alias = dict(zip([r["from"] for r in s_md["raters"]], [r["from"] for r in s_hod["raters"]]))
    red_s = next(a for a in s_hod["actions"] if a["type"] == "Relationship repair")
    check("3 raters: the Sales HOD sees aliases; the Red repair names HR's alias, not HR",
          s_hod["raters_hidden"] is False and red_s["feedback_from"] == s_alias["HR"]
          and f"({s_alias['HR']})" in red_s["steps"][0] and "(HR)" not in red_s["steps"][0])
    g_acts = await A.list_actions(HG["Sales"], None, {})
    check("My Actions uses that same alias",
          any(a.get("feedback_from") == s_alias["HR"] for a in g_acts["actions"]
              if a["department"] == "Sales" and a["type"] == "Relationship repair"))

    section("Excel and CSV — the same report, and never a rater's name for the HOD")
    from openpyxl import load_workbook
    import io as _io
    fx, xbytes, media = await DR.department_export(MDG, str(DG["HR"]), None, None, "xlsx")
    wb = load_workbook(_io.BytesIO(xbytes))
    check("an .xlsx with the report's sheets", fx.endswith(".xlsx") and "spreadsheet" in media
          and wb.sheetnames[:3] == ["Summary", "Parameter scorecard", "Ratings received"]
          and "Comments" in wb.sheetnames and "Action plan" in wb.sheetnames)
    ws = wb["Ratings received"]
    grid = [[c.value for c in r] for r in ws.iter_rows(min_row=4)]
    tot = next(r for r in grid if r[0] and str(r[0]).endswith("total (sum of ratings)"))
    check("the total row: 15, 17, 16, 17 → 65 of 80, 81.3%", tot[1:5] == [15, 17, 16, 17] and tot[5:7] == [65, 80]
          and tot[8] == 81.3)
    sales_row = next(r for r in grid if r[0] == "Sales")
    check("a rater row keeps numbers numeric (13 of 20, 65%)", sales_row[5:7] == [13, 20] and sales_row[8] == 65.0)
    cws = wb["Comments"]
    cells = [c for r in cws.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("=")]
    check("a comment starting with '=' is stored as text, not a formula", cells and all(c.data_type == "s" for c in cells))
    fc, cbytes, cmedia = await DR.department_export(MDG, str(DG["HR"]), None, None, "csv")
    ctext = cbytes.decode("utf-8-sig")
    check("a CSV with a BOM, sections and totals", cbytes[:3] == b"\xef\xbb\xbf" and fc.endswith(".csv")
          and "Score by rating department" in ctext and "HR total (sum of ratings),15,17,16,17,65,80" in ctext)
    check("…and the formula-looking comment is defused", "'=HYPERLINK" in ctext and "\n=HYPERLINK" not in ctext
          and ",=HYPERLINK" not in ctext)
    _, ppdf, _ = await DR.department_export(MDG, str(DG["HR"]), None, None, "pdf")
    check("the MD's PDF builds", ppdf[:4] == b"%PDF")

    def has_name(text):
        return any(re.search(rf"(?<!\w){n}(?!\w)", text) for n in raters_hr)
    for fmt in ("csv", "xlsx"):
        _, data, _ = await DR.department_export(HG["HR"], str(DG["HR"]), None, None, fmt)
        # The HOD's own "feedback given" section (last) legitimately names the department HR rated (Sales).
        if fmt == "csv":
            text = data.decode("utf-8-sig").split("Feedback HR gave to other departments")[0]
        else:
            book = load_workbook(_io.BytesIO(data))
            text = "\n".join(str(c.value) for sh in book.worksheets if sh.title != "Feedback given"
                             for r in sh.iter_rows() for c in r if c.value is not None)
        # The Sustain step names the department HR coaches (process design, not a rater).
        text = "\n".join(ln for ln in text.splitlines() if "let the HOD coach" not in ln)
        check(f"the HOD's {fmt.upper()} names no rater (Sales / Ops / IT / Design)", not has_name(text))
    _, hpdf, _ = await DR.department_export(HG["HR"], str(DG["HR"]), None, None, "pdf")
    check("the HOD's PDF builds", hpdf[:4] == b"%PDF")

    print(f"\n=== {sum(results)}/{len(results)} checks passed ===")
    if sum(results) != len(results):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
