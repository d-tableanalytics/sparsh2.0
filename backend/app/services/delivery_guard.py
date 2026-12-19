"""
Outbound delivery guard — the one place that decides whether a message may leave this server.

WHY THIS EXISTS
---------------
A developer machine runs the same code against the same .env shape as production, including
real SMTP and WhatsApp credentials. Without a guard, starting the backend locally starts the
scheduler (escalation ladder, reminders, HRMS jobs) and any click in the UI can mail or message
real people. This module lets a machine say "nothing leaves here" with three settings, and the
two choke points — smtp_delivery.send_message() for every email, and the Meta message POSTs for
every WhatsApp — ask it before touching the network.

PRODUCTION IS UNCHANGED
-----------------------
Every setting defaults to today's behaviour (`live`, schedulers on). Production does not need
its .env touched. The guard only ever REMOVES delivery; it never adds a recipient or a send.

  MAIL_DELIVERY_MODE      live      → send normally (default)
                          log_only  → never connect to SMTP; the caller is told it was suppressed
                          redirect  → every mail goes ONLY to MAIL_REDIRECT_TO, Cc/Bcc removed,
                                      subject prefixed with the original recipients
  WHATSAPP_DELIVERY_MODE  live      → send normally (default)
                          log_only  → never POST a message to Meta
  RUN_SCHEDULERS          true      → start the background loop (default)
                          false     → do not start it

An unrecognised mode value FAILS SAFE to log_only and says so loudly: a typo in a development
.env must not quietly turn mail back on.

WHAT log_only DOES NOT DO
-------------------------
It stops delivery and keeps suppressed sends out of the `notifications` log. It does not stop
the ACTION that triggered the mail: a suppressed send is reported to its caller as not delivered,
so a screen action (Resend a form link, schedule an activity) still runs and may record its own
"failed"/"skipped" status on its own document — and the action itself writes its business data.
On a machine pointed at a shared or production database, do not perform real actions; the guard
protects inboxes and phones, not data.
"""
from __future__ import annotations

import copy
import logging
from typing import List, Optional, Tuple

from app.config.settings import settings

logger = logging.getLogger(__name__)

MODE_LIVE = "live"
MODE_LOG_ONLY = "log_only"
MODE_REDIRECT = "redirect"

_MAIL_MODES = (MODE_LIVE, MODE_LOG_ONLY, MODE_REDIRECT)
_WA_MODES = (MODE_LIVE, MODE_LOG_ONLY)

# Prefixes on the error string a guarded send returns, so a caller that logs the outcome can
# record "suppressed" / "redirected" instead of claiming "sent" or "failed".
SUPPRESSED_PREFIX = "[suppressed]"
REDIRECTED_PREFIX = "[redirected]"

_warned: set = set()


def _warn_once(key: str, message: str) -> None:
    if key not in _warned:
        _warned.add(key)
        logger.error(message)


def _normalise(value: Optional[str]) -> str:
    return str(value or "").strip().lower()


def mail_mode() -> str:
    """The effective mail mode. Unknown values and an unusable redirect fail safe to log_only."""
    raw = _normalise(settings.MAIL_DELIVERY_MODE) or MODE_LIVE
    if raw not in _MAIL_MODES:
        _warn_once("mail_mode", f"MAIL_DELIVERY_MODE={settings.MAIL_DELIVERY_MODE!r} is not one of "
                                f"{', '.join(_MAIL_MODES)} — treating it as log_only. NO email will be sent.")
        return MODE_LOG_ONLY
    if raw == MODE_REDIRECT and not redirect_address():
        _warn_once("mail_redirect", "MAIL_DELIVERY_MODE=redirect but MAIL_REDIRECT_TO is empty — "
                                    "treating it as log_only. NO email will be sent.")
        return MODE_LOG_ONLY
    return raw


def redirect_address() -> str:
    return str(settings.MAIL_REDIRECT_TO or "").strip()


def whatsapp_mode() -> str:
    raw = _normalise(settings.WHATSAPP_DELIVERY_MODE) or MODE_LIVE
    if raw not in _WA_MODES:
        _warn_once("wa_mode", f"WHATSAPP_DELIVERY_MODE={settings.WHATSAPP_DELIVERY_MODE!r} is not one of "
                              f"{', '.join(_WA_MODES)} — treating it as log_only. NO WhatsApp will be sent.")
        return MODE_LOG_ONLY
    return raw


def whatsapp_blocked() -> bool:
    return whatsapp_mode() != MODE_LIVE


def whatsapp_suppressed_error() -> str:
    return f"{SUPPRESSED_PREFIX} WHATSAPP_DELIVERY_MODE=log_only — not sent from this server"


def schedulers_enabled() -> bool:
    return bool(settings.RUN_SCHEDULERS)


def is_suppressed(error: Optional[str]) -> bool:
    return bool(error) and str(error).startswith(SUPPRESSED_PREFIX)


def is_redirected(error: Optional[str]) -> bool:
    return bool(error) and str(error).startswith(REDIRECTED_PREFIX)


def guard_mail(message, to_addrs: List[str]) -> Tuple[str, object, List[str], Optional[str]]:
    """Decide what happens to one outgoing email.

    Returns (action, message, to_addrs, note):
      ("send",     message,  to_addrs, None)  — live: unchanged
      ("send",     rewritten, [redirect], "[redirected] …") — redirect: a COPY, original untouched
      ("suppress", message,  [],       "[suppressed] …")  — log_only: do not connect at all
    """
    mode = mail_mode()
    original = [a for a in (to_addrs or []) if a]
    if mode == MODE_LIVE:
        return "send", message, to_addrs, None
    if mode == MODE_LOG_ONLY:
        note = f"{SUPPRESSED_PREFIX} MAIL_DELIVERY_MODE=log_only — not sent (to: {', '.join(original)})"
        logger.warning("MAIL SUPPRESSED (log_only): subject=%r to=%s",
                       _header(message, "Subject"), original)
        return "suppress", message, [], note

    target = redirect_address()
    rewritten = copy.deepcopy(message)
    for header in ("To", "Cc", "Bcc"):
        while header in rewritten:
            del rewritten[header]
    rewritten["To"] = target
    subject = _header(message, "Subject")
    if "Subject" in rewritten:
        del rewritten["Subject"]
    rewritten["Subject"] = f"[DEV → {', '.join(original)}] {subject}"
    note = f"{REDIRECTED_PREFIX} sent to {target} instead of {', '.join(original)}"
    logger.warning("MAIL REDIRECTED: subject=%r original=%s → %s", subject, original, target)
    return "send", rewritten, [target], note


def _header(message, name: str) -> str:
    try:
        return str(message.get(name) or "")
    except Exception:
        return ""


def startup_banner() -> List[str]:
    """Human lines describing anything that is NOT live, for the startup log. Empty in production."""
    lines = []
    mode = mail_mode()
    if mode == MODE_LOG_ONLY:
        lines.append("MAIL: LOG ONLY — no email will leave this server")
    elif mode == MODE_REDIRECT:
        lines.append(f"MAIL: REDIRECT — every email goes only to {redirect_address()}")
    if whatsapp_blocked():
        lines.append("WHATSAPP: LOG ONLY — no WhatsApp message will leave this server")
    if not schedulers_enabled():
        lines.append("SCHEDULERS: OFF — reminders, escalations and daily jobs will not run")
    return lines
