"""TPSC source adapters — where a metric's value comes from when it is not typed in.

Every adapter has the same contract, which is also the contract a future module (ORM, DRM,
training, IDF, TPMS calendar) implements to feed TPSC:

    async def fetch(ctx: SourceContext, params: dict) -> {target: {"value", "status", "detail"}}

`target` is a vertical id, or None for a company-wide cell. `status` is ok / na / pending
(tpsc_models VALUE_*): `pending` = the module has nothing yet, `na` = the module has a
definite "no score" (e.g. too few leaders to publish anonymously). `detail` explains the
number — counts and coverage — and never identifies an individual rater or leader.

A person reaches a vertical through their department master id (`department_id`) being
in the vertical's `department_ids`. People in no vertical are counted as unmapped.
"""
from dataclasses import dataclass, field
from statistics import mean
from typing import Awaitable, Callable, Dict, List, Optional

from bson import ObjectId

from app.db.mongodb import get_collection
from app.models.tpsc import (
    LEADERSHIP_BOTH_MONTHS, LEADERSHIP_CLOSING_MONTH, SOURCE_COLA_FORMS, SOURCE_LEADERSHIP,
    VALUE_NA, VALUE_OK, VALUE_PENDING,
)
from app.services.form_ratings import form_totals

PERSON_COLLECTIONS = ("staff", "learners")
COLA_FORM_TYPES = {"culture", "ownership", "accountability"}

# Reasons carried in detail["reason"] when a value is not OK.
R_NO_RATINGS = "no_ratings"
R_NO_MEMBERS = "no_members"
R_CYCLE_NOT_PUBLISHED = "cycle_not_published"
R_NOT_CLOSING_MONTH = "not_cycle_closing_month"
R_ANONYMITY_FLOOR = "anonymity_floor"


@dataclass
class SourceContext:
    company_id: str
    period: str
    verticals: List[dict]                 # active verticals of the governing configuration
    rules: dict
    targets: List[Optional[str]]          # vertical ids (or None) this metric needs
    _people: Optional[Dict[str, dict]] = field(default=None, repr=False)

    async def people(self) -> Dict[str, dict]:
        """Active people of the company: {person_id: {employee_id, department_id}}."""
        if self._people is None:
            out = {}
            for coll in PERSON_COLLECTIONS:
                rows = await get_collection(coll).find(
                    {"company_id": str(self.company_id), "is_active": {"$ne": False}},
                    {"_id": 1, "employee_id": 1, "emp_id": 1, "emp_code": 1, "department_id": 1},
                ).to_list(10000)
                for u in rows:
                    out[str(u["_id"])] = {
                        "employee_id": u.get("employee_id") or u.get("emp_id") or u.get("emp_code"),
                        "department_id": str(u.get("department_id") or "") or None,
                    }
            self._people = out
        return self._people

    def members(self, people: Dict[str, dict], target: Optional[str]) -> List[str]:
        """Person ids belonging to a vertical (all people for a company-wide cell)."""
        if target is None:
            return list(people)
        v = next((x for x in self.verticals if str(x.get("id")) == str(target)), None)
        depts = {str(d) for d in (v or {}).get("department_ids") or []}
        return [pid for pid, p in people.items() if p.get("department_id") in depts]

    def mapped(self, people: Dict[str, dict]) -> set:
        depts = {str(d) for v in self.verticals for d in v.get("department_ids") or []}
        return {pid for pid, p in people.items() if p.get("department_id") in depts}


def _cell(value, status, **detail) -> dict:
    return {"value": value, "status": status, "detail": detail}


# ─────────────────────────────────────────────────────────────
# Culture / Ownership / Accountability (TPMS rating matrices)
# ─────────────────────────────────────────────────────────────
async def fetch_cola_forms(ctx: SourceContext, params: dict) -> Dict[Optional[str], dict]:
    """A vertical's score = Σ ratings of its people ÷ (n × 5) × 100 — the same pooled formula
    TPMS uses for the company (tpms_score_service.activity_score_pct), restricted to the
    vertical's people."""
    form_type = str((params or {}).get("form_type") or "").lower()
    if form_type not in COLA_FORM_TYPES:
        raise ValueError(f"cola_forms needs params.form_type in {sorted(COLA_FORM_TYPES)}")
    people = await ctx.people()
    totals = await form_totals(ctx.company_id, ctx.period, form_type, people)
    rated_all = {pid for pid, t in totals.items() if t["ratings"]}
    unmapped_rated = len(rated_all - ctx.mapped(people))

    out = {}
    for target in ctx.targets:
        members = ctx.members(people, target)
        if not members:
            out[target] = _cell(None, VALUE_PENDING, reason=R_NO_MEMBERS, form_type=form_type,
                                members=0, rated=0, ratings=0, coverage=None,
                                unmapped_rated=unmapped_rated)
            continue
        points = sum(totals[p]["points"] for p in members)
        max_points = sum(totals[p]["max_points"] for p in members)
        rated = sum(1 for p in members if totals[p]["ratings"])
        detail = {"form_type": form_type, "members": len(members), "rated": rated,
                  "ratings": sum(totals[p]["ratings"] for p in members),
                  "coverage": round(rated / len(members) * 100, 1),
                  "unmapped_rated": unmapped_rated}
        if not max_points:
            out[target] = _cell(None, VALUE_PENDING, reason=R_NO_RATINGS, **detail)
        else:
            out[target] = _cell(points / max_points * 100, VALUE_OK, **detail)
    return out


# ─────────────────────────────────────────────────────────────
# Leadership (published, frozen cycle scores)
# ─────────────────────────────────────────────────────────────
def leadership_cycle_for(period: str, month_mapping: str) -> Optional[str]:
    """The 2-month cycle whose score applies to `period`, or None.
    both_months: the cycle containing the month. closing_month: only its second month."""
    from app.models.leadership import cycle_code
    year, month = int(period[:4]), int(period[5:])
    if month_mapping == LEADERSHIP_CLOSING_MONTH and month % 2 == 1:
        return None
    return cycle_code(year, month)


async def fetch_leadership(ctx: SourceContext, params: dict) -> Dict[Optional[str], dict]:
    """A vertical's score = mean of its leaders' frozen scores in the cycle, only once the
    cycle is published, and only when at least `min_leaders` leaders are scored — a
    vertical average over one or two leaders would disclose their individual scores."""
    ls_rules = (ctx.rules or {}).get("leadership") or {}
    mapping = ls_rules.get("month_mapping", LEADERSHIP_BOTH_MONTHS)
    floor = int(ls_rules.get("min_leaders", 3))
    cycle = leadership_cycle_for(ctx.period, mapping)
    if not cycle:
        return {t: _cell(None, VALUE_NA, reason=R_NOT_CLOSING_MONTH, month_mapping=mapping)
                for t in ctx.targets}
    cyc = await get_collection("tpms_leadership_cycles").find_one(
        {"company_id": str(ctx.company_id), "cycle": cycle})
    if not cyc or cyc.get("status") != "published":
        return {t: _cell(None, VALUE_PENDING, reason=R_CYCLE_NOT_PUBLISHED, cycle=cycle,
                         cycle_status=(cyc or {}).get("status")) for t in ctx.targets}

    rows = [r for r in await get_collection("tpms_leadership_scores").find(
        {"company_id": str(ctx.company_id), "cycle": cycle}).to_list(5000)
        if r.get("leadership_score") is not None]
    # Leaders may have left since the cycle: look their department up whatever their status.
    dept_of: Dict[str, Optional[str]] = {}
    oids = []
    for r in rows:
        try:
            oids.append(ObjectId(str(r.get("subject_id"))))
        except Exception:
            pass
    for coll in PERSON_COLLECTIONS:
        for u in await get_collection(coll).find({"_id": {"$in": oids}}, {"department_id": 1}).to_list(10000):
            dept_of[str(u["_id"])] = str(u.get("department_id") or "") or None

    out = {}
    for target in ctx.targets:
        if target is None:
            scores = [float(r["leadership_score"]) for r in rows]
        else:
            v = next((x for x in ctx.verticals if str(x.get("id")) == str(target)), None)
            depts = {str(d) for d in (v or {}).get("department_ids") or []}
            scores = [float(r["leadership_score"]) for r in rows
                      if dept_of.get(str(r.get("subject_id"))) in depts]
        detail = {"cycle": cycle, "leaders": len(scores), "min_leaders": floor}
        if len(scores) < floor:
            out[target] = _cell(None, VALUE_NA, reason=R_ANONYMITY_FLOOR, **detail)
        else:
            out[target] = _cell(mean(scores), VALUE_OK, **detail)
    return out


# ─────────────────────────────────────────────────────────────
# Registry
# ─────────────────────────────────────────────────────────────
Fetcher = Callable[[SourceContext, dict], Awaitable[Dict[Optional[str], dict]]]

SOURCES: Dict[str, Fetcher] = {
    SOURCE_COLA_FORMS: fetch_cola_forms,
    SOURCE_LEADERSHIP: fetch_leadership,
}


def is_auto(source_type: Optional[str]) -> bool:
    return source_type in SOURCES
