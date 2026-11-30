import React, { useState } from 'react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { Clock, Building2, MessageSquareText, Video, Eye, ArrowUpRight, X, Users2 } from 'lucide-react';
import ResultsMeetingCard from './IdfMeeting';
import ActionMeetingPanel from './IdfActionMeeting';

/* ─────────────────────────────────────────────────────────────
   Inter-Departmental Feedback ▸ an item on the TPMS Calendar (backend services/idf_calendar.py):
   the feedback-form activity of an HOD, the results meeting, or an action-plan meeting.
   Read-only here — the feedback activity completes itself when the form is submitted, and a
   meeting is replied to / rescheduled inside View. No Mark Done, Reschedule, Edit or Delete.
   ───────────────────────────────────────────────────────────── */

const LABEL = {
  idf_feedback: 'Feedback activity',
  idf_results_meeting: 'Feedback results meeting',
  idf_action_meeting: 'Action plan meeting',
};
const TONE = {
  Completed: ['var(--accent-green)', 'var(--accent-green-bg)'],
  Overdue: ['var(--accent-red)', 'var(--accent-red-bg)'],
  Cancelled: ['var(--text-muted)', 'var(--input-bg)'],
  Pending: ['var(--accent-orange)', 'var(--accent-yellow-bg)'],
  Scheduled: ['var(--accent-indigo)', 'var(--accent-indigo-bg)'],
};
const REPLY = { attending: 'Attending', declined: "Can't attend" };

const dueLabel = (ymd) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(ymd || '')) return '—';
  const [y, m, d] = ymd.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' });
};

const MeetingDialog = ({ e, user, onClose }) => {
  const navigate = useNavigate();
  const isAction = e.kind === 'idf_action_meeting';
  const showDashboard = (user?.governance_role || '').trim().toUpperCase() === 'MD' || ['superadmin', 'admin'].includes(user?.role);
  return createPortal(
    <div className="fixed inset-0 z-[300] bg-black/40 flex items-center justify-center p-4" onClick={onClose}>
      <div onClick={(ev) => ev.stopPropagation()} role="dialog" aria-modal="true"
        className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-2xl bg-[var(--bg-card)] shadow-2xl">
        <div className="flex items-start gap-3 px-5 py-4 border-b border-[var(--border)]">
          <div className="flex-1 min-w-0">
            <p className="text-[10px] font-black uppercase tracking-widest text-[var(--accent-indigo)]">{LABEL[e.kind]}</p>
            <h3 className="text-[15px] font-black text-[var(--text-main)] leading-tight">{e.title}</h3>
          </div>
          <button type="button" onClick={onClose} aria-label="Close"
            className="p-1 rounded-lg text-[var(--text-muted)] hover:bg-[var(--input-bg)]"><X size={17} /></button>
        </div>
        <div className="px-5 py-4 space-y-3">
          {isAction ? (
            <>
              {e.description && <p className="text-[12px] text-[var(--text-muted)] leading-relaxed">{e.description}</p>}
              {e.idf_action_id && <ActionMeetingPanel inCalendar actionId={e.idf_action_id} companyId={e.company_id} />}
            </>
          ) : (
            <>
              <p className="text-[12px] text-[var(--text-muted)] leading-relaxed">
                The MD and all HODs review the Inter-Departmental Feedback results together. The MD opens with
                "no retaliation"; the Red / Amber / Green bands decide the next steps; within 15 days each HOD
                tells their raters "you said, we did".
              </p>
              {e.idf_cycle_id && <ResultsMeetingCard compact cycleId={e.idf_cycle_id} companyId={e.company_id} />}
            </>
          )}
          {showDashboard && (
            <button type="button" onClick={() => navigate('/idf/dashboard')}
              className="inline-flex items-center gap-1 text-[12px] font-bold text-[var(--accent-indigo)] hover:underline">
              View the results on the Dashboard <ArrowUpRight size={12} />
            </button>
          )}
        </div>
      </div>
    </div>, document.body);
};

const IdfCalendarCard = ({ e, user }) => {
  const navigate = useNavigate();
  const [view, setView] = useState(false);
  const isFeedback = e.kind === 'idf_feedback';
  const [c, bg] = TONE[e.status] || TONE.Scheduled;
  const open = ['Scheduled', 'Pending', 'Overdue'].includes(e.status);
  return (
    <div className="rounded-xl border border-[var(--border)] p-3 mb-2.5" style={{ borderLeft: `4px solid ${c}` }}>
      <div className="flex items-start justify-between gap-2 mb-1.5">
        <div className="min-w-0">
          <p className="inline-flex items-center gap-1 text-[10px] font-black uppercase tracking-wide text-[var(--text-muted)]">
            <MessageSquareText size={11} /> {LABEL[e.kind]}
          </p>
          <h4 className="text-[13.5px] font-black text-[var(--text-main)] leading-tight">{e.title}</h4>
        </div>
        <span className="inline-flex items-center text-[10px] font-bold px-2 py-0.5 rounded-full border whitespace-nowrap"
          style={{ color: c, background: bg, borderColor: c }}>{e.status}</span>
      </div>
      {isFeedback && e.description && <p className="text-[11.5px] text-[var(--text-muted)] leading-snug mb-1">{e.description}</p>}
      <div className="text-[11.5px] text-[var(--text-muted)] font-semibold space-y-0.5">
        <div className="flex items-center gap-1.5">
          <Clock size={11} /> {isFeedback ? <>Submit by <b className="text-[var(--text-main)]">{dueLabel(e.date)}</b></> : `${e.time} IST`}
        </div>
        {e.company && <div className="flex items-center gap-1.5"><Building2 size={11} /> {e.company}</div>}
        {!isFeedback && !!e.invited_count && (
          <div className="flex items-center gap-1.5"><Users2 size={11} /> {e.invited_count} invited{e.location ? ` · ${e.location}` : ''}</div>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-2 mt-3">
        {isFeedback && open && e.is_doer && (
          <button type="button" onClick={() => navigate('/idf/forms')}
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[var(--accent-indigo)] text-white text-[11.5px] font-black hover:opacity-90">
            Open feedback form <ArrowUpRight size={12} />
          </button>
        )}
        {isFeedback && (
          <span className="text-[11px] font-semibold text-[var(--text-muted)]">Completes automatically when the form is submitted.</span>
        )}
        {!isFeedback && e.meeting_link && e.status !== 'Completed' && (
          <a href={e.meeting_link} target="_blank" rel="noopener noreferrer"
            className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-[var(--accent-indigo)] text-white text-[11.5px] font-black hover:opacity-90">
            <Video size={12} /> Join
          </a>
        )}
        {!isFeedback && e.is_doer && (
          <span className="text-[11px] font-bold text-[var(--text-muted)]">{REPLY[e.my_rsvp] || 'Reply pending'}</span>
        )}
        {!isFeedback && (
          <button type="button" onClick={() => setView(true)}
            className="ml-auto inline-flex items-center gap-1 px-3 py-1.5 rounded-lg border border-[var(--border)] text-[var(--accent-indigo)] text-[11.5px] font-black hover:bg-[var(--accent-indigo-bg)]">
            <Eye size={12} /> View
          </button>
        )}
      </div>
      {view && <MeetingDialog e={e} user={user} onClose={() => setView(false)} />}
    </div>
  );
};

export default IdfCalendarCard;
