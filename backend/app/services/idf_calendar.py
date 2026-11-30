"""Inter-Departmental Feedback on the TPMS Calendar.

The feedback-form activities and the IDF meetings (results meeting, action-plan meetings) are
shown on the TPMS Calendar — not on the main (session) Calendar, which leaves them out (see
calendar_utils.exclude_tpms). They stay stored where they always were; this only reads them and
shapes them like TPMS calendar items, marked `source: "idf"` so the calendar shows them read-only
(they are completed / moved by the feedback module itself, not by Mark Done / Reschedule / Delete).
"""
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from app.db.mongodb import get_collection

FEEDBACK_KIND = "idf_feedback"
RESULTS_MEETING_KIND = "idf_results_meeting"
ACTION_MEETING_KIND = "idf_action_meeting"
IDF_KINDS = (FEEDBACK_KIND, RESULTS_MEETING_KIND, ACTION_MEETING_KIND)
ACTIVITY_NAME = {FEEDBACK_KIND: "Inter-Departmental Feedback",
                 RESULTS_MEETING_KIND: "IDF Results Meeting",
                 ACTION_MEETING_KIND: "IDF Action Plan Meeting"}
CAL_COLLECTIONS = ("STAFF_CALENDER", "LEARNER_CALENDER")
IST = timezone(timedelta(hours=5, minutes=30))


def _ist_parts(start: str):
    """(YYYY-MM-DD, HH:MM) in India time. Meetings are stored as UTC ('…Z'); the feedback
    deadline is a plain local date-time, so it is taken as it is."""
    s = str(start or "")
    if s.endswith("Z") or "+" in s[10:]:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(IST)
            return d.date().isoformat(), d.strftime("%H:%M")
        except ValueError:
            pass
    return s[:10], s[11:16]


def _status(e: dict, day: str, today: str, now_utc: str) -> str:
    if e.get("kind") == FEEDBACK_KIND:
        st = e.get("idf_status") or "Scheduled"
        if st in ("Scheduled", "Pending") and day and day < today:
            return "Overdue"
        return st
    # A meeting reads Completed once it has ended.
    return "Completed" if str(e.get("end") or "") and str(e.get("end")) < now_utc else "Scheduled"


async def calendar_items(user: dict, year: int, month: int, company_id: Optional[str],
                         activity: Optional[str] = None, status: Optional[str] = None) -> List[dict]:
    from app.services.idf_service import is_hr, is_md
    role = (user.get("role") or "").lower()
    is_client = role in {"clientadmin", "clientuser"}
    query: dict = {"kind": {"$in": list(IDF_KINDS)}, "deleted_at": None}
    if is_client:
        query["company_id"] = str(user.get("company_id") or "")
    elif company_id:
        query["company_id"] = company_id
    # Client Admin, the MD and HR run the feedback for the whole company; anyone else sees the
    # activities and meetings they are on.
    self_scoped = is_client and not (role == "clientadmin" or is_md(user) or is_hr(user))

    # The month in India time — a UTC start can sit on the previous day, so read one day wider.
    first = date(year, month, 1)
    nxt = date(year + (month == 12), month % 12 + 1, 1)
    query["start"] = {"$gte": (first - timedelta(days=1)).isoformat(), "$lt": (nxt + timedelta(days=1)).isoformat()}
    prefix = f"{year:04d}-{month:02d}"

    uid = str(user.get("_id") or "")
    today = datetime.now(IST).date().isoformat()
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    names: dict = {}
    out: List[dict] = []
    for coll in CAL_COLLECTIONS:
        for e in await get_collection(coll).find(query).to_list(2000):
            members = [str(m) for m in (e.get("assigned_member_ids") or [])]
            invited = uid in members
            mine = str(e.get("user_id") or "") == uid
            if self_scoped and not (invited or mine):
                continue
            day, hhmm = _ist_parts(e.get("start"))
            if not day.startswith(prefix):
                continue
            kind = e.get("kind")
            act = ACTIVITY_NAME[kind]
            st = _status(e, day, today, now_utc)
            if (activity and activity != act) or (status and status != st):
                continue
            cid = str(e.get("company_id") or "")
            if cid and cid not in names:
                from bson import ObjectId
                try:
                    c = await get_collection("companies").find_one({"_id": ObjectId(cid)}, {"name": 1})
                except Exception:
                    c = None
                names[cid] = (c or {}).get("name") or ""
            out.append({
                "id": str(e["_id"]), "source": "idf", "kind": kind,
                "title": e.get("title") or act, "description": e.get("description") or "",
                "date": day,
                # The feedback activity is a deadline date — its time is not meaningful.
                "time": "" if kind == FEEDBACK_KIND else hhmm,
                "start": str(e.get("start") or ""), "end": str(e.get("end") or ""),
                "activity": act, "company_id": cid, "company": names.get(cid, ""),
                "status": st, "member_ids": members, "invited_count": len(members),
                "mine": False, "is_doer": invited,
                "meeting_link": e.get("meeting_link") or "", "location": e.get("location") or "",
                "my_rsvp": ((e.get("rsvp") or {}).get(uid) or {}).get("response") or "",
                "idf_cycle_id": str(e.get("idf_cycle_id") or ""), "idf_action_id": str(e.get("idf_action_id") or ""),
                # Shaped like a TPMS item so the calendar renders it; nothing here is editable.
                "departments": [], "staff_ids": [], "comment": "", "reschedule_count": 0,
                "learner_done": False, "completed_at": e.get("completed_at"), "upload_required": False,
                "upload_count": 0, "reminder_count": 0, "scheduled_by": "", "scheduled_by_name": "",
                "batch_id": "",
            })
    return out
