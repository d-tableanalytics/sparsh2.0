"""Inter-Departmental Feedback — the COMBINED form (like the TPMS accountability form): an HOD who
rates several departments gets ONE link, ONE email, ONE calendar activity and ONE form.
Self-contained: in-memory collections, no real email.
Run from backend/:   PYTHONPATH=. python tests/test_idf_combined.py
"""
import asyncio
import os as _os
import sys
from datetime import date

from bson import ObjectId

from app.services.hrms.tests.test_phase2_employee import check, results, section
sys.path.insert(0, _os.path.dirname(__file__))
from test_inter_department_feedback import Coll, refused  # noqa: E402


async def main():
    import app.db.mongodb as mongo
    store = {}
    mongo.get_collection = lambda name: store.setdefault(name, Coll())
    import app.services.idf_service as S
    import app.services.smtp_delivery as smtp
    import app.services.notification_service as ns
    from app.config.settings import settings
    for name, mod in list(sys.modules.items()):
        if name.startswith("app.") and hasattr(mod, "get_collection"):
            mod.get_collection = mongo.get_collection
    mails = []

    async def fake_email(to, subject, message, user_id=None, slug="manual", cc=None, meta=None):
        mails.append({"to": to, "subject": subject, "body": message, "slug": slug})
        return True

    async def fake_send(msg, rcpt):
        return True, None

    async def no_log(*a, **k):
        return None
    ns.send_email_notification, smtp.send_message, ns.log_notification = fake_email, fake_send, no_log
    settings.SMTP_USERNAME, settings.SMTP_PASSWORD = "noreply@test", "x"

    C = str(ObjectId())
    store["companies"] = Coll([{"_id": ObjectId(C), "name": "Test Co"}])
    D = {n: ObjectId() for n in ("IT", "Sales", "Finance")}
    store["hrms_departments"] = Coll([{"_id": D[n], "company_id": C, "name": n, "active": True} for n in D])
    MD = {"_id": ObjectId(), "company_id": C, "role": "clientadmin", "governance_role": "MD",
          "full_name": "Md Person", "email": "md@co.test", "is_active": True}
    HRM = {"_id": ObjectId(), "company_id": C, "role": "clientuser", "governance_role": "HR",
           "full_name": "Hr Person", "email": "hr@co.test", "is_active": True}
    HOD = {n: {"_id": ObjectId(), "company_id": C, "role": "clientuser", "department": "HOD",
               "department_id": str(D[n]), "department_name": n, "full_name": f"{n} Head",
               "email": f"{n.lower()}@co.test", "is_active": True} for n in D}
    store["learners"] = Coll([MD, HRM, *HOD.values()])

    section("Start: IT rates Sales and Finance; Sales rates IT")
    mails.clear()
    cyc = await S.start_cycle(HRM, None, {"period": date.today().strftime("%Y-%m"), "reviews": [
        {"receiver_dept_id": str(D["Sales"]), "giver_dept_ids": [str(D["IT"])]},
        {"receiver_dept_id": str(D["Finance"]), "giver_dept_ids": [str(D["IT"])]},
        {"receiver_dept_id": str(D["IT"]), "giver_dept_ids": [str(D["Sales"])]}]})
    evs = [e for cn in ("LEARNER_CALENDER", "STAFF_CALENDER") for e in store.get(cn, Coll()).docs if e.get("kind") == S.EVENT_KIND]
    it_ev = [e for e in evs if e["user_id"] == str(HOD["IT"]["_id"])]
    check("ONE calendar activity for the IT HOD, naming both departments",
          len(it_ev) == 1 and it_ev[0]["title"] == "Inter-Departmental Feedback: rate Finance, Sales")
    combined = [ln for ln in store[S.COLL_LINKS].docs if ln.get("kind") == "combined"]
    it_link = next(ln for ln in combined if ln["rater_user_id"] == str(HOD["IT"]["_id"]))
    check("ONE combined link per HOD (IT and Sales)", len(combined) == 2)
    it_mail = [m for m in mails if m["to"] == "it@co.test"]
    check("ONE invitation email to the IT HOD, with the one form link",
          len(it_mail) == 1 and f"/idf/f/{it_link['token']}" in it_mail[0]["body"]
          and "Sales" in it_mail[0]["body"] and "Finance" in it_mail[0]["body"])

    section("The combined form")
    await refused("another HOD opens IT's form", S.open_link(HOD["Sales"], it_link["token"]), 403)
    f = await S.open_link(HOD["IT"], it_link["token"])
    check("IT's link opens one form with both departments and the questions",
          f["kind"] == "combined" and f["state"] == "open"
          and [x["receiver_name"] for x in f["forms"]] == ["Finance", "Sales"] and len(f["parameters"]) == 4)
    check("…and the activity turns Pending", it_ev[0]["status"] == "Pending")
    ok_form = {"ratings": {"information": 4, "planning": 4, "task_closure": 4, "ownership": 4}, "comments": {},
               "strength": "Quick replies", "improvement": "Share plans earlier"}
    bad = {**ok_form, "ratings": {**ok_form["ratings"], "planning": 2}}       # a 2 without a comment
    forms = [{**ok_form, "giver_dept_id": str(D["IT"]), "receiver_dept_id": str(D["Sales"])},
             {**bad, "giver_dept_id": str(D["IT"]), "receiver_dept_id": str(D["Finance"])}]
    try:
        await S.submit_many(HOD["IT"], {"forms": forms})
        check("one department incomplete -> refused", False)
    except Exception as e:
        check("one department incomplete -> refused, naming it (Finance)", "Finance" in str(getattr(e, "detail", e)))
    check("…and NOTHING is stored", not store.get("idf_submissions", Coll()).docs)
    forms[1] = {**ok_form, "giver_dept_id": str(D["IT"]), "receiver_dept_id": str(D["Finance"])}
    out = await S.submit_many(HOD["IT"], {"forms": forms})
    check("one Submit stores both departments", out["submitted"] == 2 and len(store["idf_submissions"].docs) == 2)
    check("the IT activity is Completed only now (both in)", it_ev[0]["status"] == "Completed")
    check("IT's combined link is Submitted", it_link["status"] == "Submitted")
    check("the cycle is still open (Sales → IT pending)", not out["cycle_completed"])
    await refused("submitting again", S.submit_many(HOD["IT"], {"forms": forms}), 409)
    f2 = await S.open_link(HOD["IT"], it_link["token"])
    check("reopening the link says submitted", f2["state"] == "submitted")

    section("Form Links and My Feedback Forms")
    fl = await S.list_links(HRM, None)
    rows = {r["rater_name"]: r for r in fl["links"]}
    check("Form Links: one row per HOD; IT's lists both departments and is Submitted",
          len(fl["links"]) == 2 and rows["IT Head"]["receiver_name"] == "Finance, Sales"
          and rows["IT Head"]["status"] == "Submitted" and rows["IT Head"]["forms_done"] == 2)
    mf = await S.my_forms(HOD["Sales"])
    sales_link = next(ln for ln in combined if ln["rater_user_id"] == str(HOD["Sales"]["_id"]))
    check("My Feedback Forms gives the Sales HOD their combined form link",
          mf["combined_link_path"] == f"/idf/f/{sales_link['token']}")
    mails.clear()
    await S.resend_link(HRM, None, rows["Sales Head"]["id"])
    check("Resend on a combined row emails that HOD their one link",
          len(mails) == 1 and mails[0]["to"] == "sales@co.test" and sales_link["token"] in mails[0]["body"])
    await refused("resending IT's (all submitted)", S.resend_link(HRM, None, rows["IT Head"]["id"]), 409)

    section("Last form completes the cycle")
    done = await S.submit_many(HOD["Sales"], {"forms": [{**ok_form, "giver_dept_id": str(D["Sales"]),
                                                         "receiver_dept_id": str(D["IT"])}]})
    check("Sales submits its one department -> the cycle completes", done["cycle_completed"])
    check("one submission per department pair is kept (the results stay per department)",
          len(store["idf_submissions"].docs) == 3)

    print(f"\n=== {sum(results)}/{len(results)} checks passed ===")
    if sum(results) != len(results):
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
