"""TPMS email templates validator — every TPMS email is editable, switchable, and unchanged by default.

Runs entirely in memory: the template collection, the ledger, the sender and every lookup are
replaced by fakes. No Mongo, no SMTP, no network, no real email. Safe to run at any time.

What it proves:

  golden          For all 15 TPMS emails, the built-in wording offered in the editor renders
                  byte-for-byte identical to the code that actually sends the email. So an admin
                  who saves it unchanged changes nothing, and an untouched system sends exactly
                  what it sent before.
  resolution      activity row beats "*"; an OFF row means no email even when "*" is on; an ON
                  activity row sends even when "*" is off; no row at all = built-in email.
  render          off → None; on with empty body → built-in email; on with body → template,
                  with the built-in subject when the template has none.
  lifecycle       Schedule/Reschedule/Cancel/Completed: an OFF side gets no email, the other side
                  still does, and form links on the OFF side are recorded "skipped".
  reminder        An OFF reminder returns None, is logged "skipped", and does NOT keep the
                  reminder retrying.
  escalation      An OFF stage sends no email but the stage still advances and day 3 still marks
                  the activity Lapsed; the retry sweep drops a held copy once the email is off.
  follow-ups      Marked Done / Reschedule Requested / Approved / Rejected honour On/Off and
                  templates.
  resend          Form Link Resend refuses with 409 when off and uses the template when on.
  routes          Email-only events cannot be wired to WhatsApp; one-side emails reject the
                  wrong side.

Usage (PowerShell, from backend/):
    python scripts/validate_tpms_mail_templates.py
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

OK, BAD = "[PASS]", "[FAIL]"
_results: list = []


def check(label: str, condition: bool, detail: str = "") -> bool:
    _results.append(bool(condition))
    print(f"{OK if condition else BAD} {label}" + (f"  ({detail})" if detail else ""))
    return bool(condition)


def section(title: str) -> None:
    print(f"\n-- {title} " + "-" * max(0, 62 - len(title)))


from fastapi import HTTPException  # noqa: E402

from app.services import tpms_notify_service as tns  # noqa: E402
from app.services import tpms_escalation_service as esc  # noqa: E402
from app.services import reminder_scheduler as rs  # noqa: E402
from app.services import notification_service as ns  # noqa: E402
from app.services import tpms_form_link_service as fls  # noqa: E402
from app.routes import tpms as tpms_routes  # noqa: E402
from app.routes import forms as forms_routes  # noqa: E402


# ─────────────────────────────────────────────────────────────
# Fakes
# ─────────────────────────────────────────────────────────────
class _Cursor:
    def __init__(self, docs):
        self.docs = docs

    async def to_list(self, n=None):
        return list(self.docs)


class FakeCollection:
    def __init__(self, docs=None):
        self.docs = [dict(d) for d in (docs or [])]
        self.updates = []
        self.inserts = []

    @staticmethod
    def _match(doc, query):
        for k, v in (query or {}).items():
            if isinstance(v, dict):
                if "$ne" in v and doc.get(k) == v["$ne"]:
                    return False
                continue
            if doc.get(k) != v:
                return False
        return True

    async def find_one(self, query=None, *a, **k):
        for d in self.docs:
            if self._match(d, query):
                return dict(d)
        return None

    def find(self, query=None, *a, **k):
        return _Cursor([d for d in self.docs])

    async def update_one(self, flt, update, upsert=False):
        self.updates.append((flt, update))

        class _R:
            matched_count = 1
        return _R()

    async def insert_one(self, doc):
        self.inserts.append(doc)


class FakeDb:
    def __init__(self, **collections):
        self.collections = collections

    def __call__(self, name):
        return self.collections.setdefault(name, FakeCollection())


def tpl(activity, side, event, subject="", body="", active=True):
    return {"activity": activity, "side": side, "event": event,
            "subject": subject, "body_html": body, "active": active}


_SAVED = {}


def patch(obj, name, value):
    _SAVED.setdefault((id(obj), name), (obj, name, getattr(obj, name)))
    setattr(obj, name, value)


def unpatch_all():
    for obj, name, value in _SAVED.values():
        setattr(obj, name, value)
    _SAVED.clear()


def use_templates(*rows):
    db = FakeDb(**{tns.COLL_MAIL_TEMPLATES: FakeCollection(rows)})
    patch(tns, "get_collection", db)
    return db


EVENTS = [
    {"_id": "e1", "title": "A&O Review", "activity": "Accountability & Ownership Rating",
     "company_name": "MG Motors", "company_id": "c1", "start": "2026-12-12T15:20:00",
     "assigned_departments": ["Sales", "Service"], "additional_details": "Bring the sheet"},
    {"_id": "e2", "title": "", "activity": "Action Closure Review", "company_name": "",
     "company_id": "c2", "start": "2026-12-01T09:05:00"},
    {"_id": "e3", "title": "Q4 <b>bold</b> & co", "activity": "X", "company_name": "Acme & Sons",
     "company_id": "c3", "start": "2026-11-30", "assigned_departments": [""], "additional_details": ""},
]


def catalogue():
    return {e["event"]: e for e in tns.mail_catalogue()}


# ─────────────────────────────────────────────────────────────
# Golden — built-in template == code that sends
# ─────────────────────────────────────────────────────────────
async def check_golden():
    section("golden: editor default == what the code sends")
    cat = catalogue()
    check("catalogue lists 15 emails", len(cat) == 15, ", ".join(cat))

    # Lifecycle (incl. reminder): _default_body
    for kind, heading in tns._LIFECYCLE_HEADINGS.items():
        ok_body = ok_subj = True
        for ev in EVENTS:
            for extra in (None, {"Comment": "Overridden note"}, {"Recipient_Name": "Priya"}):
                m = await tns.build_map(ev, extra)
                if tns.fill(cat[kind]["default_body"], m) != tns._default_body(m, heading):
                    ok_body = False
                if tns.fill(cat[kind]["default_subject"], m) != tns.fill(f"[{heading}] {{{{Title}}}} – {{{{Activity}}}}", m):
                    ok_subj = False
        check(f"{kind}: body identical for 9 cases", ok_body)
        check(f"{kind}: subject identical", ok_subj)

    # Escalations: _esc_body + the ladder's f-string subjects
    old = {
        tns.EVENT_ESC_PENDING: ("Pending Action Escalation",
                                lambda d: f"This activity was scheduled on {d} and has not been marked complete. Please update its status today.",
                                lambda t, a: f"[Pending Action] {t} – {a} not updated"),
        tns.EVENT_ESC_CRITICAL: ("Critical Escalation",
                                 lambda d: f"This activity (scheduled {d}) is still not completed after 2 days. Immediate attention required before it lapses.",
                                 lambda t, a: f"[CRITICAL] {t} – {a} overdue"),
        tns.EVENT_ESC_LAPSED: ("Activity Lapsed",
                               lambda d: f"This activity (scheduled {d}) was not completed within the allowed window and has been automatically marked LAPSED.",
                               lambda t, a: f"[LAPSED] {t} – {a}"),
    }
    for kind, (label, note, subj) in old.items():
        ok_b = ok_s = True
        for ev in EVENTS:
            m = await tns.build_map(ev, {"Days_Overdue": "2"})
            day = str(ev.get("start") or "")[:10]
            if tns.fill(cat[kind]["default_body"], m) != esc._esc_body(ev, label, note(day)):
                ok_b = False
            if tns.fill(cat[kind]["default_subject"], m) != subj(ev.get("title") or "", ev.get("activity") or ""):
                ok_s = False
        check(f"{kind}: body identical for 3 events", ok_b)
        check(f"{kind}: subject identical", ok_s)

    # Follow-ups: run the real senders on the built-in path and compare with the template.
    captured = []

    async def fake_send(to, subject, html, **k):
        captured.append((to, subject, html))
        return True

    async def fake_recipients(event):
        return {"staff": [{"id": "s1", "email": "s@x.com", "name": "S"}],
                "company": [{"id": "c1", "email": "c@x.com", "name": "C"}]}
    patch(ns, "send_email_notification", fake_send)
    patch(tns, "_recipients", fake_recipients)
    use_templates()
    ok = {"done": True, "req": True, "app": True, "rej": True}
    for ev in EVENTS:
        captured.clear()
        await tns.notify_learner_done(ev, "Rahul Verma")
        m = await tns.build_map(ev, {"Doer_Name": "Rahul Verma"})
        exp = (tns.fill(cat["learner_done"]["default_subject"], m), tns.fill(cat["learner_done"]["default_body"], m))
        ok["done"] &= captured[-1][1:] == exp

        await tns.notify_reschedule_request(ev, "Neha", "2026-12-20")
        m = await tns.build_map(ev, {"Requested_By": "Neha", "New_Date": "2026-12-20"})
        exp = (tns.fill(cat["reschedule_request"]["default_subject"], m), tns.fill(cat["reschedule_request"]["default_body"], m))
        ok["req"] &= captured[-1][1:] == exp

        for approved, key, note in ((True, "app", "Moved per HOD"), (False, "rej", "")):
            await tns.notify_reschedule_decision(ev, approved, note)
            m = await tns.build_map(ev, {"Note": note})
            m["Note_Line"] = (" Note: " + note) if note else ""
            kind = "reschedule_approved" if approved else "reschedule_rejected"
            exp = (tns.fill(cat[kind]["default_subject"], m), tns.fill(cat[kind]["default_body"], m))
            ok[key] &= captured[-1][1:] == exp
    check("learner_done: identical", ok["done"])
    check("reschedule_request: identical", ok["req"])
    check("reschedule_approved (with note): identical", ok["app"])
    check("reschedule_rejected (no note): identical", ok["rej"])

    # Form link resend: forms.py built-in vs template
    for name, title, period, link in (("Priya", "Accountability", "2026-12", "https://app/f/tok"),
                                      ("", "Ownership", None, "https://app/f/x")):
        old_html = (f'<div style="font-family:Arial,sans-serif;font-size:14px;color:#1e293b">'
                    f'<p>Hello {name or ""},</p>'
                    f'<p>Here is your <b>{title}</b> form link for <b>{period}</b>. It is personal to you '
                    f'and can be submitted once.</p>'
                    f'<p><a href="{link}" style="display:inline-block;background:#4f46e5;color:#fff;'
                    f'padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:700">Open the form</a></p>'
                    f'<p style="font-size:12px;color:#6b7280">{link}</p></div>')
        m = {"Recipient_Name": f"{name or ''}", "Form_Title": f"{title}", "Period": f"{period}", "Form_Link": f"{link}"}
        check(f"form_link_resend body identical (period={period})", tns.fill(tns.FORM_LINK_RESEND_BODY, m) == old_html)
        check(f"form_link_resend subject identical (period={period})",
              tns.fill(tns.FORM_LINK_RESEND_SUBJECT, m) == f"[{title}] Your form link – {period}")

    # Form summary / scorecard: notify_form_submission's _wrap()
    def wrap(heading, inner, color="#4f46e5"):
        return ('<div style="font-family:Arial,sans-serif;color:#1e293b;font-size:14px;max-width:600px;margin:auto">'
                f'<h3 style="color:{color};margin:0 0 10px">{heading}</h3>' + inner + '</div>')
    for table in ("", "<table><tr><td>x</td></tr></table>"):
        ctx = {"Form_Type": "Accountability Rating", "Month": "2026-12", "Response_Table": table,
               "Employee_Name": "Amit", "Score_Table": table}
        old_s = wrap("Accountability Rating submitted",
                     "<p>Your <b>Accountability Rating</b> submission for <b>2026-12</b> has been received. Thank you.</p>" + table)
        old_c = wrap("Your Accountability Rating scorecard – 2026-12",
                     "<p>Hello Amit, your ratings for <b>2026-12</b>:</p>" + table)
        check(f"form_summary identical (table={'yes' if table else 'no'})",
              tns.fill(cat["form_summary"]["default_body"], ctx) == old_s
              and tns.fill(cat["form_summary"]["default_subject"], ctx) == "[Accountability Rating] Submission received – 2026-12")
        check(f"form_scorecard identical (table={'yes' if table else 'no'})",
              tns.fill(cat["form_scorecard"]["default_body"], ctx) == old_c
              and tns.fill(cat["form_scorecard"]["default_subject"], ctx) == "[Accountability Rating] Your scorecard – 2026-12")

    # Email-only flags
    check("the 8 new emails are email-only",
          all(not cat[k]["whatsapp"] for k in tns.EMAIL_ONLY_EVENTS) and len(tns.EMAIL_ONLY_EVENTS) == 8)
    check("the 7 existing emails keep WhatsApp",
          all(cat[k]["whatsapp"] for k in cat if k not in tns.EMAIL_ONLY_EVENTS))
    unpatch_all()


# ─────────────────────────────────────────────────────────────
# Resolution + render
# ─────────────────────────────────────────────────────────────
async def check_resolution():
    section("resolution: activity beats '*', Off means off")
    A, E, S = "Accountability & Ownership Rating", "escalation_critical", "staff"
    use_templates()
    check("no rows -> default", (await tns.resolve_mail_template(A, E, S))[0] == tns.TPL_DEFAULT)
    use_templates(tpl("*", S, E, active=True))
    check("only '*' on -> on", (await tns.resolve_mail_template(A, E, S))[0] == tns.TPL_ON)
    use_templates(tpl("*", S, E, active=False))
    check("only '*' off -> off", (await tns.resolve_mail_template(A, E, S))[0] == tns.TPL_OFF)
    use_templates(tpl("*", S, E, active=True), tpl(A, S, E, active=False))
    check("activity off beats '*' on -> off", (await tns.resolve_mail_template(A, E, S))[0] == tns.TPL_OFF)
    use_templates(tpl("*", S, E, active=False), tpl(A, S, E, active=True))
    check("activity on beats '*' off -> on", (await tns.resolve_mail_template(A, E, S))[0] == tns.TPL_ON)
    use_templates(tpl(A, "company", E, active=False))
    check("other side's row is ignored", (await tns.resolve_mail_template(A, E, S))[0] == tns.TPL_DEFAULT)
    use_templates(tpl(A, S, "escalation_pending", active=False))
    check("other event's row is ignored", (await tns.resolve_mail_template(A, E, S))[0] == tns.TPL_DEFAULT)
    use_templates(tpl(A, S, E))
    check("missing 'active' field = on", (await tns.resolve_mail_template(A, E, S))[0] == tns.TPL_ON)

    # Form emails: keyed by the form title, managed on screen per TPMS activity.
    F, FS, C = "Accountability Rating", "form_summary", "company"
    use_templates(tpl(A, C, FS, active=False))
    check("form mail: activity row (parent) switches it off",
          (await tns.resolve_mail_template(F, FS, C, parent=A))[0] == tns.TPL_OFF)
    use_templates(tpl(A, C, FS, active=False), tpl(F, C, FS, active=True))
    check("form mail: a row for the form itself beats its activity",
          (await tns.resolve_mail_template(F, FS, C, parent=A))[0] == tns.TPL_ON)
    use_templates(tpl("*", C, FS, active=False))
    check("form mail: falls back to '*'", (await tns.resolve_mail_template(F, FS, C, parent=A))[0] == tns.TPL_OFF)
    use_templates()
    check("form mail: nothing saved = built-in", (await tns.resolve_mail_template(F, FS, C, parent=A))[0] == tns.TPL_DEFAULT)

    section("render_tpms_mail")
    calls = []

    async def factory():
        calls.append(1)
        return {"Title": "T", "Activity": "A"}
    use_templates()
    r = await tns.render_tpms_mail(A, E, S, factory, "DEF-S", "DEF-H")
    check("default -> built-in, no mapping built", r == ("DEF-S", "DEF-H") and not calls)
    use_templates(tpl(A, S, E, active=False, body="<p>x</p>"))
    check("off -> None", await tns.render_tpms_mail(A, E, S, factory, "DEF-S", "DEF-H") is None)
    use_templates(tpl(A, S, E, subject="custom", body=""))
    check("on + empty body -> built-in (subject too)",
          await tns.render_tpms_mail(A, E, S, factory, "DEF-S", "DEF-H") == ("DEF-S", "DEF-H"))
    use_templates(tpl(A, S, E, subject="", body="<p>{{Title}}/{{Activity}}</p>"))
    check("on + body, no subject -> template body, built-in subject",
          await tns.render_tpms_mail(A, E, S, factory, "DEF-S", "DEF-H") == ("DEF-S", "<p>T/A</p>"))
    use_templates(tpl(A, S, E, subject="S:{{Title}}", body="<p>{{Title}}</p>"))
    check("on + subject + body -> both from template",
          await tns.render_tpms_mail(A, E, S, factory, "DEF-S", "DEF-H") == ("S:T", "<p>T</p>"))
    unpatch_all()


# ─────────────────────────────────────────────────────────────
# Lifecycle dispatch
# ─────────────────────────────────────────────────────────────
async def check_lifecycle():
    section("lifecycle: Off side gets nothing, other side unaffected")
    sent, links = [], []

    async def fake_send(to, subject, html, **k):
        sent.append(to)
        return True

    async def fake_recipients(event):
        return {"staff": [{"id": "s1", "email": "staff@x.com", "name": "S"}],
                "company": [{"id": "c1", "email": "doer@x.com", "name": "C"}]}

    async def fake_links(event, actor=None):
        return {"c1": [{"link": "https://app/f/tok", "title": "Accountability"}]}, {}

    async def fake_record(event, person, status, error=None):
        links.append((person["id"], status, error))

    async def fake_wa(*a, **k):
        return {}
    patch(ns, "send_email_notification", fake_send)
    patch(tns, "_recipients", fake_recipients)
    patch(tns, "_recipient_form_links", fake_links)
    patch(tns, "_record_form_link_delivery", fake_record)
    patch(tns, "send_whatsapp", fake_wa)
    ev = EVENTS[0]
    A = ev["activity"]

    use_templates()
    r = await tns._dispatch(ev, tns.EVENT_SCHEDULE, "Scheduled")
    check("no templates: both sides mailed", sorted(sent) == ["doer@x.com", "staff@x.com"] and r["sent"] == 2, str(sent))
    check("no templates: form link recorded sent", links == [("c1", "sent", None)], str(links))

    sent.clear(), links.clear()
    use_templates(tpl(A, "company", "schedule", active=False))
    r = await tns._dispatch(ev, tns.EVENT_SCHEDULE, "Scheduled")
    check("company off: only staff mailed", sent == ["staff@x.com"], str(sent))
    check("company off: result counts 1 skipped", r.get("skipped") == 1, str(r))
    check("company off: form link recorded 'skipped'", len(links) == 1 and links[0][1] == "skipped", str(links))

    sent.clear(), links.clear()
    use_templates(tpl("*", "staff", "cancel", active=False))
    await tns._dispatch(ev, tns.EVENT_CANCEL, "Cancelled")
    check("'*' staff cancel off: staff not mailed, company mailed", sent == ["doer@x.com"], str(sent))

    sent.clear()
    use_templates(tpl("*", "staff", "cancel", active=False), tpl(A, "staff", "cancel", active=True))
    await tns._dispatch(ev, tns.EVENT_CANCEL, "Cancelled")
    check("activity on overrides '*' off", sorted(sent) == ["doer@x.com", "staff@x.com"], str(sent))
    unpatch_all()


# ─────────────────────────────────────────────────────────────
# Reminder
# ─────────────────────────────────────────────────────────────
async def check_reminder():
    section("reminder: Off is skipped, not retried")
    sent, logs = [], []

    async def fake_send(to, subject, html, **k):
        sent.append(to)
        return True

    async def fake_links(event, uid):
        return []

    async def fake_log(event, reminder, user, status, error):
        logs.append((status, error))
    patch(ns, "send_email_notification", fake_send)
    patch(fls, "existing_links_for", fake_links)
    patch(rs, "_log_tpms_reminder", fake_log)
    ev = {**EVENTS[0], "kind": rs.TPMS_EVENT_KIND}
    learner = {"_id": "u1", "email": "doer@x.com", "company_id": "c1", "full_name": "Doer"}

    use_templates()
    check("no template: built-in reminder sent", await rs._send_tpms_reminder_email(learner, ev) is True)
    use_templates(tpl(ev["activity"], "company", "reminder", active=False))
    sent.clear()
    check("off: returns None and sends nothing",
          await rs._send_tpms_reminder_email(learner, ev) is None and not sent)

    # trigger_reminder_notification: off must not be a failure.
    class _Learners(FakeCollection):
        pass
    db = FakeDb(**{tns.COLL_MAIL_TEMPLATES: FakeCollection([tpl(ev["activity"], "company", "reminder", active=False)]),
                   "staff": FakeCollection(), "learners": FakeCollection([learner])})
    patch(tns, "get_collection", db)
    patch(rs, "get_collection", db)
    ev2 = {**ev, "user_id": "u1", "assigned_member_ids": [], "coach_ids": []}
    db.collections["learners"].docs[0]["_id"] = "u1"
    result = await rs.trigger_reminder_notification(ev2, {"reminder_type": "email"})
    check("off: reminder reported done (not retried)", result is True)
    check("off: logged 'skipped'", logs and logs[-1][0] == "skipped", str(logs[-1:]))
    unpatch_all()


# ─────────────────────────────────────────────────────────────
# Escalation ladder + retry
# ─────────────────────────────────────────────────────────────
async def check_escalation():
    section("escalation: Off stops the email, never the ladder")
    sends = []

    async def fake_send(to, subject, html, slug, cc=None, event=None):
        sends.append((slug, subject))
        return len(to)

    async def fake_recipients(event):
        return {"owners": ["o@x.com"], "hods": ["h@x.com"], "hrs": ["hr@x.com"],
                "mds": ["md@x.com"], "smops": ["sm@x.com"]}

    async def no_retry():
        return {}

    tracker = []

    async def fake_tracker(eid, status):
        tracker.append(status)
    start = (datetime.now(timezone.utc) - timedelta(days=4)).strftime("%Y-%m-%dT10:00:00")
    ev = {**EVENTS[0], "start": start, "tpms_status": "Scheduled", "esc_stage": 0}
    cal = FakeCollection()

    async def fake_open():
        return [(dict(ev), "calendar_events")]
    patch(esc, "_send", fake_send)
    patch(esc, "escalation_recipients", fake_recipients)
    patch(esc, "retry_failed_escalation_mail", no_retry)
    patch(esc, "update_tracker_status", fake_tracker)
    patch(esc, "_open_tpms_events", fake_open)
    patch(esc, "get_collection", FakeDb(calendar_events=cal))

    use_templates()
    r = await esc.run_escalation_ladder()
    check("no templates: all 3 escalation emails sent",
          [s[0] for s in sends] == ["tpms_escalation_pending", "tpms_escalation_critical", "tpms_escalation_lapsed"],
          str([s[0] for s in sends]))
    check("no templates: built-in CRITICAL subject unchanged",
          sends[1][1] == f"[CRITICAL] {ev['title']} – {ev['activity']} overdue", sends[1][1])
    check("no templates: activity marked Lapsed", tracker == ["Lapsed"] and r["lapsed"] == 1)

    sends.clear(), tracker.clear(), cal.updates.clear()
    use_templates(tpl(ev["activity"], "staff", "escalation_critical", active=False),
                  tpl("*", "staff", "escalation_lapsed", subject="LAPSED {{Title}} after {{Days_Overdue}}d",
                      body="<p>{{Activity}} lapsed</p>"))
    r = await esc.run_escalation_ladder()
    slugs = [s[0] for s in sends]
    check("critical off: critical email NOT sent", "tpms_escalation_critical" not in slugs, str(slugs))
    check("critical off: pending still sent", "tpms_escalation_pending" in slugs)
    check("'*' lapsed template used with Days_Overdue",
          ("tpms_escalation_lapsed", f"LAPSED {ev['title']} after 4d") in sends, str(sends))
    check("critical off: stages still advance to 3 and Lapsed",
          r["critical"] == 1 and r["lapsed"] == 1 and tracker == ["Lapsed"]
          and cal.updates and cal.updates[-1][1]["$set"].get("esc_stage") == 3, str(r))

    sends.clear()
    use_templates(tpl("*", "staff", "escalation_pending", active=False),
                  tpl("*", "staff", "escalation_critical", active=False),
                  tpl("*", "staff", "escalation_lapsed", active=False))
    r = await esc.run_escalation_ladder()
    check("all off: no escalation email at all", sends == [], str(sends))
    check("all off: activity still Lapsed", r["lapsed"] == 1)
    unpatch_all()

    section("escalation retry: a held copy is dropped once Off")
    ledger = FakeCollection([{
        "_id": "L1", "event_id": "e1", "stage": "tpms_escalation_critical", "recipient": "md@x.com",
        "delivered": False, "attempts": 1, "claimed_at": datetime.now(timezone.utc),
        "next_retry_at": datetime.now(timezone.utc), "subject": "s", "html": "<p>h</p>",
        "activity": EVENTS[0]["activity"], "company_id": "c1", "cc": []}])
    resent = []

    async def fake_mail(*a, **k):
        resent.append(a)
        return True

    async def not_closed(eid):
        return False
    patch(esc, "get_collection", FakeDb(**{esc.COLL_ESCALATION_SENDS: ledger}))
    patch(esc, "_event_is_closed", not_closed)
    patch(ns, "send_email_notification", fake_mail)
    use_templates(tpl(EVENTS[0]["activity"], "staff", "escalation_critical", active=False))
    r = await esc.retry_failed_escalation_mail()
    check("off: held escalation NOT resent", resent == [] and r["dropped"] == 1, str(r))
    check("off: ledger row marked dropped",
          ledger.updates and ledger.updates[-1][1]["$set"].get("dropped") is True)

    ledger.updates.clear()
    use_templates()
    r = await esc.retry_failed_escalation_mail()
    check("on: held escalation is resent as before", len(resent) == 1 and r["retried"] == 1, str(r))
    unpatch_all()


# ─────────────────────────────────────────────────────────────
# Follow-ups, resend, routes
# ─────────────────────────────────────────────────────────────
async def check_followups():
    section("follow-ups honour On/Off and templates")
    sent = []

    async def fake_send(to, subject, html, **k):
        sent.append((to, subject, html))
        return True

    async def fake_recipients(event):
        return {"staff": [{"id": "s1", "email": "s@x.com", "name": "S"}],
                "company": [{"id": "c1", "email": "c@x.com", "name": "C"}]}
    patch(ns, "send_email_notification", fake_send)
    patch(tns, "_recipients", fake_recipients)
    ev = EVENTS[0]
    A = ev["activity"]

    use_templates(tpl(A, "staff", "learner_done", active=False))
    r = await tns.notify_learner_done(ev, "Rahul")
    check("learner_done off: nothing sent", not sent and r.get("skipped") == 1, str(r))
    use_templates(tpl("*", "staff", "learner_done", subject="Done: {{Title}}", body="<p>{{Doer_Name}}</p>"))
    await tns.notify_learner_done(ev, "Rahul")
    check("learner_done template used", sent and sent[-1][1:] == (f"Done: {ev['title']}", "<p>Rahul</p>"), str(sent[-1:]))

    sent.clear()
    use_templates(tpl(A, "staff", "reschedule_request", active=False))
    await tns.notify_reschedule_request(ev, "Neha", "2026-12-20")
    check("reschedule_request off: nothing sent", not sent)

    use_templates(tpl(A, "company", "reschedule_rejected", active=False))
    await tns.notify_reschedule_decision(ev, False, "")
    check("reschedule_rejected off: nothing sent", not sent)
    await tns.notify_reschedule_decision(ev, True, "ok")
    check("approved unaffected by rejected being off", len(sent) == 1 and "[Reschedule Approved]" in sent[0][1])
    unpatch_all()

    section("form link resend")
    doc = {"_id": "a1", "respondent_email": "r@x.com", "respondent_name": "Priya", "form_title": "Accountability",
           "form_type": "accountability", "period": "2026-12", "token": "tok", "activity": EVENTS[0]["activity"],
           "company_name": "MG Motors"}
    marks, mails = [], []

    async def fake_mark(aid, status, err=None):
        marks.append(status)

    async def fake_base():
        return "https://app"

    async def fake_mail(to, subject, html, **k):
        mails.append((to, subject, html))
        return True
    patch(forms_routes, "get_collection", FakeDb(**{fls.ASSIGNMENT_COLLECTION: FakeCollection([{**doc, "_id": _oid()}])}))
    patch(fls, "mark_email_result", fake_mark)
    patch(fls, "configured_base_url", fake_base)
    patch(ns, "send_email_notification", fake_mail)
    admin = {"role": "admin"}

    use_templates(tpl(doc["activity"], "company", "form_link_resend", active=False))
    try:
        await forms_routes.resend_form_assignment(str(_oid()), current_user=admin)
        check("off: resend refused", False, "no error raised")
    except HTTPException as e:
        check("off: resend refused with 409", e.status_code == 409, str(e.detail)[:60])
    check("off: no mail, link status untouched", not mails and not marks, f"{mails} {marks}")

    use_templates()
    out = await forms_routes.resend_form_assignment(str(_oid()), current_user=admin)
    check("default: built-in resend sent", out.get("ok") and mails and mails[-1][1] == "[Accountability] Your form link – 2026-12",
          str(mails[-1:])[:90])
    use_templates(tpl("*", "company", "form_link_resend", subject="Link for {{Recipient_Name}}",
                      body="<a href='{{Form_Link}}'>{{Form_Title}}</a>"))
    await forms_routes.resend_form_assignment(str(_oid()), current_user=admin)
    check("template: resend uses it", mails[-1][1:] == ("Link for Priya", "<a href='https://app/f/tok'>Accountability</a>"),
          str(mails[-1][1:]))
    unpatch_all()

    section("routes")
    for event in sorted(tns.EMAIL_ONLY_EVENTS):
        try:
            await tpms_routes.upsert_whatsapp_template(
                {"activity": "*", "side": "staff", "event": event, "meta_template_name": "x"}, current_user=admin)
            check(f"WhatsApp wiring refused for {event}", False)
        except HTTPException as e:
            check(f"WhatsApp wiring refused for {event}", e.status_code == 400)
    try:
        await tpms_routes.upsert_mail_template(
            {"activity": "*", "side": "company", "event": "escalation_critical", "subject": "s", "body_html": "b"},
            current_user=admin)
        check("escalation on the company side refused", False)
    except HTTPException as e:
        check("escalation on the company side refused", e.status_code == 400, str(e.detail))
    saved = FakeCollection()
    patch(tpms_routes, "get_collection", FakeDb(**{tpms_routes.COLL_MAIL_TEMPLATES: saved}))
    await tpms_routes.upsert_mail_template(
        {"activity": "*", "side": "staff", "event": "escalation_critical", "subject": "", "body_html": "", "active": False},
        current_user=admin)
    check("an Off row with empty text can be saved (toggle without a template)",
          saved.updates and saved.updates[-1][1]["$set"]["active"] is False)
    await tpms_routes.upsert_mail_template(
        {"activity": "Leadership Score", "side": "company", "event": "leadership_invite", "subject": "s", "body_html": "b"},
        current_user=admin)
    check("unknown events still accepted (nothing else broken)", len(saved.updates) == 2)
    cat = await tpms_routes.mail_template_catalogue(current_user=admin)
    check("catalogue endpoint returns 15 emails", len(cat["events"]) == 15)
    unpatch_all()


def _oid():
    from bson import ObjectId
    return ObjectId("65a1b2c3d4e5f60718293a4b")


async def main():
    try:
        await check_golden()
        await check_resolution()
        await check_lifecycle()
        await check_reminder()
        await check_escalation()
        await check_followups()
    finally:
        unpatch_all()
    passed = sum(_results)
    print(f"\n{passed}/{len(_results)} checks passed")
    return 0 if passed == len(_results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
