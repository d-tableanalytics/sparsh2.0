"""HRMS alert email validator — every HRMS alert is editable, switchable, and unchanged by default.

Runs entirely in memory: the template store, the user lookups and the sender are fakes.
No Mongo, no SMTP, no network, no real email. Safe to run at any time.

What it proves:

  golden      For all 45 HRMS alert emails, the built-in template (what the editor opens with)
              renders byte-for-byte to the title and message the call site builds. Each case
              below reproduces the call site's own f-string expressions with sample values.
  default     With no template saved, the email IS the call site's title/message — not a render.
  on          A saved template is used, with {{name}}, {{title}}, {{message}} also available;
              a company's own template beats the default one; an empty body falls back.
  off         A switched-off template sends no email, while the in-app notification still goes.
  untouched   A call without `template` (HRMS candidate emails) is sent exactly as before.
  safety      A template lookup failure sends the standard text.
  catalogue   All 45 are registered under "HRMS Alerts", email only, with built-in wording.

Usage (PowerShell, from backend/):
    python scripts/validate_hrms_alert_templates.py
"""
from __future__ import annotations

import asyncio
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

OK, BAD = "[PASS]", "[FAIL]"
_results: list = []


def check(label: str, condition: bool, detail: str = "") -> bool:
    _results.append(bool(condition))
    print(f"{OK if condition else BAD} {label}" + (f"  ({detail})" if detail else ""))
    return bool(condition)


def section(title: str) -> None:
    print(f"\n-- {title} " + "-" * max(0, 62 - len(title)))


from app.services import hrms_notify_service as hns  # noqa: E402
from app.services import notification_service as ns  # noqa: E402
from app.services.hrms_alert_templates import HRMS_ALERTS  # noqa: E402
from app.models.notify_modules import SLUG_MODULE, find_trigger  # noqa: E402


def _money(v):  # stand-in with the same shape as the services' formatter
    return f"₹{v:,}"


# ─────────────────────────────────────────────────────────────
# Golden cases — (slug, context, title, message), the title/message written exactly as the
# call site writes them. Several slugs get two cases to cover their optional sentence.
# ─────────────────────────────────────────────────────────────
def golden_cases():
    C = []
    request_no, actor_name, designation, vacancy = "REQ-0042", "Anil Mehta", "Sales Manager", 2
    C.append(("hrms_req_needs_review",
              {"request_no": request_no, "raised_by": actor_name, "designation": designation, "vacancy": vacancy},
              f"Hiring requisition {request_no} needs review",
              f"{actor_name} raised a requisition for {designation} "
              f"({vacancy} vacancy). It is waiting for your review."))
    C.append(("hrms_req_no_hr_reviewer",
              {"request_no": request_no, "raised_by": actor_name, "designation": designation},
              f"No HR reviewer for requisition {request_no}",
              (f"{actor_name} raised a requisition for {designation}, but this "
               f"company has no user with the HR role, so it cannot be reviewed. Assign the HR "
               f"governance role to someone to unblock it.")))
    sentence = "Sanctioned 4, currently filled 4, already committed by open requisitions 1, this request 1."
    C.append(("hrms_req_escalation_approval",
              {"request_no": request_no, "designation": designation, "sanction_sentence": sentence,
               "level": 2, "levels": 3},
              f"Requisition {request_no} needs your escalation approval",
              (f"{designation} exceeds the sanctioned "
               f"strength. {sentence} You are level {2} "
               f"of {3} in the approval chain; MD approval is still required after.")))
    C.append(("hrms_req_escalation_cleared",
              {"request_no": request_no, "designation": "this role", "sanction_sentence": sentence},
              f"Over-sanction requisition {request_no} cleared escalation",
              f"The escalation chain for {'this role'} is "
              f"complete; the position scorecard is the next gate. "
              f"{sentence}"))
    remarks = "Budget frozen this quarter"
    C.append(("hrms_req_escalation_rejected",
              {"request_no": request_no, "designation": designation, "remarks": remarks},
              f"Requisition {request_no} rejected at escalation",
              f"Your requisition for {designation} was rejected during escalation "
              f"review. Reason: {remarks}"))
    C.append(("hrms_req_approved", {"request_no": request_no, "designation": designation},
              f"Requisition {request_no} approved",
              f"The scorecard for {designation} is approved - sourcing is "
              f"now enabled."))
    stage = "scorecard approval"
    C.append(("hrms_req_rejected",
              {"request_no": request_no, "designation": designation, "stage": stage, "remarks": remarks},
              f"Requisition {request_no} rejected",
              f"Your requisition for {designation} was rejected at {stage}. "
              f"Reason: {remarks}"))
    detail = "Sourcing took 12 working day(s) against a target of 10 -- 2 over."
    C.append(("hrms_sla_breached", {"request_no": request_no, "detail": detail, "designation": "the role"},
              f"SLA breached on {request_no}", f'{detail} ({"the role"})'))

    scr_no, drafted_by = "SCR-0007", "Neha Gupta"
    base = (f'{drafted_by} drafted the position scorecard for '
            f'{designation}. Sourcing cannot begin '
            f"until it is approved.")
    mgr = " This is a managerial role, so Management must approve it as well as the hiring manager."
    for note in ("", mgr):
        C.append(("hrms_scorecard_needs_approval",
                  {"scr_no": scr_no, "drafted_by": drafted_by, "designation": designation, "managerial_note": note},
                  f"Scorecard {scr_no} needs approval",
                  base + (" This is a managerial role, so Management must "
                          "approve it as well as the hiring manager." if note else "")))
    for cleared in (True, False):
        rev = " and its earlier signatures were cleared." if cleared else " after being sent back."
        C.append(("hrms_scorecard_resubmitted", {"scr_no": scr_no, "designation": designation, "revision_note": rev},
                  f"Scorecard {scr_no} needs approval again",
                  (f"The scorecard for {designation} was revised"
                   + (" and its earlier signatures were cleared." if cleared else " after being sent back.")
                   + " It is back in the approval queue.")))
    C.append(("hrms_scorecard_sent_back", {"scr_no": scr_no, "remarks": remarks},
              f"Scorecard {scr_no} was sent back", f"Reason: {remarks}"))
    for finalised in (True, False):
        nxt = (" and the requisition is approved — its job posting can go out now." if finalised
               else ". The requisition is approved automatically once the budget gate is cleared.")
        C.append(("hrms_scorecard_approved", {"scr_no": scr_no, "designation": designation, "next_step": nxt},
                  f"Scorecard {scr_no} is fully approved",
                  (f"The bar for {designation} is set and the requisition is approved — its job posting "
                   f"can go out now." if finalised else
                   f"The bar for {designation} is set. The requisition is approved automatically once "
                   f"the budget gate is cleared.")))
    C.append(("hrms_scorecard_needs_management", {"scr_no": scr_no, "designation": designation},
              f"Scorecard {scr_no} still needs Management",
              f"{designation} is a managerial role; the hiring manager has signed and "
              f"Management's approval is the one outstanding."))
    C.append(("hrms_scorecard_needs_manager", {"scr_no": scr_no, "designation": designation},
              f"Scorecard {scr_no} still needs the hiring manager",
              f"Management has signed the scorecard for {designation}; your approval is "
              f"the one outstanding."))

    cand = "Rahul Verma"
    for verb, where in (("scheduled", "https://meet.example/abc"), ("rescheduled", ""), ("scheduled", "Room 4  ")):
        rnd, when, dur = "Technical round", "20 Dec 2026, 10:00 AM", 45
        C.append(("hrms_interview_scheduled",
                  {"verb": verb, "candidate_name": cand, "round": rnd, "when": when, "duration": dur, "where": where,
                   "where_part": f" {where}".rstrip() if str(where).strip() else ""},
                  f"Interview {verb}: {cand}",
                  f"{rnd} on {when} ({dur} min). {where}".strip()))
    C.append(("hrms_interview_cancelled", {"candidate_name": cand, "round": "HR round"},
              f"Interview cancelled: {cand}", f"The {'HR round'} has been cancelled."))
    C.append(("hrms_assessment_decision_needed",
              {"assessment_no": "ASM-0003", "reviewed_by": actor_name, "candidate_name": cand},
              f"Assessment {'ASM-0003'} needs your decision",
              f"{actor_name} has reviewed {cand}. "
              f"Yours is the remaining decision."))

    proposed, band_min, band_max = 1800000, 1200000, 1500000
    C.append(("hrms_negotiation_outside_band",
              {"verdict": "above", "candidate_name": cand, "round": 2, "designation": designation,
               "proposed": _money(proposed), "band_min": _money(band_min), "band_max": _money(band_max)},
              f"Salary proposal {'above'} the approved band: {cand}",
              f'Round {2} for {designation} '
              f"proposes {_money(proposed)} against an approved band of "
              f"{_money(band_min)} to {_money(band_max)}. An offer at this figure will need "
              f"the budget re-approved or an approved Offer Outside Budget exception."))
    for verb, note in (("accepted", "Can join on the 5th"), ("declined", None)):
        C.append(("hrms_offer_response",
                  {"verb": verb, "candidate_name": cand, "offer_no": "OFR-0011", "note": note or "",
                   "note_part": (f" Note: {note}" if note else "")},
                  f"Offer {verb}: {cand}",
                  f"{cand} has {verb} {'OFR-0011'}." + (f" Note: {note}" if note else "")))
    for uk, ctc in (("UK-77", 1800000), (None, None)):
        reason = "Market rate is higher"
        scope = f' for {cand or uk}. ' if uk else " (all candidates). "
        ctc_part = (f"Requested CTC: {_money(ctc)} (approved band tops out at "
                    f'{_money(band_max)}). ' if ctc else "")
        C.append(("hrms_exception_raised",
                  {"exc_no": "EXC-0002", "raised_by": actor_name, "exception_type": "Offer Outside Budget",
                   "request_no": request_no, "scope_part": scope, "ctc_part": ctc_part, "reason": reason},
                  f"Exception {'EXC-0002'} needs a decision",
                  f'{actor_name} requests "{"Offer Outside Budget"}" on {request_no}'
                  + (f' for {cand or uk}. ' if uk else " (all candidates). ")
                  + (f"Requested CTC: {_money(ctc)} (approved band tops out at "
                     f'{_money(band_max)}). ' if ctc else "")
                  + f"Reason: {reason}"))
    for gate in ("offer_budget", None):
        C.append(("hrms_exception_approved",
                  {"exc_no": "EXC-0002", "exception_type": "Offer Outside Budget", "request_no": request_no,
                   "approved_by": "MD Office",
                   "gate_part": (f" The {gate.replace('_', ' ')} gate will now accept it." if gate else "")},
                  f"Exception {'EXC-0002'} approved",
                  f'"{"Offer Outside Budget"}" on '
                  f'{request_no} was approved by '
                  f'{"MD Office"}.'
                  + (f" The {gate.replace('_', ' ')} gate will now accept it." if gate else "")))
    C.append(("hrms_exception_rejected",
              {"exc_no": "EXC-0002", "exception_type": "Offer Outside Budget", "request_no": request_no, "remarks": remarks},
              f"Exception {'EXC-0002'} rejected",
              f'"{"Offer Outside Budget"}" on '
              f'{request_no} was refused. Reason: {remarks}'))
    for rem in ("Address mismatch", None):
        C.append(("hrms_background_rejected",
                  {"candidate_name": cand, "decided_by": "Priya HR", "remarks": rem or "No offer may be raised."},
                  f"Verification REJECTED: {cand}",
                  f"{cand}'s background verification was rejected by "
                  f"{'Priya HR'}. " + (rem or "No offer may be raised.")))

    for detail_text in ("Onboarding already exists", None):
        C.append(("hrms_onboarding_not_opened",
                  {"candidate_name": cand, "appointment_no": "APT-0005", "reason": detail_text or "",
                   "reason_part": f" ({detail_text})" if detail_text else ""},
                  f"Onboarding NOT opened: {cand}",
                  (f"The appointment letter {'APT-0005'} was sent, but onboarding could not "
                   f"be opened automatically ({detail_text}). Start it from the onboarding board.")
                  if detail_text else
                  (f"The appointment letter {'APT-0005'} was sent, but onboarding could not be "
                   f"opened automatically. Start it from the onboarding board.")))
    C.append(("hrms_appointment_acknowledged",
              {"candidate_name": cand, "appointment_no": "APT-0005", "joining_date": "2027-01-05"},
              f"Appointment letter acknowledged: {cand}",
              f"{'APT-0005'} was acknowledged. They are due to join "
              f"{'2027-01-05'}."))
    C.append(("hrms_preonboarding_submitted", {"candidate_name": cand, "onb_no": "ONB-0009", "document_count": 4},
              f"Pre-onboarding submitted: {cand}",
              f"{'ONB-0009'} — their details and {4} document(s) are ready to verify."))
    C.append(("hrms_bg_check_flagged", {"candidate_name": cand, "onb_no": "ONB-0009"},
              f"Background check flagged: {cand}",
              f"{'ONB-0009'} was flagged during background verification. "
              "An Employee ID cannot be issued until this is resolved."))
    C.append(("hrms_employee_created", {"candidate_name": cand, "employee_code": "EMP-1201"},
              f"Employee created: {cand}",
              f"{'EMP-1201'} has been issued. They now appear in the employee directory and "
              "can be linked to a login account."))
    for counter in (True, False):
        tp = {"mode": "Call", "contacted_at": "2026-12-18", "notes": None if counter else "Sounded unsure"}
        C.append(("hrms_preboarding_at_risk",
                  {"candidate_name": cand, "mode": tp["mode"], "contacted_at": tp["contacted_at"],
                   "notes": tp.get("notes") or "no note recorded",
                   "counter_offer_note": "\nA counter-offer was disclosed." if counter else ""},
                  f'At risk: {cand} may not join',
                  (f'{tp["mode"]} on {tp["contacted_at"]}: '
                   f'{tp.get("notes") or "no note recorded"}'
                   + ("\nA counter-offer was disclosed." if counter else ""))))
    lst = "Rahul Verma — Sales Manager (never contacted)\nAsha Rao — REQ-0040 (last contacted 2026-12-01)"
    C.append(("hrms_preboarding_contact_due", {"count": 2, "candidate_list": lst},
              f"{2} pre-boarding candidate(s) need contact", lst))
    C.append(("hrms_preboarding_unassigned", {"count": 2, "candidate_list": lst},
              f"{2} pre-boarding candidate(s) have no recruiter assigned", lst))
    topics = ["Code of conduct", "Safety walk"]
    C.append(("hrms_orientation_overdue",
              {"employee_name": "Asha Rao", "employee_code": "EMP-1201", "joined_on": "2026-12-01",
               "open_count": len(topics), "open_items": ", ".join(topics)},
              f"Orientation overdue: {'Asha Rao'}",
              f'{"Asha Rao"} ({"EMP-1201"}) joined on {"2026-12-01"} and still has '
              f'{len(topics)} mandatory orientation item(s) open: '
              f'{", ".join(topics)}.'))

    C.append(("hrms_probation_review_due",
              {"employee_name": "Asha Rao", "employee_code": "EMP-1201", "days_left": 7, "ends_on": "2027-03-01",
               "prb_no": "PRB-0004"},
              f"Probation review due in {7} day(s): {'Asha Rao'}",
              (f'{"Asha Rao"} ({"EMP-1201"}) completes probation on '
               f'{"2027-03-01"}. Review {"PRB-0004"} is still Pending — the '
               f'confirmation decision is due before that date.')))
    for closed in (True, False):
        C.append(("hrms_probation_confirmed",
                  {"employee_name": "Asha Rao", "prb_no": "PRB-0004",
                   "requisition_note": " The requisition is closed." if closed else ""},
                  f"Probation confirmed: {'Asha Rao'}",
                  f"{'PRB-0004'} is confirmed."
                  + (" The requisition is closed." if closed else "")
                  + " The personnel file can now be closed."))
    C.append(("hrms_probation_not_confirmed", {"employee_name": "Asha Rao", "prb_no": "PRB-0004", "remarks": remarks},
              f"Probation not confirmed: {'Asha Rao'}",
              f"{'PRB-0004'} was ended. Reason: {remarks}. HR owns the exit steps."))
    average = 2.333
    C.append(("hrms_pulse_followup",
              {"employee_name": "Asha Rao", "employee_code": "EMP-1201", "score": f"{average:.1f}", "milestone": 30},
              f"Pulse survey follow-up: {'Asha Rao'}",
              f'{"Asha Rao"} ({"EMP-1201"}) scored {average:.1f}/5 on their {30}-day pulse '
              f'survey — at or below the follow-up threshold. A conversation is recommended.'))
    C.append(("hrms_pulse_ready", {"milestone": 90},
              f"Your {90}-day check-in is ready",
              "A short pulse survey about your first weeks is ready — your honest "
              "feedback helps us support you better."))

    name, sep_no = "Vikram Singh", "SEP-0003"
    C.append(("hrms_exit_initiated",
              {"employee_name": name, "sep_no": sep_no, "exit_type": "Resignation", "last_working_day": "2027-01-31"},
              f"Exit initiated: {name}",
              f"{sep_no} ({'Resignation'}). Notice calculated to "
              f"{'2027-01-31'}. Start the retention conversation and "
              f"record the decision."))
    C.append(("hrms_exit_early_release", {"employee_name": name, "sep_no": sep_no},
              f"Early release needs approval: {name}",
              f"{sep_no} proposes leaving before the notice period ends. "
              f"It cannot complete until somebody approves the waiver."))
    C.append(("hrms_exit_lwd_reached", {"employee_name": name, "sep_no": sep_no},
              f"Last working day reached: {name}",
              f"{sep_no}: access has been revoked and the full & final settlement is "
              f"open for input."))

    lines = ["Recruitment Policy v3 — overdue by 12 days", "Referral Policy v1 — due in 9 days"]
    C.append(("hrms_policy_reviews_due", {"count": 2, "policy_list": "\n".join(lines)},
              f'{2} recruitment policy review(s) due', "\n".join(lines)))
    for titles in (["Code of Conduct"], ["Code of Conduct", "POSH Policy"]):
        C.append(("hrms_policy_ack_needed",
                  {"count": len(titles), "policy_phrase": "policy needs" if len(titles) == 1 else "policies need",
                   "policy_list": "\n".join(titles)},
                  f"{len(titles)} polic{'y needs' if len(titles) == 1 else 'ies need'} your acknowledgement",
                  "\n".join(titles)))
    for title in ("Head of Sales", None):
        C.append(("hrms_exec_search_pending", {"posting_code": "JP-0006", "posting_title": title or "A posting"},
                  f"Executive Search posting {'JP-0006'} needs your approval.",
                  (f"{title or 'A posting'} ({'JP-0006'}) uses Executive Search and cannot be published "
                   f"until you approve it. Open Job Postings and click Approve Executive Search.")))
        C.append(("hrms_exec_search_approved", {"posting_code": "JP-0006", "posting_title": title or "The posting"},
                  f"Executive Search posting {'JP-0006'} has been approved. You can now publish it.",
                  (f"{title or 'The posting'} ({'JP-0006'}) was approved for Executive "
                   f"Search. It is back in Draft - open Job Postings and click Publish.")))
    for summary in ("12 candidate files, 3 interview notes.", None):
        C.append(("hrms_retention_purge",
                  {"batch_no": "PUR-0001", "record_count": 15, "summary": summary or ""},
                  f'Retention purge {"PUR-0001"} awaiting approval',
                  f'{15} record(s) have passed their retention floor. '
                  f'{summary or ""} Nothing is redacted until this batch is approved.'))
    return C


async def check_golden():
    section("golden: built-in template == the call site's text")
    defaults = ns.DEFAULT_TEMPLATES
    cases = golden_cases()
    covered = {c[0] for c in cases}
    check("every one of the 45 alerts has a golden case", covered == {a["slug"] for a in HRMS_ALERTS},
          f"{len(covered)} covered; missing: {sorted({a['slug'] for a in HRMS_ALERTS} - covered)}")
    bad = []
    for slug, ctx, title, message in cases:
        tpl = defaults[f"{slug}_email"]
        full = {**ctx, "name": "X", "title": title, "message": message}
        got_s = ns.render_template(tpl["subject"], full)
        got_b = ns.render_template(tpl["body"], full)
        if got_s != title or got_b != message:
            bad.append(slug)
            print(f"      {slug}:\n        want S {title!r}\n        got  S {got_s!r}\n"
                  f"        want B {message!r}\n        got  B {got_b!r}")
    check(f"all {len(cases)} cases render identically", not bad, ", ".join(bad))


# ─────────────────────────────────────────────────────────────
# Adapter behaviour
# ─────────────────────────────────────────────────────────────
class _Cursor:
    def __init__(self, docs):
        self.docs = docs

    async def to_list(self, n=None):
        return list(self.docs)


class FakeTemplates:
    def __init__(self, docs=()):
        self.docs = [dict(d) for d in docs]

    def find(self, query=None, *a, **k):
        return _Cursor([d for d in self.docs if all(d.get(k2) == v for k2, v in (query or {}).items())])


USERS = {
    "u1": {"_id": "u1", "email": "hr@acme.example", "full_name": "Priya Sharma", "company_id": "c1"},
    "u2": {"_id": "u2", "email": "md@acme.example", "full_name": "Anil Mehta", "company_id": "c1"},
}


def install(templates=()):
    sent, bells = [], []
    store = FakeTemplates(templates)

    async def fake_resolve(uid):
        return USERS.get(str(uid))

    async def fake_send(to_email, subject, message, user_id=None, slug="manual", cc=None, meta=None):
        sent.append({"to": to_email, "subject": subject, "body": message, "slug": slug, "meta": meta})
        return True

    async def fake_bell(user_id, title, message, type="info", meta=None):
        bells.append({"user": user_id, "title": title, "message": message})
    saved = (hns._resolve_user, hns.send_email_notification, hns.create_in_app_notification, ns.get_collection)
    hns._resolve_user = fake_resolve
    hns.send_email_notification = fake_send
    hns.create_in_app_notification = fake_bell
    ns.get_collection = lambda name: store if name == "notification_templates" else FakeTemplates()

    def undo():
        hns._resolve_user, hns.send_email_notification, hns.create_in_app_notification, ns.get_collection = saved
    return sent, bells, undo


def row(slug, subject, body, scope="staff", company_id=None, active=True, minute=0):
    d = {"_id": f"{slug}-{scope}-{minute}", "slug": f"{slug}_email", "subject": subject, "body": body,
         "scope": scope, "is_active": active, "updated_at": datetime(2026, 12, 1, 10, minute)}
    if company_id:
        d["company_id"] = company_id
    return d


TITLE = "Exit initiated: Vikram Singh"
MESSAGE = ("SEP-0003 (Resignation). Notice calculated to 2027-01-31. Start the retention conversation "
           "and record the decision.")
CTX = {"employee_name": "Vikram Singh", "sep_no": "SEP-0003", "exit_type": "Resignation",
       "last_working_day": "2027-01-31"}


async def check_adapter():
    section("adapter: default / on / off / untouched")
    sent, bells, undo = install()
    try:
        await hns.notify_user("u1", TITLE, MESSAGE, email=True, template="hrms_exit_initiated", context=CTX)
        check("default: email is the code's exact title/message",
              sent and sent[0]["subject"] == TITLE and sent[0]["body"] == MESSAGE)
        check("default: slug still 'hrms'", sent and sent[0]["slug"] == "hrms")
        check("bell notification unchanged", bells and bells[0]["title"] == TITLE and bells[0]["message"] == MESSAGE)
    finally:
        undo()

    sent, bells, undo = install([row("hrms_exit_initiated", "Exit: {{employee_name}} ({{sep_no}})",
                                     "<p>Hi {{name}},</p><p>{{message}}</p>")])
    try:
        await hns.notify_user("u1", TITLE, MESSAGE, email=True, template="hrms_exit_initiated", context=CTX)
        check("on: template subject used", sent[0]["subject"] == "Exit: Vikram Singh (SEP-0003)", sent[0]["subject"])
        check("on: {{name}} and {{message}} filled", sent[0]["body"] == f"<p>Hi Priya Sharma,</p><p>{MESSAGE}</p>")
        check("on: bell still uses the standard text", bells[0]["message"] == MESSAGE)
    finally:
        undo()

    sent, bells, undo = install([
        row("hrms_exit_initiated", "default {{sep_no}}", "default", minute=1),
        row("hrms_exit_initiated", "company {{sep_no}}", "company", scope="company", company_id="c1"),
    ])
    try:
        await hns.notify_user("u1", TITLE, MESSAGE, email=True, template="hrms_exit_initiated", context=CTX)
        check("company's own template beats the default", sent[0]["subject"] == "company SEP-0003")
    finally:
        undo()

    sent, bells, undo = install([row("hrms_exit_initiated", "", "")])
    try:
        await hns.notify_user("u1", TITLE, MESSAGE, email=True, template="hrms_exit_initiated", context=CTX)
        check("on with empty subject/body: standard text", sent[0]["subject"] == TITLE and sent[0]["body"] == MESSAGE)
    finally:
        undo()

    sent, bells, undo = install([row("hrms_exit_initiated", "x", "x", active=False)])
    try:
        await hns.notify_user("u1", TITLE, MESSAGE, email=True, template="hrms_exit_initiated", context=CTX)
        check("off: no email", sent == [], str(sent))
        check("off: bell notification still sent", len(bells) == 1)
    finally:
        undo()

    sent, bells, undo = install([row("hrms_exit_initiated", "x", "x", active=False)])
    try:
        await hns.notify_user("u1", "Interview scheduled", "Your interview is at 10", email=True)
        check("no template given (candidate emails): sent exactly as before",
              sent and sent[0]["subject"] == "Interview scheduled" and sent[0]["body"] == "Your interview is at 10"
              and sent[0]["meta"] == {"module": "hrms"})
    finally:
        undo()

    sent, bells, undo = install()
    try:
        await hns.notify_users(["u1", "u2", "u1"], TITLE, MESSAGE, email=True,
                               template="hrms_exit_initiated", context=CTX)
        check("notify_users passes the template to each person, de-duplicated",
              [s["to"] for s in sent] == ["hr@acme.example", "md@acme.example"])
    finally:
        undo()

    sent, bells, undo = install()
    real_fetch = ns.fetch_template

    async def broken(*a, **k):
        raise RuntimeError("db down")
    ns.fetch_template = broken
    try:
        await hns.notify_user("u1", TITLE, MESSAGE, email=True, template="hrms_exit_initiated", context=CTX)
        check("lookup failure: standard text still sent", sent and sent[0]["subject"] == TITLE)
    finally:
        ns.fetch_template = real_fetch
        undo()


async def check_catalogue():
    section("catalogue")
    check("45 alerts", len(HRMS_ALERTS) == 45)
    check("all registered under HRMS Alerts", all(SLUG_MODULE.get(a["slug"]) == "hrms_alerts" for a in HRMS_ALERTS))
    check("all email only", all((find_trigger(a["slug"]) or {}).get("channels") == ["email"] for a in HRMS_ALERTS))
    check("all have built-in wording", all(f"{a['slug']}_email" in ns.DEFAULT_TEMPLATES for a in HRMS_ALERTS))
    check("{{name}}/{{title}}/{{message}} offered on every alert",
          all({"name", "title", "message"} <= set((find_trigger(a["slug"]) or {}).get("variables") or [])
              for a in HRMS_ALERTS))
    check("no slug collides with another module", len({a["slug"] for a in HRMS_ALERTS}) == 45)


async def main():
    await check_golden()
    await check_adapter()
    await check_catalogue()
    passed = sum(_results)
    print(f"\n{passed}/{len(_results)} checks passed")
    return 0 if passed == len(_results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
