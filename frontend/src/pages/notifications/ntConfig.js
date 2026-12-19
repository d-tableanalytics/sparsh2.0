/* ─────────────────────────────────────────────────────────────
   Notification Templates — shared vocabulary.

   Data and pure helpers only (no components), so every screen in the module describes a
   trigger, a module and a template's state in exactly the same words.
   ───────────────────────────────────────────────────────────── */
import {
  ListChecks, Repeat, CalendarDays, PlayCircle, Hourglass, ListTodo, UserCog,
  LayoutGrid, Award, Briefcase, Mail, MessageCircle, MessagesSquare, BellRing,
} from 'lucide-react';

export const inputCls =
  'w-full px-3 py-2 rounded-lg bg-[var(--input-bg)] border border-[var(--input-border)] text-[13px] font-medium outline-none focus:border-[var(--accent-indigo)] transition-colors';

export const errMsg = (e, fallback) => e?.response?.data?.detail || fallback;

export const CHANNEL_META = {
  email: { key: 'email', label: 'Email', icon: Mail },
  whatsapp: { key: 'whatsapp', label: 'WhatsApp', icon: MessageCircle },
};

export const TONE = {
  green: { c: 'var(--accent-green)', bg: 'var(--accent-green-bg)', bd: 'var(--accent-green-border)' },
  indigo: { c: 'var(--accent-indigo)', bg: 'var(--accent-indigo-bg)', bd: 'var(--accent-indigo-border)' },
  orange: { c: 'var(--accent-orange)', bg: 'var(--accent-orange-bg)', bd: 'var(--accent-orange-border)' },
  red: { c: 'var(--accent-red)', bg: 'var(--accent-red-bg)', bd: 'var(--accent-red-border)' },
  muted: { c: 'var(--text-muted)', bg: 'var(--input-bg)', bd: 'var(--border)' },
};

/* The order modules appear in, everywhere. */
export const MODULE_ORDER = [
  'delegation', 'checklist', 'event', 'session', 'upcoming', 'todo', 'system',
  'tpms', 'leadership', 'hrms', 'hrms_alerts', 'idf',
];

export const MODULE_ICON = {
  delegation: ListChecks,
  checklist: Repeat,
  event: CalendarDays,
  session: PlayCircle,
  upcoming: Hourglass,
  todo: ListTodo,
  system: UserCog,
  tpms: LayoutGrid,
  leadership: Award,
  hrms: Briefcase,
  hrms_alerts: BellRing,
  idf: MessagesSquare,
};

/* TPMS keys a notification by (activity × side × event). The event is the trigger; activity
   and side are chosen in TPMS's own editor. Words mirror tpms_notify_service's EVENT_*. */
export const TPMS_EVENTS = [
  { slug: 'schedule', label: 'Activity Scheduled', group: 'Activity lifecycle',
    description: "An activity is put on a company's TPMS calendar." },
  { slug: 'reminder', label: 'Activity Reminder', group: 'Activity lifecycle',
    description: 'An activity is coming due — sent on the days set in TPMS Reminder Rules.' },
  { slug: 'reschedule', label: 'Activity Rescheduled', group: 'Activity lifecycle',
    description: "An activity's date is moved." },
  { slug: 'cancel', label: 'Activity Cancelled', group: 'Activity lifecycle',
    description: 'An activity is cancelled.' },
  { slug: 'completed', label: 'Activity Completed', group: 'Activity lifecycle',
    description: 'An activity is confirmed complete.' },
  { slug: 'form_summary', label: 'Form Summary (HOD / MD)', group: 'After a review form',
    description: 'A review form is submitted. The summary goes to the HOD / MD.' },
  { slug: 'form_scorecard', label: 'Employee Scorecard', group: 'After a review form',
    description: 'A review form is submitted. The scorecard goes to the employee.' },
].map((t) => ({ ...t, channels: ['email', 'whatsapp'] })).concat([
  // Formerly written in code. Email only — none of them has ever sent WhatsApp.
  { slug: 'escalation_pending', label: 'Escalation – Pending (Day 1)', group: 'Escalations',
    description: '1 day after the scheduled date, when the activity is still not marked complete.' },
  { slug: 'escalation_critical', label: 'Escalation – Critical (Day 2)', group: 'Escalations',
    description: '2 days after the scheduled date, when the activity is still not complete. Goes to the MD.' },
  { slug: 'escalation_lapsed', label: 'Escalation – Lapsed (Day 3)', group: 'Escalations',
    description: '3 days after the scheduled date. The activity is marked Lapsed.' },
  { slug: 'learner_done', label: 'Marked Done – Awaiting Confirmation', group: 'Requests & follow-ups',
    description: 'A doer marks the activity done. Goes to the Sparsh team to confirm it.' },
  { slug: 'reschedule_request', label: 'Reschedule Requested', group: 'Requests & follow-ups',
    description: 'A doer asks to move the activity. Goes to the Sparsh team to approve or reject.' },
  { slug: 'reschedule_approved', label: 'Reschedule Approved', group: 'Requests & follow-ups',
    description: 'A reschedule request is approved. Goes to the doers.' },
  { slug: 'reschedule_rejected', label: 'Reschedule Rejected', group: 'Requests & follow-ups',
    description: 'A reschedule request is rejected. Goes to the doers.' },
  { slug: 'form_link_resend', label: 'Form Link Resent', group: 'Requests & follow-ups',
    description: 'An admin presses Resend on a form link. Goes to that person.' },
].map((t) => ({ ...t, channels: ['email'] })));

/* Modules whose templates live in their own stores and are managed by their own, existing
   screens — embedded in Notification Templates rather than rebuilt, so nothing about how they
   are stored or sent changes. */
export const EXTERNAL_MODULES = {
  tpms: {
    key: 'tpms', label: 'TPMS', external: true, channels: ['email', 'whatsapp'],
    description: 'Activity notifications for client companies — per activity, side and event.',
    triggers: TPMS_EVENTS,
  },
  leadership: {
    key: 'leadership', label: 'Leadership Score', external: true, channels: ['whatsapp'],
    description: 'The feedback invitation, one approved WhatsApp template per company.',
    triggers: [{
      slug: 'invitation', label: 'Feedback Invitation', channels: ['whatsapp'], group: '',
      description: 'HR or an administrator sends Leadership Score links. Each person asked for feedback gets their own link.',
    }],
  },
  hrms: {
    key: 'hrms', label: 'HRMS', external: true, channels: ['email'],
    description: 'Candidate communications — acknowledgement, rejection, interview and offer emails.',
    triggers: [{
      slug: 'candidate', label: 'Candidate Communications', channels: ['email'], group: '',
      description: 'An application arrives, a candidate is rejected, or an interview is scheduled or moved.',
    }],
  },
};

/* ── Sample values for previews ── */
const SAMPLE = {
  name: 'Priya Sharma', user_name: 'Priya Sharma', assigned_user: 'Priya Sharma',
  assignee_name: 'Priya Sharma', new_assignee: 'Priya Sharma', doer_name: 'Rahul Verma',
  previous_assignee: 'Rahul Verma', loop_person: 'Neha Gupta',
  assigned_by: 'Anil Mehta', actor_name: 'Anil Mehta', assigner_name: 'Anil Mehta',
  updated_by: 'Anil Mehta', created_by: 'Anil Mehta', deleted_by: 'Anil Mehta',
  task_name: 'Prepare quarterly sales report', title: 'Prepare quarterly sales report',
  subtask_name: 'Collect branch figures', parent_task: 'Quarterly review',
  todo_title: 'Call the vendor',
  deadline: '15 Sep 2026, 05:00 PM', task_deadline: '15 Sep 2026, 05:00 PM',
  due_date: '15 Sep 2026', old_deadline: '12 Sep 2026', new_deadline: '15 Sep 2026',
  occurrence_date: '15 Sep 2026', repeat_end_date: '31 Dec 2026', assigned_date: '10 Sep 2026',
  todo_due_date: '15 Sep 2026', todo_due_time: '05:00 PM',
  date: '15 Sep 2026', day: 'Tuesday', time: '05:00 PM', event_time: '15 Sep 2026, 05:00 PM',
  event_datetime: '15 Sep 2026, 05:00 PM', reminder_time: '1 hour before',
  critical_level: 'High', priority: 'High', task_status: 'In Progress', task_category: 'Sales',
  reason: 'Waiting for branch data', remark: 'Please share an update',
  description: 'Share the final numbers with the leadership team.',
  days_overdue: '2', days_remaining: '3', repeat_type: 'Weekly', repeat_interval: '1',
  series_total: '12', occurrence_note: '',
  event_title: 'Leadership Coaching Session', topic: 'Leadership Coaching Session',
  session_type: 'Coaching', meeting_link: 'https://meet.google.com/abc-defg-hij',
  meeting_url: 'https://meet.google.com/abc-defg-hij', batch_name: 'Batch A', quarter: 'Q3',
  email: 'priya@example.com', password: 'Temp@1234', login_url: 'https://sparsh.app/login',
  new_role: 'Manager', role: 'Manager', company_name: 'Acme Industries',
  // HRMS Alerts (preview samples; anything else falls back to a readable label)
  request_no: 'REQ-0042', designation: 'Sales Manager', vacancy: '2',
  candidate_name: 'Rahul Verma', employee_name: 'Asha Rao', employee_code: 'EMP-1201',
  scr_no: 'SCR-0007', sep_no: 'SEP-0003', prb_no: 'PRB-0004', offer_no: 'OFR-0011',
  remarks: 'Budget frozen this quarter', message: 'The standard message for this alert.',
  // TPMS (keys are written as the TPMS templates write them). Optional ready-made sentences
  // and tables preview empty, the way most real mails send them.
  Title: 'A&O Review — December', Activity: 'Accountability & Ownership Rating',
  Company_Name: 'MG Motors', Company_ID: 'c-1024', Event_Date: '2026-12-12', Event_Time: '15:20',
  Status: 'Scheduled', Departments: 'Sales, Service', Comment: '', Calendar_Type: 'activity',
  Session_Type: 'HOD', Schedule_ID: 'sch-5821', Staff_Assigner: 'Anil Mehta',
  Company_Assigners: 'Priya Sharma', Recipient_Name: 'Priya Sharma', Days_Overdue: '2',
  Doer_Name: 'Rahul Verma', Requested_By: 'Rahul Verma', New_Date: '2026-12-20',
  Note: '', Note_Line: '', Departments_Row: '', Comment_Row: '',
  Form_Title: 'Accountability Rating', Form_Type: 'Accountability Rating', Period: '2026-12',
  Month: '2026-12', Form_Link: 'https://app.example.com/f/sample-link', Form_Link_2: '',
  Form_Links: '', HOD_Name: 'Priya Sharma', Employee_Name: 'Rahul Verma', Submitted_On: '19 Dec 2026',
  Total_Ratings: '12', Average_Rating: '4.2', Total_Questions: '6', Response_Table: '', Score_Table: '',
  // Inter-Departmental Feedback
  cycle_month: 'November 2026', department: 'HR', score: '72%', band: 'Amber',
  form_links: '<ul><li><b>HR</b> (from Sales) — <a href="#">Open feedback form</a></li></ul>',
  results_meeting_date: '01 Dec 2026', changes: '<ul><li>Leave queries answered within 24 hours — by <b>15 Jan 2027</b></li></ul>',
  note: 'Thank you for the honest feedback.', raised_by: 'Rahul Verma', about_department: 'Operations',
  suggestion: 'Share a dispatch freeze 3 days ahead', rule: 'monthly for the first two cycles, then quarterly',
  relationships: '<ul><li>HR → Sales (40%)</li></ul>', action_type: 'Strengthen', target_date: '10 Dec 2026',
  status: 'Open', review_cadence: 'fortnightly', review_date: '08 Dec 2026',
};

export const sampleFor = (field) => (field in SAMPLE
  ? SAMPLE[field]
  : String(field || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase()));

/** Replace every {{placeholder}} with a realistic sample, so a template reads as a message. */
export const fillSample = (text) =>
  String(text || '').replace(/\{\{\s*([A-Za-z0-9_]+)\s*\}\}/g, (_, v) => sampleFor(v));

export const looksLikeHtml = (text) => /<\s*(html|body|div|p|table|br|span|a|h\d|strong|b)[\s>/]/i.test(String(text || ''));

export const bareSlug = (slug) => String(slug || '').replace(/_(email|whatsapp)$/, '');

const pad = (n) => String(n).padStart(2, '0');
export const to12h = (h, m) => `${((h + 11) % 12) + 1}:${pad(m)} ${h < 12 ? 'AM' : 'PM'}`;

/* ── Search (used by TemplateSearch and the TPMS screen) ── */
const norm = (v) => String(v || '').toLowerCase();

/** Every word of the query must appear somewhere in the text ("esc crit" finds "Escalation – Critical"). */
export const matchesQuery = (text, query) => {
  const words = norm(query).split(/\s+/).filter(Boolean);
  if (!words.length) return false;
  const hay = norm(text);
  return words.every((w) => hay.includes(w));
};

/**
 * Every trigger, across `modules`, that matches `query` on `channel` — by the event's name, what
 * triggers it, its group, the module, its technical slug, or `subjectFor(module, trigger)` (the
 * subject / Meta template it uses now, so the words of the message itself are searchable too).
 */
export const searchTriggers = ({ modules, channel, query, subjectFor }) => {
  if (!norm(query).trim()) return [];
  const out = [];
  modules.forEach((m) => {
    (m.triggers || [])
      .filter((t) => (t.channels || ['email', 'whatsapp']).includes(channel))
      .forEach((t) => {
        const text = [m.label, m.key, t.label, t.description, t.slug, t.group, subjectFor?.(m, t)].join(' • ');
        if (matchesQuery(text, query)) out.push({ module: m, trigger: t });
      });
  });
  return out;
};

/** Triggers in their registry order, bucketed by `group` (one unnamed bucket when ungrouped). */
export const groupTriggers = (triggers = []) => {
  const out = [];
  triggers.forEach((t) => {
    const name = t.group || '';
    let bucket = out.find((b) => b.name === name);
    if (!bucket) { bucket = { name, items: [] }; out.push(bucket); }
    bucket.items.push(t);
  });
  return out;
};

/* ── What a trigger will actually do on a channel, in plain words ── */
const isOn = (row) => !!row && row.is_active !== false;
const hasBody = (row) => !!String(row?.body || '').trim();

/**
 * The state of one trigger on one channel.
 *
 *   row          the template for the scope being viewed (company or default)
 *   defaultRow   the default (staff) template, when a company is being viewed
 *   emailRow / emailDefaultRow   the same for the email channel — the WhatsApp copy of a
 *                "template_only" module is gated on its email template (see notify_modules)
 *   approved     Set of approved Meta template names, or null when unknown
 *   locked       the viewer is confined to their company and cannot see the default
 *
 * Returns { key, label, tone, hint, row, inherited }.
 */
export const triggerState = ({
  module, trigger, channel, row, defaultRow, emailRow, emailDefaultRow, approved, locked,
}) => {
  const templateOnly = module?.send_rule === 'template_only';
  const effective = row || defaultRow || null;
  const inherited = !row && !!defaultRow;
  const base = { row: row || null, inherited, effective };

  if (!(trigger.channels || ['email', 'whatsapp']).includes(channel)) {
    return { ...base, key: 'unsupported', label: 'Email only', tone: 'muted',
      hint: 'This event only ever sends an email.' };
  }

  // A company-locked viewer cannot see the default email template, so the gate is unknowable
  // for them when their company has no email copy of its own.
  if (channel === 'whatsapp' && templateOnly && !(locked && !emailRow)) {
    const email = emailRow || emailDefaultRow;
    if (!(isOn(email) && hasBody(email))) {
      return { ...base, key: 'waitingEmail', label: 'Waiting for email', tone: 'orange',
        hint: 'WhatsApp for this event only goes out while its Email template is on.' };
    }
  }

  if (!effective) {
    if (trigger.builtin?.[channel]) {
      return { ...base, key: 'builtin', label: 'Standard message', tone: 'indigo',
        hint: 'Sends the built-in message. Create a template to use your own wording.' };
    }
    if (locked) {
      return { ...base, key: 'inheritedUnknown', label: 'Standard message', tone: 'indigo',
        hint: 'Uses the Sparsh default. Create a template to send your own wording.' };
    }
    return { ...base, key: 'notSet', label: 'Not set up', tone: 'orange',
      hint: 'Nothing is sent on this channel until a template is created.' };
  }

  const prefix = inherited ? 'Default · ' : '';
  if (!isOn(effective)) {
    return { ...base, key: 'off', label: `${prefix}Turned off`, tone: 'muted',
      hint: 'Switched off — nothing is sent on this channel.' };
  }

  if (channel === 'email') {
    if (!hasBody(effective)) {
      return { ...base, key: 'empty', label: 'Empty message', tone: 'orange',
        hint: templateOnly ? 'The message is empty, so nothing is sent.' : 'The message is empty — a blank email would go out.' };
    }
    return { ...base, key: 'sending', label: `${prefix}Sending`, tone: 'green',
      hint: inherited ? 'Uses the default template.' : '' };
  }

  if (!effective.meta_template_name) {
    return { ...base, key: 'needsMeta', label: 'Needs Meta template', tone: 'orange',
      hint: 'No approved Meta template is chosen, so WhatsApp will almost never deliver it.' };
  }
  if (approved && !approved.has(effective.meta_template_name)) {
    return { ...base, key: 'notApproved', label: 'Template not approved', tone: 'red',
      hint: `"${effective.meta_template_name}" is not approved by Meta, so it cannot be delivered.` };
  }
  return { ...base, key: 'sending', label: `${prefix}Sending`, tone: 'green',
    hint: inherited ? 'Uses the default template.' : '' };
};
