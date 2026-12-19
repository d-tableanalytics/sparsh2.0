"""TPSC readiness: can each company's COLA scores be split by vertical?

Read-only. TPSC places a person in a vertical through their department master id
(`department_id` on the user record) -> the vertical's `department_ids`. Culture / Ownership
/ Accountability ratings and frozen Leadership scores only reach a vertical when the person
they are about carries that id. This report shows, per company, how much of that data would
land in a vertical today and how much would fall outside every vertical.

Columns:
  people        active users of the company (staff + learners)
  with_dept     of those, how many carry a department_id that exists in hrms_departments
  depts         active department masters
  coa_docs      Culture / Ownership / Accountability HOD documents in the last --months months
  rated         distinct people rated in those documents
  rated_dept    of the rated people, how many carry a valid department_id
  ls_cycles     published Leadership cycles
  ls_scored     frozen, scored Leadership rows in published cycles
  ls_dept       of those, how many leaders carry a valid department_id

Usage (from backend/):
    python scripts/tpsc_readiness.py
    python scripts/tpsc_readiness.py --company <company_id> --months 6
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import datetime

sys.path.insert(0, ".")

import certifi                                                          # noqa: E402
import motor.motor_asyncio                                              # noqa: E402

import app.db.mongodb as mongo                                          # noqa: E402
from app.config.settings import settings                                # noqa: E402

PERSON_COLLECTIONS = ("staff", "learners")
COA_COLLECTIONS = ("tpms_culture", "tpms_ownership", "tpms_accountability")


async def connect():
    """Same TLS rule as app.db.mongodb.connect_to_mongo: TLS for Atlas, not for local."""
    options = {"serverSelectionTimeoutMS": 20000, "connectTimeoutMS": 20000}
    if settings.MONGODB_URI.startswith("mongodb+srv://"):
        options.update(tls=True, tlsCAFile=certifi.where())
    client = motor.motor_asyncio.AsyncIOMotorClient(settings.MONGODB_URI, **options)
    await client.admin.command("ping")
    mongo.db_connection.client = client
    mongo.db_connection.db = client[settings.DATABASE_NAME]
    return client


def recent_periods(months: int) -> list:
    """The last `months` months as 'YYYY-MM', newest first."""
    now = datetime.utcnow()
    year, month = now.year, now.month
    out = []
    for _ in range(max(1, months)):
        out.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year, month = year - 1, 12
    return out


async def company_report(company: dict, months: int) -> dict:
    from app.models.tpms import period_tokens

    cid = str(company["_id"])
    col = mongo.get_collection

    dept_ids = {str(d["_id"]) for d in await col("hrms_departments").find(
        {"company_id": cid, "active": {"$ne": False}}, {"_id": 1}).to_list(5000)}

    # person id (and employee id alias) -> has a valid department master id
    has_dept = {}
    people = with_dept = 0
    for coll in PERSON_COLLECTIONS:
        async for u in col(coll).find({"company_id": cid, "is_active": {"$ne": False}},
                                      {"_id": 1, "department_id": 1, "employee_id": 1}):
            people += 1
            ok = str(u.get("department_id") or "") in dept_ids
            with_dept += int(ok)
            has_dept[str(u["_id"])] = ok
            if u.get("employee_id"):
                has_dept[str(u["employee_id"])] = ok

    tokens = []
    for p in recent_periods(months):
        tokens.extend(period_tokens(p))

    coa_docs = 0
    rated = set()
    for coll in COA_COLLECTIONS:
        async for d in col(coll).find({"company_id": cid, "period": {"$in": tokens}},
                                      {"ratings": 1}):
            coa_docs += 1
            for members in (d.get("ratings") or {}).values():
                rated.update(str(m) for m in (members or {}).keys())

    published = [str(c.get("cycle")) for c in await col("tpms_leadership_cycles").find(
        {"company_id": cid, "status": "published"}, {"cycle": 1}).to_list(200)]
    ls_rows = []
    if published:
        ls_rows = [r for r in await col("tpms_leadership_scores").find(
            {"company_id": cid, "cycle": {"$in": published}},
            {"subject_id": 1, "leadership_score": 1}).to_list(5000)
            if r.get("leadership_score") is not None]

    return {
        "company_id": cid,
        "name": company.get("name") or "",
        "people": people,
        "with_dept": with_dept,
        "depts": len(dept_ids),
        "coa_docs": coa_docs,
        "rated": len(rated),
        "rated_dept": sum(1 for m in rated if has_dept.get(m)),
        "ls_cycles": len(published),
        "ls_scored": len(ls_rows),
        "ls_dept": sum(1 for r in ls_rows if has_dept.get(str(r.get("subject_id")))),
    }


def pct(part: int, whole: int) -> str:
    return f"{round(part / whole * 100)}%" if whole else "-"


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--company", help="report only this company_id")
    parser.add_argument("--months", type=int, default=6,
                        help="how many recent months of C/O/A ratings to inspect (default 6)")
    args = parser.parse_args()

    client = await connect()
    try:
        from bson import ObjectId
        query = {"_id": ObjectId(args.company)} if args.company else {}
        companies = await mongo.get_collection("companies").find(
            query, {"name": 1}).to_list(5000)
        if not companies:
            print("No company found.")
            return

        rows = [await company_report(c, args.months) for c in companies]
        header = (f"{'company':<28}{'people':>7}{'with_dept':>10}{'depts':>6}"
                  f"{'coa_docs':>9}{'rated':>6}{'rated_dept':>11}"
                  f"{'ls_cycles':>10}{'ls_scored':>10}{'ls_dept':>8}")
        print(header)
        print("-" * len(header))
        for r in sorted(rows, key=lambda x: x["name"].lower()):
            print(f"{r['name'][:27]:<28}{r['people']:>7}"
                  f"{r['with_dept']:>5} {pct(r['with_dept'], r['people']):>4}"
                  f"{r['depts']:>6}{r['coa_docs']:>9}{r['rated']:>6}"
                  f"{r['rated_dept']:>6} {pct(r['rated_dept'], r['rated']):>4}"
                  f"{r['ls_cycles']:>10}{r['ls_scored']:>10}"
                  f"{r['ls_dept']:>4} {pct(r['ls_dept'], r['ls_scored']):>3}")
        print()
        print("A low with_dept / rated_dept / ls_dept share means automatic COLA for verticals")
        print("will have low coverage: fill department_id on those users (People / Users screen),")
        print("or enter COLA values manually in TPSC until it is filled.")
    finally:
        client.close()


if __name__ == "__main__":
    asyncio.run(main())
