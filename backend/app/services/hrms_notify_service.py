"""HRMS ▸ notification adapter.

A thin, fire-and-forget facade over the ERP's existing notification_service. It exists so
HRMS code has ONE call shape for "tell these people about this", and so we never build a
second delivery stack.

**Deliberately not building an outbox.** The source HRMS had its own `hrms_email_outbox`
plus its own SMTP wiring. This ERP already has in-app notifications, email, WhatsApp,
templates and a delivery log in notification_service.py — reimplementing that would be
duplicated, unmaintained and inconsistent with every other module.

**Closing the source's sharpest documented gap.** In the source, leave apply/approve/reject
sent nothing at all: "an employee applies and is approved or rejected with no notification,
no email and no audit row — the decision is invisible until they revisit the page"
(BACKEND_ANALYSIS §10, §14, Risk #14). Every HRMS state transition from Phase 3 onward
routes through this adapter, so that gap cannot reopen.

Contract: nothing here raises into the caller. A notification failure must never roll back
or block the business write that triggered it.
"""
from typing import List, Optional

from bson import ObjectId

from app.db.mongodb import get_collection
from app.services.notification_service import (
    create_in_app_notification,
    send_email_notification,
)

# In-app notification kinds accepted by the existing bell UI.
KIND_INFO    = "info"
KIND_SUCCESS = "success"
KIND_WARNING = "warning"
KIND_ERROR   = "error"


async def _resolve_user(user_id: str) -> Optional[dict]:
    """Find a user in either identity collection. Returns None rather than raising."""
    if not user_id:
        return None
    try:
        oid = ObjectId(str(user_id))
    except Exception:
        return None
    for coll in ("staff", "learners"):
        doc = await get_collection(coll).find_one({"_id": oid})
        if doc:
            return doc
    return None


_drift_warned: set = set()


def _display_name(user: Optional[dict]) -> str:
    u = user or {}
    return (u.get("full_name")
            or " ".join(filter(None, [u.get("first_name"), u.get("last_name")])).strip()
            or u.get("display_name") or u.get("email") or "")


def _check_default_drift(template: str, ctx: dict, title: str, message: str) -> None:
    """Log once if a built-in template no longer renders to the text the code sends.

    Never changes what is sent — the default path always sends the code's own title/message.
    It exists so a mismatch between hrms_alert_templates and a call site shows up in the logs
    (the editor would otherwise pre-fill slightly different wording) instead of going unseen.
    """
    if template in _drift_warned:
        return
    try:
        from app.services.notification_service import DEFAULT_TEMPLATES, render_template
        default = DEFAULT_TEMPLATES.get(f"{template}_email") or {}
        if (render_template(default.get("subject") or "", ctx) != title
                or render_template(default.get("body") or "", ctx) != message):
            _drift_warned.add(template)
            print(f"[WARN] HRMS alert '{template}': built-in template wording differs from the "
                  f"text the code sends (the code's text was sent; update hrms_alert_templates).")
    except Exception:
        pass


async def _alert_email(user: dict, template: str, context: Optional[dict],
                       title: str, message: str):
    """(subject, body) for one HRMS alert email, or None when it is switched off.

    Resolved like every Notification Templates email (fetch_template): the recipient's company
    template, else the default template, else the built-in one.
      • No template saved → the code's own `title` / `message`, byte-for-byte as before.
      • A saved, active template → its subject and body, filled from `context` (plus {{name}},
        {{title}}, {{message}}). An empty subject or body falls back to the code's text.
      • A saved template switched off → None: no email (the bell notification still goes).
    Any failure here falls back to the code's text — a template problem must never stop HR
    hearing about a requisition, an exit or a probation decision.
    """
    try:
        from app.services.notification_service import fetch_template, render_template
        ctx = {**(context or {}), "name": _display_name(user), "title": title, "message": message}
        company_id = user.get("company_id")
        tpl = await fetch_template(f"{template}_email", str(company_id) if company_id else None)
        if tpl is None:
            return None
        if "_id" not in tpl:
            # The built-in entry (nothing saved): send exactly what the code built.
            _check_default_drift(template, ctx, title, message)
            return title, message
        subject = render_template(tpl.get("subject") or "", ctx) if (tpl.get("subject") or "").strip() else title
        body = render_template(tpl.get("body") or "", ctx) if (tpl.get("body") or "").strip() else message
        return subject, body
    except Exception as e:
        print(f"[WARN] HRMS alert template '{template}' could not be resolved ({e}) — sending the standard text")
        return title, message


async def notify_user(
    user_id: str,
    title: str,
    message: str,
    kind: str = KIND_INFO,
    link: Optional[str] = None,
    email: bool = False,
    template: Optional[str] = None,
    context: Optional[dict] = None,
) -> None:
    """Notify one user in-app, and optionally by email. Never raises.

    `link` is stored in the notification meta so the bell can deep-link into the HRMS
    screen the notification is about.

    `template` names the HRMS Alerts trigger this email belongs to (see hrms_alert_templates);
    `context` carries its placeholders. With a template the email follows Notification
    Templates (editable, switchable — see _alert_email); without one it is sent exactly as
    before. The in-app notification always uses `title` / `message`, whatever the template.
    """
    try:
        meta = {"module": "hrms"}
        if link:
            meta["link"] = link
        await create_in_app_notification(
            user_id=str(user_id), title=title, message=message, type=kind, meta=meta
        )
    except Exception as e:
        print(f"[WARN] HRMS in-app notify failed for {user_id}: {e}")

    if not email:
        return
    try:
        user = await _resolve_user(user_id)
        address = (user or {}).get("email")
        if address:
            subject, body = title, message
            if template:
                mail = await _alert_email(user, template, context, title, message)
                if mail is None:
                    return  # switched off in Notification Templates ▸ HRMS Alerts
                subject, body = mail
            await send_email_notification(
                to_email=address,
                subject=subject,
                message=body,
                user_id=str(user_id),
                slug="hrms",
                meta={"module": "hrms", **({"template": template} if template else {})},
            )
    except Exception as e:
        print(f"[WARN] HRMS email notify failed for {user_id}: {e}")


async def notify_users(
    user_ids: List[str],
    title: str,
    message: str,
    kind: str = KIND_INFO,
    link: Optional[str] = None,
    email: bool = False,
    template: Optional[str] = None,
    context: Optional[dict] = None,
) -> None:
    """Notify several users. De-duplicates ids and skips falsy entries, so callers can
    pass an assembled recipient list without pre-cleaning it."""
    seen = set()
    for uid in user_ids or []:
        key = str(uid or "")
        if not key or key in seen:
            continue
        seen.add(key)
        await notify_user(key, title, message, kind=kind, link=link, email=email,
                          template=template, context=context)


async def notify_hrms_role(
    company_id: str,
    governance_roles: List[str],
    title: str,
    message: str,
    kind: str = KIND_INFO,
    link: Optional[str] = None,
    email: bool = False,
    exclude_user_ids: Optional[List[str]] = None,
    template: Optional[str] = None,
    context: Optional[dict] = None,
) -> None:
    """Notify everyone in a company holding one of the given governance roles.

    Used for role-targeted routing the recruitment workflow needs from Phase 3 — e.g.
    "a requisition was raised, tell this company's HR". `clientadmin` is always included
    when "MD" is requested, since it is the company's top authority (matching how
    hrms_access.hrms_role maps it).
    """
    if not company_id or not governance_roles:
        return
    try:
        from app.utils.hrms_access import tenant_identity_source
        wanted = {r.strip().upper() for r in governance_roles if r}
        # Whichever collection holds this company's people: Sparsh Magic's own staff live in
        # `staff` (no company_id), every other company's people are `learners`. A hard-coded
        # `learners` lookup meant no internal MD or HR ever got a role notification.
        source, base = await tenant_identity_source(str(company_id))
        query = {**base, "governance_role": {"$in": list(wanted)}}
        if "MD" in wanted and source == "learners":
            query = {
                **base,
                "$or": [
                    {"governance_role": {"$in": list(wanted)}},
                    {"role": "clientadmin"},
                ],
            }
        rows = await get_collection(source).find(query, {"_id": 1}).to_list(500)
        # `exclude_user_ids` exists for the caller that has ALREADY addressed somebody
        # directly and is now broadcasting to their role: without it, an HR drafter told
        # "your scorecard was sent back" by name is told again by the HR fan-out --
        # two bells and two mails for one event.
        skip = {str(u) for u in (exclude_user_ids or []) if u}
        await notify_users(
            [str(r["_id"]) for r in rows if str(r["_id"]) not in skip],
            title, message, kind=kind, link=link, email=email,
            template=template, context=context,
        )
    except Exception as e:
        print(f"[WARN] HRMS role notify failed for company {company_id}: {e}")
