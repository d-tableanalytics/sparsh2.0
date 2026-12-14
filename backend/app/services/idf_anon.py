"""Inter-Departmental Feedback — rater anonymity.

A rated department sees its own ratings and scores, never WHICH department gave them. Only the MD
and the Sparsh Admin (and HR / Client Admin, who run the process but head no rated department)
see the rating departments' names; the department's HOD — and whoever owns its action plan —
sees "Department A", "Department B", … instead.

  * The letters are dealt by a keyed hash of (cycle, rated department, rater), not alphabetically,
    so knowing the list of departments does not decode them. They stay the same everywhere for
    that cycle and department (report, action plan, My Actions, exports).
  * With fewer than MIN_RATERS rating departments, letters would still be easy to guess: every
    rater then becomes the same "A rating department" and the rater-by-rater table is withheld.

Everything here is applied on the server, so the names never reach the browser or a download.
"""
import hashlib
import hmac
import re
from typing import Callable, Dict, Iterable, Optional, Tuple

MIN_RATERS = 3
GENERIC = "A rating department"


def _secret() -> bytes:
    from app.config.settings import settings
    return (getattr(settings, "SECRET_KEY", "") or "idf").encode()


def raters_of(cycle: dict, dept_id: str) -> list:
    """The departments that submitted ratings of `dept_id` in this cycle."""
    return sorted({p["giver_name"] for p in cycle.get("pairs") or []
                   if p.get("receiver_dept_id") == dept_id and p.get("status") == "Completed" and p.get("giver_name")},
                  key=str.lower)


def enough_raters(cycle: dict, dept_id: str) -> bool:
    return len(raters_of(cycle, dept_id)) >= MIN_RATERS


def alias_map(cycle: dict, dept_id: str) -> Dict[str, str]:
    """Rater name -> its alias for this cycle and rated department."""
    everyone = {p["giver_name"] for p in cycle.get("pairs") or []
                if p.get("receiver_dept_id") == dept_id and p.get("giver_name")}
    if not enough_raters(cycle, dept_id):
        return {n: GENERIC for n in everyone}
    salt = f"{cycle.get('_id')}:{dept_id}:".encode()

    def order(n: str) -> str:
        return hmac.new(_secret(), salt + n.encode(), hashlib.sha256).hexdigest()
    return {n: f"Department {chr(65 + i) if i < 26 else i + 1}" for i, n in enumerate(sorted(everyone, key=order))}


def masker(aliases: Optional[Dict[str, str]]) -> Tuple[Callable, Callable]:
    """(name, text): hide rater names in a value (exact name) or in free text (whole words)."""
    if not aliases:
        return (lambda v: v), (lambda t: t)
    pats = [(re.compile(r"(?<![\w])" + re.escape(n) + r"(?![\w])"), a)
            for n, a in sorted(aliases.items(), key=lambda kv: -len(kv[0]))]

    def name(v):
        return aliases.get(v, v) if v else v

    def text(t):
        if not t or not isinstance(t, str):
            return t
        for p, a in pats:
            t = p.sub(a, t)
        return t
    return name, text


def masked_steps(a: dict, from_label: Optional[str]) -> list:
    """An action's steps with the rater's name replaced. Rebuilt rather than text-replaced:
    replacing "HR" would also hit "the MD and HR hold…"."""
    from app.services.idf_analysis import _steps
    if not a.get("steps"):
        return []
    return _steps(a.get("band"), dept=a.get("department"), weakest=a.get("parameter"), lowest=from_label,
                  target=a.get("target_date"), rescore=a.get("rescore_date"),
                  drop=a.get("type") == "Strengthen (score drop)", coach=a.get("coach_department"),
                  company=a.get("type") == "Company-wide repair")


def mask_action(out: dict, raw: dict, label: Optional[str]) -> dict:
    """An action as the rated side may see it: the rater replaced by `label`."""
    if not raw.get("feedback_from"):
        return out
    out = dict(out)
    out["feedback_from"] = label
    out["steps"] = masked_steps(raw, label)
    return out


async def cycles_by_id(ids: Iterable[str]) -> Dict[str, dict]:
    from bson import ObjectId
    from app.db.mongodb import get_collection
    oids = []
    for i in set(i for i in ids if i):
        try:
            oids.append(ObjectId(str(i)))
        except Exception:
            pass
    if not oids:
        return {}
    return {str(c["_id"]): c for c in await get_collection("idf_cycles").find({"_id": {"$in": oids}}).to_list(len(oids))}


async def mask_actions_for_rated(actions: list, raws: Dict[str, dict]) -> list:
    """The rated department's own actions: each rater shown by its alias for that cycle."""
    cycles = await cycles_by_id(raws[a["id"]].get("cycle_id") for a in actions if a["id"] in raws)
    out = []
    for a in actions:
        raw = raws.get(a["id"]) or {}
        cyc = cycles.get(str(raw.get("cycle_id") or ""))
        if raw.get("feedback_from"):
            label = alias_map(cyc, raw.get("department_id")).get(raw["feedback_from"], GENERIC) if cyc else GENERIC
            a = mask_action(a, raw, label)
        out.append(a)
    return out


def sees_all_raters(user: dict) -> bool:
    """MD and Sparsh Admin: always the full picture."""
    from app.services.idf_service import _is_staff_admin, is_md
    return _is_staff_admin(user) or is_md(user)


async def is_rated_side(user: dict, a: dict) -> bool:
    """The viewer heads the action's (rated) department, or owns its action — and is not the MD
    or a Sparsh Admin. They must not learn who gave the feedback."""
    if sees_all_raters(user):
        return False
    uid = str(user.get("_id") or "")
    if uid and str(a.get("owner_user_id") or "") == uid:
        return True
    if not a.get("department_id"):
        return False
    from app.services.idf_service import _my_dept_ids
    return a["department_id"] in await _my_dept_ids(user, a["company_id"])


async def rated_side_ids(a: dict) -> set:
    """User ids on the rated side of an action: its owner and its department's HODs."""
    from app.services.idf_service import departments
    ids = {str(a.get("owner_user_id") or "")} - {""}
    if a.get("department_id"):
        for d in await departments(a["company_id"]):
            if d["id"] == a["department_id"]:
                ids |= {h["id"] for h in d["heads"]}
    return ids
