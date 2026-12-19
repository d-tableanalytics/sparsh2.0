"""Delivery-guard validator — proves a development machine cannot reach a real inbox or phone.

Runs entirely in memory: the SMTP sender, the Meta HTTP POST and the notification log are all
replaced by recorders. No network, no Gmail, no Meta, no Mongo reads or writes. Safe to run at
any time, on any machine.

What each check proves:

  defaults        Production needs no .env change: the built-in defaults are live / live /
                  schedulers on, i.e. exactly the behaviour before the guard existed.
  live            In live mode a message passes through untouched (same object, same recipients).
  log_only mail   No SMTP connection is attempted, the caller is told False, and no row is
                  written to the notifications collection (a dev machine may share the real DB).
  redirect        Only MAIL_REDIRECT_TO receives the mail; To/Cc are replaced; the original
                  message object the caller built is left untouched; the log says "redirected".
  fail safe       An unknown mode, or redirect with no address, behaves as log_only.
  whatsapp        In log_only no Meta POST is made by any of the three senders (free-form,
                  template, Leadership), and nothing is logged as sent.
  schedulers      RUN_SCHEDULERS=false is reported, and the startup banner names every guard.

Usage (PowerShell, from backend/):
    python scripts/validate_mail_sandbox.py
"""
from __future__ import annotations

import asyncio
import os
import sys
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

OK, BAD = "[PASS]", "[FAIL]"
_results: list = []


def check(label: str, condition: bool, detail: str = "") -> bool:
    _results.append(bool(condition))
    print(f"{OK if condition else BAD} {label}" + (f"  ({detail})" if detail else ""))
    return bool(condition)


def section(title: str) -> None:
    print(f"\n-- {title} " + "-" * max(0, 62 - len(title)))


from app.config.settings import Settings, settings  # noqa: E402
from app.services import delivery_guard, smtp_delivery, notification_service  # noqa: E402
from app.services import leadership_wa_service  # noqa: E402

_SAVED = {k: getattr(settings, k) for k in (
    "MAIL_DELIVERY_MODE", "MAIL_REDIRECT_TO", "WHATSAPP_DELIVERY_MODE", "RUN_SCHEDULERS",
    "SMTP_USERNAME", "SMTP_PASSWORD", "WHATSAPP_ACCESS_TOKEN", "WHATSAPP_PHONE_NUMBER_ID")}


def configure(**values) -> None:
    for key, value in values.items():
        setattr(settings, key, value)
    delivery_guard._warned.clear()


def restore() -> None:
    configure(**_SAVED)


class Recorder:
    """Stands in for the pooled SMTP sender, the Meta POST and the notification log."""

    def __init__(self):
        self.smtp_calls = []
        self.posts = []
        self.logs = []

    async def smtp_send(self, message, to_addrs):
        self.smtp_calls.append((message, list(to_addrs)))
        return True, None

    def post(self, *args, **kwargs):
        self.posts.append((args, kwargs))

        class _Resp:
            status_code = 200
            text = "{}"

            def json(self):
                return {"messages": [{"id": "wamid.fake"}]}
        return _Resp()

    async def log(self, *args, **kwargs):
        self.logs.append((args, kwargs))


def make_message(to="person@example.com", cc=None, subject="Hello"):
    msg = MIMEMultipart()
    msg["From"] = "sender@example.com"
    msg["To"] = to
    if cc:
        msg["Cc"] = ", ".join(cc)
    msg["Subject"] = subject
    msg.attach(MIMEText("<p>body</p>", "html"))
    return msg


def install(rec: Recorder):
    """Swap in the recorders. Returns an undo function."""
    import requests
    saved = (smtp_delivery.delivery.send_message, requests.post,
             notification_service.requests.post, notification_service.log_notification)
    smtp_delivery.delivery.send_message = rec.smtp_send
    requests.post = rec.post
    notification_service.requests.post = rec.post
    notification_service.log_notification = rec.log

    def undo():
        (smtp_delivery.delivery.send_message, requests.post,
         notification_service.requests.post, notification_service.log_notification) = saved
    return undo


async def check_defaults():
    section("production defaults are unchanged")
    fields = Settings.model_fields
    check("MAIL_DELIVERY_MODE defaults to live", fields["MAIL_DELIVERY_MODE"].default == "live")
    check("WHATSAPP_DELIVERY_MODE defaults to live", fields["WHATSAPP_DELIVERY_MODE"].default == "live")
    check("RUN_SCHEDULERS defaults to true", fields["RUN_SCHEDULERS"].default is True)
    check("MAIL_REDIRECT_TO defaults to empty", fields["MAIL_REDIRECT_TO"].default is None)
    configure(MAIL_DELIVERY_MODE="live", WHATSAPP_DELIVERY_MODE="live", RUN_SCHEDULERS=True)
    check("all-live prints no startup banner", delivery_guard.startup_banner() == [])


async def check_live():
    section("live mode passes mail through untouched")
    configure(MAIL_DELIVERY_MODE="live")
    rec = Recorder()
    undo = install(rec)
    try:
        msg = make_message(cc=["cc@example.com"])
        ok, err = await smtp_delivery.send_message(msg, ["person@example.com", "cc@example.com"])
        check("send reports success", ok and err is None, str(err))
        check("exactly one SMTP send", len(rec.smtp_calls) == 1)
        sent_msg, sent_to = rec.smtp_calls[0]
        check("the very same message object is sent", sent_msg is msg)
        check("recipients unchanged", sent_to == ["person@example.com", "cc@example.com"], str(sent_to))

        configure(SMTP_USERNAME="sender@example.com", SMTP_PASSWORD="x")
        rec.logs.clear()
        result = await notification_service.send_email_notification("person@example.com", "S", "<p>b</p>", slug="t")
        check("send_email_notification returns True", result is True)
        check("one log row with status 'sent'", len(rec.logs) == 1 and rec.logs[0][0][5] == "sent",
              str([a[0][5] for a in rec.logs]))
    finally:
        undo()


async def check_log_only_mail():
    section("log_only: no SMTP, no DB row")
    configure(MAIL_DELIVERY_MODE="log_only", SMTP_USERNAME="sender@example.com", SMTP_PASSWORD="x")
    rec = Recorder()
    undo = install(rec)
    try:
        ok, err = await smtp_delivery.send_message(make_message(), ["person@example.com"])
        check("send reports not delivered", ok is False)
        check("error is marked suppressed", delivery_guard.is_suppressed(err), str(err)[:60])
        check("SMTP sender was never called", rec.smtp_calls == [])

        result = await notification_service.send_email_notification(
            "person@example.com", "S", "<p>b</p>", slug="t", cc=["cc@example.com"])
        check("send_email_notification returns False", result is False)
        check("SMTP still never called", rec.smtp_calls == [])
        check("NO notifications row written", rec.logs == [], str(rec.logs[:1]))
    finally:
        undo()


async def check_redirect():
    section("redirect: only the dev inbox receives it")
    configure(MAIL_DELIVERY_MODE="redirect", MAIL_REDIRECT_TO="dev@example.com",
              SMTP_USERNAME="sender@example.com", SMTP_PASSWORD="x")
    rec = Recorder()
    undo = install(rec)
    try:
        msg = make_message(to="person@example.com", cc=["cc@example.com"], subject="Original")
        ok, err = await smtp_delivery.send_message(msg, ["person@example.com", "cc@example.com"])
        check("send reports success", ok is True)
        check("result is marked redirected", delivery_guard.is_redirected(err), str(err)[:60])
        sent_msg, sent_to = rec.smtp_calls[0]
        check("envelope goes ONLY to the dev inbox", sent_to == ["dev@example.com"], str(sent_to))
        check("To header is the dev inbox", sent_msg["To"] == "dev@example.com", str(sent_msg["To"]))
        check("Cc header removed", sent_msg["Cc"] is None, str(sent_msg["Cc"]))
        check("subject names the original recipients",
              "person@example.com" in str(sent_msg["Subject"]) and "Original" in str(sent_msg["Subject"]),
              str(sent_msg["Subject"]))
        check("caller's message object left untouched",
              msg["To"] == "person@example.com" and msg["Cc"] == "cc@example.com" and msg["Subject"] == "Original")

        rec.logs.clear()
        await notification_service.send_email_notification("person@example.com", "S", "<p>b</p>", slug="t")
        check("log row says 'redirected', not 'sent'",
              len(rec.logs) == 1 and rec.logs[0][0][5] == "redirected", str([a[0][5] for a in rec.logs]))
    finally:
        undo()


async def check_fail_safe():
    section("bad configuration fails safe to log_only")
    configure(MAIL_DELIVERY_MODE="lve")
    check("unknown mail mode -> log_only", delivery_guard.mail_mode() == "log_only")
    configure(MAIL_DELIVERY_MODE="redirect", MAIL_REDIRECT_TO="")
    check("redirect without address -> log_only", delivery_guard.mail_mode() == "log_only")
    configure(MAIL_DELIVERY_MODE=" LIVE ")
    check("case and spaces tolerated for live", delivery_guard.mail_mode() == "live")
    configure(WHATSAPP_DELIVERY_MODE="off")
    check("unknown WhatsApp mode -> blocked", delivery_guard.whatsapp_blocked())


async def check_whatsapp():
    section("WhatsApp log_only: no Meta POST from any sender")
    configure(WHATSAPP_DELIVERY_MODE="log_only", WHATSAPP_ACCESS_TOKEN="t", WHATSAPP_PHONE_NUMBER_ID="1")
    rec = Recorder()
    undo = install(rec)
    try:
        r1 = await notification_service.send_whatsapp_notification("9876543210", "hi", slug="t")
        r2 = await notification_service.send_whatsapp_template("9876543210", "tpl", "en", ["a"], slug="t")
        r3 = await leadership_wa_service._post_template("9876543210", "tpl", "en", [], ["a"])
        check("free-form returns False", r1 is False)
        check("template returns False", r2 is False)
        check("Leadership returns ok=False", r3.get("ok") is False and "suppressed" in str(r3.get("error")),
              str(r3))
        check("no HTTP POST made", rec.posts == [], f"posts={len(rec.posts)}")
        check("nothing logged as sent", rec.logs == [], str(rec.logs[:1]))

        configure(WHATSAPP_DELIVERY_MODE="live")
        r4 = await notification_service.send_whatsapp_template("9876543210", "tpl", "en", ["a"], slug="t")
        check("live mode still posts to Meta", r4 is True and len(rec.posts) == 1)
    finally:
        undo()


async def check_schedulers():
    section("schedulers flag and banner")
    configure(MAIL_DELIVERY_MODE="log_only", WHATSAPP_DELIVERY_MODE="log_only", RUN_SCHEDULERS=False)
    check("RUN_SCHEDULERS=false is honoured", delivery_guard.schedulers_enabled() is False)
    banner = " | ".join(delivery_guard.startup_banner())
    check("banner names mail, WhatsApp and schedulers",
          "MAIL" in banner and "WHATSAPP" in banner and "SCHEDULERS" in banner, banner)
    src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "main.py"),
               encoding="utf-8").read()
    check("main.py starts the scheduler only when enabled",
          "if delivery_guard.schedulers_enabled():" in src and "start_reminder_scheduler()" in src)


async def main():
    try:
        await check_defaults()
        await check_live()
        await check_log_only_mail()
        await check_redirect()
        await check_fail_safe()
        await check_whatsapp()
        await check_schedulers()
    finally:
        restore()
    passed = sum(_results)
    print(f"\n{passed}/{len(_results)} checks passed")
    return 0 if passed == len(_results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
