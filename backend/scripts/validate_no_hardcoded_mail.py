"""Guard: no new hardcoded email can slip in unnoticed.

Every email the application sends is now managed in Notification Templates (editable, and
switchable on/off). This static check fails the moment someone adds an email path that bypasses
that — so it can be reviewed and given a template instead of quietly going out as fixed text.

It reads source files only. No imports of app code, no database, no network. Safe anywhere.

Rules:
  1. Only the files listed in SENDERS may call send_email_notification( or
     smtp_delivery.send_message( directly. Each of them resolves its subject/body through a
     template (the reason is noted beside it). A new file calling either fails this check.
  2. Every HRMS notify_user / notify_users / notify_hrms_role call with email=True must name its
     HRMS Alerts template (template="hrms_…"), and that template must exist.

Usage (PowerShell, from backend/):
    python scripts/validate_no_hardcoded_mail.py
"""
import os
import re
import sys

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app")

SENDERS = {
    "services/notification_service.py": "the sender itself; template-based helpers + schedule conflict (fetch_template)",
    "services/tpms_notify_service.py": "TPMS lifecycle / follow-up emails via resolve_mail_template / render_tpms_mail",
    "services/tpms_escalation_service.py": "escalation ladder via render_tpms_mail; retry re-checks On/Off",
    "services/reminder_scheduler.py": "TPMS reminder via resolve_mail_template",
    "routes/forms.py": "form link resend via render_tpms_mail",
    "services/idf_process.py": "IDF emails via fetch_template",
    "services/idf_reports.py": "IDF MD report via render_idf_mail (fetch_template)",
    "services/hrms_notify_service.py": "HRMS adapter; template= routes through Notification Templates",
    "services/smtp_delivery.py": "the SMTP layer (delivery guard lives here)",
    "services/delivery_guard.py": "names smtp_delivery.send_message in its docs only; sends nothing",
}

DIRECT_SEND = re.compile(r"\bsend_email_notification\(|\bsmtp_delivery\.send_message\(")
HRMS_CALL = re.compile(r"\b(?:notify_user|notify_users|notify_hrms_role)\(")

OK, BAD = "[PASS]", "[FAIL]"
results = []


def check(label, cond, detail=""):
    results.append(bool(cond))
    print(f"{OK if cond else BAD} {label}" + (f"  ({detail})" if detail else ""))


def _calls(src, start_re):
    """Yield the text of each call (balanced parentheses) starting at a match of start_re."""
    for m in start_re.finditer(src):
        depth, i = 0, m.end() - 1
        while i < len(src):
            if src[i] == "(":
                depth += 1
            elif src[i] == ")":
                depth -= 1
                if depth == 0:
                    yield src[m.start():i + 1], src.count("\n", 0, m.start()) + 1
                    break
            i += 1


def main():
    offenders, missing_tpl, unknown_tpl = [], [], []
    tpl_src = open(os.path.join(ROOT, "services", "hrms_alert_templates.py"), encoding="utf-8").read()
    known = set(re.findall(r'_a\("(hrms_[a-z_]+)"', tpl_src))

    for dirpath, _, files in os.walk(ROOT):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            if "/tests/" in f"/{rel}":
                continue
            src = open(path, encoding="utf-8").read()
            if DIRECT_SEND.search(src) and rel not in SENDERS and not re.search(
                    r"^(async )?def send_email_notification", src, re.M):
                offenders.append(rel)
            if rel.startswith("services/hrms_") and rel != "services/hrms_notify_service.py":
                for call, line in _calls(src, HRMS_CALL):
                    if "email=True" not in call:
                        continue
                    m = re.search(r'template="([a-z_]+)"', call)
                    if not m:
                        missing_tpl.append(f"{rel}:{line}")
                    elif m.group(1) not in known:
                        unknown_tpl.append(f"{rel}:{line} -> {m.group(1)}")

    check("only template-aware files send email directly", not offenders,
          "new direct sender(s): " + ", ".join(offenders) if offenders else f"{len(SENDERS)} known senders")
    check("every HRMS email names its template", not missing_tpl, ", ".join(missing_tpl))
    check("every HRMS template named exists", not unknown_tpl, ", ".join(unknown_tpl))
    passed = sum(results)
    print(f"\n{passed}/{len(results)} checks passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
