"""HRMS ▸ internal alert emails — the editable templates.

Every email the HRMS workflow sends to the ERP's own people (HR, MD, hiring managers, recruiters,
employees) used to be the in-app notification's title and message, written in code. Each one is
now a trigger in Notification Templates ▸ HRMS Alerts, where an admin can change the wording
(for every company or for one) or switch the email off.

HOW THE WORDING IS CHOSEN (hrms_notify_service._alert_email)
  no template saved      → the exact title and message the code built, byte-for-byte as before
  template on            → its subject and body, filled from the context the call site passes
  template off           → no email (the in-app bell notification is still sent)

The `subject` / `body` below are the built-in wording written as a template. They are what the
editor opens with, and what fetch_template falls back to. They are NOT what the default path
sends — that is always the code's own title/message — so a slip in this file can never change an
email nobody customised. scripts/validate_hrms_alert_templates.py proves each renders identically
to the code anyway, and hrms_notify_service logs a warning if one ever drifts.

Every template can also use {{title}} and {{message}} (the standard text) and {{name}} (the
recipient's name), so an admin can wrap the standard text instead of rewriting it.

Conditional sentences arrive ready-made in one placeholder (e.g. {{note_part}}), because
templates have no if/else.
"""

# Always available, whatever the trigger.
COMMON_VARS = ["name", "title", "message"]

G_REQ = "Requisitions & SLA"
G_SCORE = "Position scorecards"
G_INT = "Interviews & assessments"
G_OFFER = "Offers, negotiation & exceptions"
G_JOIN = "Onboarding & pre-boarding"
G_PROB = "Probation & employee check-ins"
G_EXIT = "Exit"
G_POLICY = "Policies, postings & retention"


def _a(slug, label, group, description, variables, subject, body):
    return {"slug": slug, "label": label, "group": group, "description": description,
            "variables": list(variables), "subject": subject, "body": body}


HRMS_ALERTS = [
    # ── Requisitions & SLA ──
    _a("hrms_req_needs_review", "Requisition Needs HR Review", G_REQ,
       "A hiring requisition is raised. Goes to HR.",
       ["request_no", "raised_by", "designation", "vacancy"],
       "Hiring requisition {{request_no}} needs review",
       "{{raised_by}} raised a requisition for {{designation}} ({{vacancy}} vacancy). It is waiting for your review."),
    _a("hrms_req_no_hr_reviewer", "No HR Reviewer for Requisition", G_REQ,
       "A requisition is raised but the company has no HR user to review it. Goes to the MD.",
       ["request_no", "raised_by", "designation"],
       "No HR reviewer for requisition {{request_no}}",
       "{{raised_by}} raised a requisition for {{designation}}, but this company has no user with the HR role, "
       "so it cannot be reviewed. Assign the HR governance role to someone to unblock it."),
    _a("hrms_req_escalation_approval", "Requisition Needs Escalation Approval", G_REQ,
       "An over-sanction requisition reaches the next approver in the escalation chain. Goes to that approver.",
       ["request_no", "designation", "sanction_sentence", "level", "levels"],
       "Requisition {{request_no}} needs your escalation approval",
       "{{designation}} exceeds the sanctioned strength. {{sanction_sentence}} You are level {{level}} of "
       "{{levels}} in the approval chain; MD approval is still required after."),
    _a("hrms_req_escalation_cleared", "Requisition Cleared Escalation", G_REQ,
       "An over-sanction requisition clears the whole escalation chain. Goes to HR.",
       ["request_no", "designation", "sanction_sentence"],
       "Over-sanction requisition {{request_no}} cleared escalation",
       "The escalation chain for {{designation}} is complete; the position scorecard is the next gate. "
       "{{sanction_sentence}}"),
    _a("hrms_req_escalation_rejected", "Requisition Rejected at Escalation", G_REQ,
       "An escalation approver rejects a requisition. Goes to the person who raised it.",
       ["request_no", "designation", "remarks"],
       "Requisition {{request_no}} rejected at escalation",
       "Your requisition for {{designation}} was rejected during escalation review. Reason: {{remarks}}"),
    _a("hrms_req_approved", "Requisition Approved", G_REQ,
       "The position scorecard is approved and sourcing can start. Goes to the person who raised it.",
       ["request_no", "designation"],
       "Requisition {{request_no}} approved",
       "The scorecard for {{designation}} is approved - sourcing is now enabled."),
    _a("hrms_req_rejected", "Requisition Rejected", G_REQ,
       "A requisition is rejected at HR review, scorecard approval or approval. Goes to the person who raised it.",
       ["request_no", "designation", "stage", "remarks"],
       "Requisition {{request_no}} rejected",
       "Your requisition for {{designation}} was rejected at {{stage}}. Reason: {{remarks}}"),
    _a("hrms_sla_breached", "Hiring SLA Breached", G_REQ,
       "A hiring stage runs past its target working days. Goes to HR and the MD.",
       ["request_no", "detail", "designation"],
       "SLA breached on {{request_no}}",
       "{{detail}} ({{designation}})"),

    # ── Position scorecards ──
    _a("hrms_scorecard_needs_approval", "Scorecard Needs Approval", G_SCORE,
       "A position scorecard is drafted. Goes to the hiring manager (or every HOD) and, for a managerial role, the MD.",
       ["scr_no", "drafted_by", "designation", "managerial_note"],
       "Scorecard {{scr_no}} needs approval",
       "{{drafted_by}} drafted the position scorecard for {{designation}}. Sourcing cannot begin until it is "
       "approved.{{managerial_note}}"),
    _a("hrms_scorecard_resubmitted", "Scorecard Needs Approval Again", G_SCORE,
       "A scorecard is revised and goes back into the approval queue. Goes to the approvers.",
       ["scr_no", "designation", "revision_note"],
       "Scorecard {{scr_no}} needs approval again",
       "The scorecard for {{designation}} was revised{{revision_note}} It is back in the approval queue."),
    _a("hrms_scorecard_sent_back", "Scorecard Sent Back", G_SCORE,
       "An approver sends a scorecard back. Goes to its drafter and HR.",
       ["scr_no", "remarks"],
       "Scorecard {{scr_no}} was sent back",
       "Reason: {{remarks}}"),
    _a("hrms_scorecard_approved", "Scorecard Fully Approved", G_SCORE,
       "Every required approver has signed a scorecard. Goes to HR.",
       ["scr_no", "designation", "next_step"],
       "Scorecard {{scr_no}} is fully approved",
       "The bar for {{designation}} is set{{next_step}}"),
    _a("hrms_scorecard_needs_management", "Scorecard Still Needs Management", G_SCORE,
       "The hiring manager has signed a managerial-role scorecard; Management has not. Goes to the MD.",
       ["scr_no", "designation"],
       "Scorecard {{scr_no}} still needs Management",
       "{{designation}} is a managerial role; the hiring manager has signed and Management's approval is the one outstanding."),
    _a("hrms_scorecard_needs_manager", "Scorecard Still Needs Hiring Manager", G_SCORE,
       "Management has signed a scorecard; the hiring manager has not. Goes to the person who raised the requisition.",
       ["scr_no", "designation"],
       "Scorecard {{scr_no}} still needs the hiring manager",
       "Management has signed the scorecard for {{designation}}; your approval is the one outstanding."),

    # ── Interviews & assessments ──
    _a("hrms_interview_scheduled", "Interview Scheduled / Rescheduled", G_INT,
       "An interview is booked or moved. Goes to the interviewer.",
       ["verb", "candidate_name", "round", "when", "duration", "where", "where_part"],
       "Interview {{verb}}: {{candidate_name}}",
       "{{round}} on {{when}} ({{duration}} min).{{where_part}}"),
    _a("hrms_interview_cancelled", "Interview Cancelled", G_INT,
       "An interview is cancelled. Goes to the interviewer.",
       ["candidate_name", "round"],
       "Interview cancelled: {{candidate_name}}",
       "The {{round}} has been cancelled."),
    _a("hrms_assessment_decision_needed", "Assessment Needs Your Decision", G_INT,
       "HR has reviewed a candidate's assessment and the hiring manager's decision is still due. Goes to the hiring manager.",
       ["assessment_no", "reviewed_by", "candidate_name"],
       "Assessment {{assessment_no}} needs your decision",
       "{{reviewed_by}} has reviewed {{candidate_name}}. Yours is the remaining decision."),

    # ── Offers, negotiation & exceptions ──
    _a("hrms_negotiation_outside_band", "Salary Proposal Outside Band", G_OFFER,
       "A negotiation round proposes a salary above or below the approved band. Goes to the MD and Finance.",
       ["verdict", "candidate_name", "round", "designation", "proposed", "band_min", "band_max"],
       "Salary proposal {{verdict}} the approved band: {{candidate_name}}",
       "Round {{round}} for {{designation}} proposes {{proposed}} against an approved band of {{band_min}} to "
       "{{band_max}}. An offer at this figure will need the budget re-approved or an approved Offer Outside "
       "Budget exception."),
    _a("hrms_offer_response", "Offer Accepted / Declined", G_OFFER,
       "A candidate accepts or declines an offer. Goes to HR.",
       ["verb", "candidate_name", "offer_no", "note", "note_part"],
       "Offer {{verb}}: {{candidate_name}}",
       "{{candidate_name}} has {{verb}} {{offer_no}}.{{note_part}}"),
    _a("hrms_exception_raised", "Exception Needs a Decision", G_OFFER,
       "An exception (e.g. offer outside budget) is raised. Goes to the MD and Finance.",
       ["exc_no", "raised_by", "exception_type", "request_no", "scope_part", "ctc_part", "reason"],
       "Exception {{exc_no}} needs a decision",
       '{{raised_by}} requests "{{exception_type}}" on {{request_no}}{{scope_part}}{{ctc_part}}Reason: {{reason}}'),
    _a("hrms_exception_approved", "Exception Approved", G_OFFER,
       "An exception is approved. Goes to the person who raised it.",
       ["exc_no", "exception_type", "request_no", "approved_by", "gate_part"],
       "Exception {{exc_no}} approved",
       '"{{exception_type}}" on {{request_no}} was approved by {{approved_by}}.{{gate_part}}'),
    _a("hrms_exception_rejected", "Exception Rejected", G_OFFER,
       "An exception is refused. Goes to the person who raised it.",
       ["exc_no", "exception_type", "request_no", "remarks"],
       "Exception {{exc_no}} rejected",
       '"{{exception_type}}" on {{request_no}} was refused. Reason: {{remarks}}'),
    _a("hrms_background_rejected", "Background Verification Rejected", G_OFFER,
       "A candidate's background verification is rejected. Goes to HR and the MD.",
       ["candidate_name", "decided_by", "remarks"],
       "Verification REJECTED: {{candidate_name}}",
       "{{candidate_name}}'s background verification was rejected by {{decided_by}}. {{remarks}}"),

    # ── Onboarding & pre-boarding ──
    _a("hrms_onboarding_not_opened", "Onboarding Could Not Be Opened", G_JOIN,
       "An appointment letter is sent but onboarding could not be opened automatically. Goes to HR.",
       ["candidate_name", "appointment_no", "reason", "reason_part"],
       "Onboarding NOT opened: {{candidate_name}}",
       "The appointment letter {{appointment_no}} was sent, but onboarding could not be opened "
       "automatically{{reason_part}}. Start it from the onboarding board."),
    _a("hrms_appointment_acknowledged", "Appointment Letter Acknowledged", G_JOIN,
       "A candidate acknowledges their appointment letter. Goes to HR.",
       ["candidate_name", "appointment_no", "joining_date"],
       "Appointment letter acknowledged: {{candidate_name}}",
       "{{appointment_no}} was acknowledged. They are due to join {{joining_date}}."),
    _a("hrms_preonboarding_submitted", "Pre-onboarding Submitted", G_JOIN,
       "A new joiner submits their details and documents. Goes to HR.",
       ["candidate_name", "onb_no", "document_count"],
       "Pre-onboarding submitted: {{candidate_name}}",
       "{{onb_no}} — their details and {{document_count}} document(s) are ready to verify."),
    _a("hrms_bg_check_flagged", "Background Check Flagged", G_JOIN,
       "A joiner's background check is flagged during onboarding. Goes to HR and the MD.",
       ["candidate_name", "onb_no"],
       "Background check flagged: {{candidate_name}}",
       "{{onb_no}} was flagged during background verification. An Employee ID cannot be issued until this is resolved."),
    _a("hrms_employee_created", "Employee Created", G_JOIN,
       "An Employee ID is issued. Goes to HR and the MD.",
       ["candidate_name", "employee_code"],
       "Employee created: {{candidate_name}}",
       "{{employee_code}} has been issued. They now appear in the employee directory and can be linked to a login account."),
    _a("hrms_preboarding_at_risk", "Joiner At Risk", G_JOIN,
       "A pre-boarding call suggests the candidate may not join. Goes to the recruiter and the hiring manager.",
       ["candidate_name", "mode", "contacted_at", "notes", "counter_offer_note"],
       "At risk: {{candidate_name}} may not join",
       "{{mode}} on {{contacted_at}}: {{notes}}{{counter_offer_note}}"),
    _a("hrms_preboarding_contact_due", "Pre-boarding Contact Due", G_JOIN,
       "Daily: candidates waiting to join have not been contacted recently. Goes to their recruiter.",
       ["count", "candidate_list"],
       "{{count}} pre-boarding candidate(s) need contact",
       "{{candidate_list}}"),
    _a("hrms_preboarding_unassigned", "Pre-boarding Without Recruiter", G_JOIN,
       "Daily: candidates waiting to join have no recruiter assigned. Goes to HR.",
       ["count", "candidate_list"],
       "{{count}} pre-boarding candidate(s) have no recruiter assigned",
       "{{candidate_list}}"),
    _a("hrms_orientation_overdue", "Orientation Overdue", G_JOIN,
       "Daily: a joiner still has mandatory orientation items open. Goes to HR.",
       ["employee_name", "employee_code", "joined_on", "open_count", "open_items"],
       "Orientation overdue: {{employee_name}}",
       "{{employee_name}} ({{employee_code}}) joined on {{joined_on}} and still has {{open_count}} mandatory "
       "orientation item(s) open: {{open_items}}."),

    # ── Probation & employee check-ins ──
    _a("hrms_probation_review_due", "Probation Review Due", G_PROB,
       "Daily: a probation review is still pending close to its end date. Goes to the reviewer and HR.",
       ["employee_name", "employee_code", "days_left", "ends_on", "prb_no"],
       "Probation review due in {{days_left}} day(s): {{employee_name}}",
       "{{employee_name}} ({{employee_code}}) completes probation on {{ends_on}}. Review {{prb_no}} is still "
       "Pending — the confirmation decision is due before that date."),
    _a("hrms_probation_confirmed", "Probation Confirmed", G_PROB,
       "An employee's probation is confirmed. Goes to HR.",
       ["employee_name", "prb_no", "requisition_note"],
       "Probation confirmed: {{employee_name}}",
       "{{prb_no}} is confirmed.{{requisition_note}} The personnel file can now be closed."),
    _a("hrms_probation_not_confirmed", "Probation Not Confirmed", G_PROB,
       "An employee's probation is ended without confirmation. Goes to HR.",
       ["employee_name", "prb_no", "remarks"],
       "Probation not confirmed: {{employee_name}}",
       "{{prb_no}} was ended. Reason: {{remarks}}. HR owns the exit steps."),
    _a("hrms_pulse_followup", "Pulse Survey Follow-up", G_PROB,
       "A new joiner's pulse survey score is at or below the follow-up threshold. Goes to HR.",
       ["employee_name", "employee_code", "score", "milestone"],
       "Pulse survey follow-up: {{employee_name}}",
       "{{employee_name}} ({{employee_code}}) scored {{score}}/5 on their {{milestone}}-day pulse survey — at "
       "or below the follow-up threshold. A conversation is recommended."),
    _a("hrms_pulse_ready", "Pulse Survey Ready", G_PROB,
       "A new joiner's pulse survey is issued. Goes to the employee.",
       ["milestone"],
       "Your {{milestone}}-day check-in is ready",
       "A short pulse survey about your first weeks is ready — your honest feedback helps us support you better."),

    # ── Exit ──
    _a("hrms_exit_initiated", "Exit Initiated", G_EXIT,
       "An employee's exit is raised. Goes to HR.",
       ["employee_name", "sep_no", "exit_type", "last_working_day"],
       "Exit initiated: {{employee_name}}",
       "{{sep_no}} ({{exit_type}}). Notice calculated to {{last_working_day}}. Start the retention conversation "
       "and record the decision."),
    _a("hrms_exit_early_release", "Early Release Needs Approval", G_EXIT,
       "An exit proposes leaving before the notice period ends. Goes to HR and admins.",
       ["employee_name", "sep_no"],
       "Early release needs approval: {{employee_name}}",
       "{{sep_no}} proposes leaving before the notice period ends. It cannot complete until somebody approves the waiver."),
    _a("hrms_exit_lwd_reached", "Last Working Day Reached", G_EXIT,
       "An employee reaches their last working day. Goes to HR.",
       ["employee_name", "sep_no"],
       "Last working day reached: {{employee_name}}",
       "{{sep_no}}: access has been revoked and the full & final settlement is open for input."),

    # ── Policies, postings & retention ──
    _a("hrms_policy_reviews_due", "Policy Reviews Due", G_POLICY,
       "Recruitment policies are due or overdue for review. Goes to the MD and HR.",
       ["count", "policy_list"],
       "{{count}} recruitment policy review(s) due",
       "{{policy_list}}"),
    _a("hrms_policy_ack_needed", "Policies Need Acknowledgement", G_POLICY,
       "An employee has policies they have not acknowledged. Goes to the employee.",
       ["count", "policy_phrase", "policy_list"],
       "{{count}} {{policy_phrase}} your acknowledgement",
       "{{policy_list}}"),
    _a("hrms_exec_search_pending", "Executive Search Needs Approval", G_POLICY,
       "A job posting uses Executive Search and needs Management approval. Goes to the MD.",
       ["posting_code", "posting_title"],
       "Executive Search posting {{posting_code}} needs your approval.",
       "{{posting_title}} ({{posting_code}}) uses Executive Search and cannot be published until you approve it. "
       "Open Job Postings and click Approve Executive Search."),
    _a("hrms_exec_search_approved", "Executive Search Approved", G_POLICY,
       "Management approves an Executive Search posting. Goes to the person who created it.",
       ["posting_code", "posting_title"],
       "Executive Search posting {{posting_code}} has been approved. You can now publish it.",
       "{{posting_title}} ({{posting_code}}) was approved for Executive Search. It is back in Draft - open Job "
       "Postings and click Publish."),
    _a("hrms_retention_purge", "Retention Purge Awaiting Approval", G_POLICY,
       "Records have passed their retention period and a purge batch is proposed. Goes to the MD.",
       ["batch_no", "record_count", "summary"],
       "Retention purge {{batch_no}} awaiting approval",
       "{{record_count}} record(s) have passed their retention floor. {{summary}} Nothing is redacted until this batch is approved."),
]

HRMS_ALERT_SLUGS = frozenset(a["slug"] for a in HRMS_ALERTS)

# notification_service.DEFAULT_TEMPLATES entries (slug + "_email").
HRMS_ALERT_DEFAULT_TEMPLATES = {
    f"{a['slug']}_email": {"subject": a["subject"], "body": a["body"]} for a in HRMS_ALERTS
}
