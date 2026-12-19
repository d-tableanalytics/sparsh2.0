"""Schedule-conflict email validator — editable, switchable, and unchanged by default.

Runs entirely in memory: the template store, the companies collection and the sender are fakes.
No Mongo, no SMTP, no network, no real email. Safe to run at any time.

What it proves:

  golden      With no template saved, both emails (to the person, and the [COPY] to the company)
              are byte-for-byte what the old hardcoded code sent — subject and body — including
              the odd "None" the old f-string printed for a person without a full_name.
  templates   A default (staff) template is used; a company's own template beats it.
  off         Switching the person's email off stops only that email; switching the company copy
              off stops only the copy. An inactive company row does NOT fall through to the default.
  safety      A template lookup failure still sends the built-in warning.
  catalogue   Both appear under Calendar Events, email only, with their built-in wording so the
              editor opens pre-filled.

Usage (PowerShell, from backend/):
    python scripts/validate_conflict_templates.py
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


from bson import ObjectId  # noqa: E402

from app.services import notification_service as ns  # noqa: E402
from app.models.notify_modules import SLUG_MODULE, find_trigger  # noqa: E402
from app.routes import notify_templates as nt_routes  # noqa: E402


class _Cursor:
    def __init__(self, docs):
        self.docs = docs

    async def to_list(self, n=None):
        return list(self.docs)


class FakeCollection:
    def __init__(self, docs=None):
        self.docs = [dict(d) for d in (docs or [])]

    @staticmethod
    def _match(doc, query):
        return all(doc.get(k) == v for k, v in (query or {}).items())

    def find(self, query=None, *a, **k):
        return _Cursor([d for d in self.docs if self._match(d, query)])

    async def find_one(self, query=None, *a, **k):
        for d in self.docs:
            if self._match(d, query):
                return dict(d)
        return None


COMPANY_ID = str(ObjectId("65a1b2c3d4e5f60718293a4b"))


def install(templates=(), company_email="office@mg.example"):
    db = {
        "notification_templates": FakeCollection(templates),
        "companies": FakeCollection([{"_id": ObjectId(COMPANY_ID), "email": company_email}]),
    }
    sent = []

    async def fake_send(to, subject, body, user_id=None, slug="manual", **k):
        sent.append({"to": to, "subject": subject, "body": body, "slug": slug})
        return True
    saved = (ns.get_collection, ns.send_email_notification)
    ns.get_collection = lambda name: db.setdefault(name, FakeCollection())
    ns.send_email_notification = fake_send

    def undo():
        ns.get_collection, ns.send_email_notification = saved
    return sent, undo


def row(slug, body, subject="S", scope="staff", company_id=None, active=True, minutes=0):
    d = {"slug": slug, "subject": subject, "body": body, "scope": scope, "is_active": active,
         "updated_at": datetime(2026, 12, 1, 10, minutes)}
    if company_id:
        d["company_id"] = company_id
    return d


USER = {"_id": "u1", "email": "priya@x.com", "full_name": "Priya Sharma", "first_name": "Priya",
        "company_id": COMPANY_ID}
EVENT = {"title": "Leadership Coaching", "start": "2026-12-20T09:30:00Z"}
EXISTING = {"title": "Quarterly Review", "start": "2026-12-20T09:00:00Z"}


def old_output(user, event, existing):
    """The previous hardcoded implementation, verbatim, for comparison."""
    subject = "⚠️ Action Required: Reschedule time mail due to conflict"
    try:
        e_dt = ns.to_ist(datetime.fromisoformat(event["start"].replace("Z", "+00:00")))
        event_time_str = e_dt.strftime("%d %b, %I:%M %p")
        ex_dt = ns.to_ist(datetime.fromisoformat(existing["start"].replace("Z", "+00:00")))
        existing_time_str = ex_dt.strftime("%d %b, %I:%M %p")
    except Exception:
        event_time_str = event.get("start")
        existing_time_str = existing.get("start")
    context = {
        "user_name": user.get("full_name") or user.get("first_name", "User"),
        "name": user.get("full_name") or user.get("first_name", "User"),
        "event_title": event.get("title"),
        "event_time": event_time_str,
        "existing_event": existing.get("title"),
        "existing_time": existing_time_str,
    }
    body = ns.render_template(ns.CONFLICT_HTML_TEMPLATE, context)
    return subject, body, f"[COPY] Conflict Alert: {user.get('full_name')}"


async def check_golden():
    section("golden: no template = exactly the old emails")
    for label, user, event in (
        ("normal", USER, EVENT),
        ("no full_name", {**USER, "full_name": None}, EVENT),
        ("bad date", USER, {**EVENT, "start": "not-a-date"}),
    ):
        sent, undo = install()
        try:
            await ns.send_conflict_notification_email(user, event, EXISTING)
            subj, body, copy_subj = old_output(user, event, EXISTING)
            check(f"{label}: 2 emails (person + company copy)", len(sent) == 2, str([s['slug'] for s in sent]))
            check(f"{label}: person email identical", sent and sent[0]["subject"] == subj and sent[0]["body"] == body)
            check(f"{label}: company copy identical",
                  len(sent) == 2 and sent[1]["subject"] == copy_subj and sent[1]["body"] == body, sent[1]["subject"] if len(sent) == 2 else "")
            check(f"{label}: slugs unchanged",
                  [s["slug"] for s in sent] == ["schedule_conflict", "schedule_conflict_company_copy"])
        finally:
            undo()

    sent, undo = install()
    try:
        await ns.send_conflict_notification_email(USER, EVENT, EXISTING, send_company_copy=False)
        check("send_company_copy=False still sends no copy", [s["slug"] for s in sent] == ["schedule_conflict"])
    finally:
        undo()


async def check_templates_and_off():
    section("templates and On/Off")
    sent, undo = install([row("schedule_conflict_email", "<p>{{user_name}}: {{event_title}} vs {{existing_event}}</p>",
                              subject="Clash: {{event_title}}")])
    try:
        await ns.send_conflict_notification_email(USER, EVENT, EXISTING)
        check("default template used for the person",
              sent[0]["subject"] == "Clash: Leadership Coaching"
              and sent[0]["body"] == "<p>Priya Sharma: Leadership Coaching vs Quarterly Review</p>", str(sent[0])[:90])
        check("company copy still built-in", sent[1]["subject"] == "[COPY] Conflict Alert: Priya Sharma")
    finally:
        undo()

    sent, undo = install([
        row("schedule_conflict_email", "<p>default</p>", minutes=1),
        row("schedule_conflict_email", "<p>company</p>", scope="company", company_id=COMPANY_ID),
    ])
    try:
        await ns.send_conflict_notification_email(USER, EVENT, EXISTING)
        check("company's own template beats the default", sent[0]["body"] == "<p>company</p>")
    finally:
        undo()

    sent, undo = install([row("schedule_conflict_email", "<p>x</p>", active=False)])
    try:
        await ns.send_conflict_notification_email(USER, EVENT, EXISTING)
        check("person email off: not sent, company copy still sent",
              [s["slug"] for s in sent] == ["schedule_conflict_company_copy"], str([s['slug'] for s in sent]))
    finally:
        undo()

    sent, undo = install([row("schedule_conflict_company_copy_email", "<p>x</p>", active=False)])
    try:
        await ns.send_conflict_notification_email(USER, EVENT, EXISTING)
        check("company copy off: only the person is mailed", [s["slug"] for s in sent] == ["schedule_conflict"])
    finally:
        undo()

    sent, undo = install([
        row("schedule_conflict_email", "<p>default on</p>"),
        row("schedule_conflict_email", "<p>x</p>", scope="company", company_id=COMPANY_ID, active=False, minutes=5),
    ])
    try:
        await ns.send_conflict_notification_email(USER, EVENT, EXISTING)
        check("company row off does NOT fall through to the default",
              "schedule_conflict" not in [s["slug"] for s in sent], str([s['slug'] for s in sent]))
    finally:
        undo()


async def check_safety():
    section("a lookup failure still warns")
    sent, undo = install()
    real_fetch = ns.fetch_template

    async def broken(*a, **k):
        raise RuntimeError("db down")
    ns.fetch_template = broken
    try:
        await ns.send_conflict_notification_email(USER, EVENT, EXISTING)
        subj, body, copy_subj = old_output(USER, EVENT, EXISTING)
        check("built-in person email sent", sent and sent[0]["subject"] == subj and sent[0]["body"] == body)
        check("built-in company copy sent", len(sent) == 2 and sent[1]["subject"] == copy_subj)
    finally:
        ns.fetch_template = real_fetch
        undo()


async def check_catalogue():
    section("catalogue")
    for slug in ("schedule_conflict", "schedule_conflict_company_copy"):
        t = find_trigger(slug) or {}
        check(f"{slug} registered under Calendar Events", SLUG_MODULE.get(slug) == "event")
        check(f"{slug} is email only", t.get("channels") == ["email"], str(t.get("channels")))
        check(f"{slug} has a built-in email", f"{slug}_email" in ns.DEFAULT_TEMPLATES)
    data = await nt_routes.list_modules(current_user={"role": "admin"})
    event_mod = next(m for m in data["modules"] if m["key"] == "event")
    conflict = next(t for t in event_mod["triggers"] if t["slug"] == "schedule_conflict")
    check("screen shows it as 'Standard message' (builtin)", conflict["builtin"]["email"] is True)
    check("editor opens pre-filled with the built-in subject",
          conflict["builtin_template"]["email"]["subject"] == ns.CONFLICT_SUBJECT)
    check("variables offered", "existing_event" in conflict.get("variables", []))


async def main():
    await check_golden()
    await check_templates_and_off()
    await check_safety()
    await check_catalogue()
    passed = sum(_results)
    print(f"\n{passed}/{len(_results)} checks passed")
    return 0 if passed == len(_results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
