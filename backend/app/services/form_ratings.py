"""Per-person totals from the TPMS rating-matrix forms (Culture, Ownership, Accountability).

Shared by IRM (each person's own score) and TPSC (a vertical's score = the pooled totals of
its people). Moved here unchanged from irm_service._form_totals so both read the ratings the
same way.
"""
from typing import Dict

from app.db.mongodb import get_collection
from app.models.forms import SCALE_MAX, submission_collection
from app.models.tpms import period_tokens


async def form_totals(company_id: str, period: str, form_type: str,
                      people: Dict[str, dict]) -> Dict[str, dict]:
    """{person_id: {"points": Σ rating, "max_points": n × SCALE_MAX, "ratings": n}}

    Rating matrices store one cell per (criterion, member) — ratings.{code}.{member_id}
    — so a member rated on 3 of 5 criteria is scored out of 3, not penalised for the
    two the HOD skipped.
    """
    coll = submission_collection(form_type)
    totals = {pid: {"points": 0.0, "max_points": 0.0, "ratings": 0} for pid in people}
    if not coll:
        return totals

    # employee_id → person_id, because a cell may be keyed by either.
    alias = {str(p["employee_id"]): pid for pid, p in people.items() if p.get("employee_id")}

    docs = await get_collection(coll).find({
        "company_id": str(company_id),
        "period": {"$in": period_tokens(period)},
    }).to_list(2000)

    for d in docs:
        for _code, members in (d.get("ratings") or {}).items():
            for member_id, cell in (members or {}).items():
                pid = member_id if member_id in totals else alias.get(str(member_id))
                if pid is None:
                    continue
                rating = (cell or {}).get("rating")
                if not isinstance(rating, (int, float)):
                    continue
                row = totals[pid]
                row["points"] += float(rating)
                row["max_points"] += float(SCALE_MAX)
                row["ratings"] += 1
    return totals
