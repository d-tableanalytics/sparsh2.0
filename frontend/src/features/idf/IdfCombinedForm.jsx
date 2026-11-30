import React, { useMemo, useState } from 'react';
import { ClipboardCheck, MessageSquare, Lock, Send, AlertTriangle, Lightbulb } from 'lucide-react';
import { Section, TableShell, Th, Td } from '../tpms/common/dashboardKit';
import { useNotification } from '../../context/NotificationContext';
import { submitIdfFeedbackMany } from '../../services/idfApi';
import { FIELD } from './idfKit';

/* ─────────────────────────────────────────────────────────────
   Inter-Departmental Feedback ▸ the COMBINED form — one form for every department an HOD rates,
   laid out like the TPMS accountability form: one section per question with a row per
   department (rating 1–5 or N/A, and a comment where the rating needs one), then Strength and
   Improvement per department, and ONE Submit. Departments already submitted show locked.
   ───────────────────────────────────────────────────────────── */

const NA = 'na';
const key = (f) => `${f.giver_dept_id}|${f.receiver_dept_id}`;

const ScaleRadio = ({ value, onChange, name, labels }) => (
  <div className="flex items-center justify-center gap-3 sm:gap-4">
    {[1, 2, 3, 4, 5].map((n) => (
      <label key={n} title={labels?.[n] || ''} className="flex flex-col items-center gap-1 cursor-pointer select-none">
        <span className="text-[11px] font-bold text-[var(--text-muted)] tabular-nums">{n}</span>
        <input type="radio" name={name} checked={value === n} onChange={() => onChange(n)} className="accent-[var(--accent-indigo)] h-4 w-4" />
      </label>
    ))}
    <label title="Not applicable this cycle" className="flex flex-col items-center gap-1 cursor-pointer select-none">
      <span className="text-[11px] font-bold text-[var(--text-muted)]">N/A</span>
      <input type="radio" name={name} checked={value === NA} onChange={() => onChange(NA)} className="accent-[var(--text-muted)] h-4 w-4" />
    </label>
  </div>
);

const IdfCombinedForm = ({ data, onSubmitted }) => {
  const { showSuccess, showError } = useNotification();
  const params = data.parameters || [];
  const labels = data.rating_labels || {};
  const needComment = useMemo(() => new Set(data.comment_required_for || [1, 2, 5]), [data.comment_required_for]);
  const forms = data.forms || [];
  const open = forms.filter((f) => f.status !== 'Completed');
  const [ratings, setRatings] = useState({});      // { "g|r": { code: 1..5 | 'na' } }
  const [comments, setComments] = useState({});    // { "g|r": { code: text } }
  const [texts, setTexts] = useState({});          // { "g|r": { strength, improvement } }
  const [busy, setBusy] = useState(false);

  const setRating = (f, code, v) => setRatings((r) => ({ ...r, [key(f)]: { ...(r[key(f)] || {}), [code]: v } }));
  const setComment = (f, code, v) => setComments((c) => ({ ...c, [key(f)]: { ...(c[key(f)] || {}), [code]: v } }));
  const setText = (f, k, v) => setTexts((t) => ({ ...t, [key(f)]: { ...(t[key(f)] || {}), [k]: v } }));

  // What is still missing, per department — the Submit button stays off until this is empty.
  const missing = [];
  let answered = 0; let total = 0;
  open.forEach((f) => {
    const r = ratings[key(f)] || {};
    const c = comments[key(f)] || {};
    const t = texts[key(f)] || {};
    params.forEach((p) => {
      total += 1;
      const v = r[p.code];
      if (v === undefined) missing.push(`${f.receiver_name}: ${p.name}`);
      else {
        answered += 1;
        if (v !== NA && needComment.has(v) && !(c[p.code] || '').trim()) missing.push(`${f.receiver_name}: comment on ${p.name}`);
      }
    });
    if (params.every((p) => r[p.code] === NA)) missing.push(`${f.receiver_name}: rate at least one question`);
    if (!(t.strength || '').trim()) missing.push(`${f.receiver_name}: Strength`);
    if (!(t.improvement || '').trim()) missing.push(`${f.receiver_name}: Improvement`);
  });

  const submit = async () => {
    setBusy(true);
    try {
      const payload = open.map((f) => {
        const r = ratings[key(f)] || {};
        return {
          giver_dept_id: f.giver_dept_id, receiver_dept_id: f.receiver_dept_id,
          ratings: Object.fromEntries(params.map((p) => [p.code, r[p.code] === NA ? null : r[p.code]])),
          comments: Object.fromEntries(Object.entries(comments[key(f)] || {}).filter(([, v]) => (v || '').trim())),
          strength: (texts[key(f)]?.strength || '').trim(), improvement: (texts[key(f)]?.improvement || '').trim(),
        };
      });
      const { data: res } = await submitIdfFeedbackMany({ forms: payload });
      showSuccess(`Feedback for ${res.submitted} department${res.submitted === 1 ? '' : 's'} submitted — thank you.`);
      onSubmitted?.();
    } catch (e) {
      showError(e?.response?.data?.detail || 'Could not submit the feedback.');
    } finally {
      setBusy(false);
    }
  };

  const doneRow = () => (
    <span className="inline-flex items-center gap-1 text-[11.5px] font-bold text-[var(--accent-green)]"><Lock size={12} /> Submitted</span>
  );

  return (
    <div className="space-y-4">
      <div className="flex items-start gap-2.5 rounded-xl border border-[var(--border)] bg-[var(--accent-indigo-bg)] px-3.5 py-2.5 text-[12px] text-[var(--text-main)]">
        <Lightbulb size={15} className="mt-0.5 shrink-0 text-[var(--accent-indigo)]" />
        <span>
          <b>Good feedback:</b> rate the process, not the person. Be specific — describe the situation and its effect, and
          suggest one change. A {[...needComment].sort().join(', ')} needs a one-line reason. Scale:{' '}
          {Object.entries(labels).map(([n, l]) => `${n} ${l}`).join(' · ')} · N/A = not applicable.
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-4 py-3">
        <span className="text-[13px] font-black text-[var(--text-main)]">
          {forms.length} department{forms.length === 1 ? '' : 's'} to rate
        </span>
        <span className="text-[12px] text-[var(--text-muted)]">{answered} / {total} answers</span>
        {forms.length > open.length && (
          <span className="inline-flex items-center gap-1 text-[12px] font-semibold text-[var(--accent-green)]">
            <Lock size={12} /> {forms.length - open.length} already submitted
          </span>
        )}
      </div>

      {/* One section per question — a row per department (TPMS accountability layout). */}
      {params.map((p, i) => (
        <Section key={p.code} title={`${i + 1}. ${p.name}`}
          subtitle={p.question.replace(/\b(the department|Department)\b/, 'each department')} icon={ClipboardCheck}>
          <TableShell minWidth={640}>
            <thead>
              <tr className="border-b border-[var(--border)]">
                <Th>Department</Th>
                <Th align="center">Rating</Th>
                <Th>Comment</Th>
              </tr>
            </thead>
            <tbody>
              {forms.map((f) => {
                const locked = f.status === 'Completed';
                const v = ratings[key(f)]?.[p.code];
                const required = v !== undefined && v !== NA && needComment.has(v);
                return (
                  <tr key={key(f)} className="border-b border-[var(--border)] last:border-0 hover:bg-[var(--table-hover)]">
                    <Td>
                      <div className="font-semibold text-[13px]">{f.receiver_name}</div>
                      {data.giver_names?.length > 1 && <div className="text-[11px] text-[var(--text-muted)]">from {f.giver_name}</div>}
                    </Td>
                    <Td align="center">
                      {locked ? doneRow() : <ScaleRadio name={`${p.code}-${key(f)}`} value={v} labels={labels} onChange={(n) => setRating(f, p.code, n)} />}
                    </Td>
                    <Td>
                      {!locked && (
                        <input className={`${FIELD} w-full ${required && !(comments[key(f)]?.[p.code] || '').trim() ? 'border-[var(--accent-red)]' : ''}`}
                          placeholder={required ? `Required for a ${v}` : 'Optional'} maxLength={1000}
                          value={comments[key(f)]?.[p.code] || ''} onChange={(e) => setComment(f, p.code, e.target.value)} />
                      )}
                    </Td>
                  </tr>
                );
              })}
            </tbody>
          </TableShell>
        </Section>
      ))}

      <Section title={`${params.length + 1}. Strength & Improvement`} subtitle="For every department: one thing it does well, one thing it should improve." icon={MessageSquare}>
        <TableShell minWidth={640}>
          <thead>
            <tr className="border-b border-[var(--border)]">
              <Th>Department</Th><Th>Strength — does well</Th><Th>Improvement — should improve</Th>
            </tr>
          </thead>
          <tbody>
            {forms.map((f) => {
              const locked = f.status === 'Completed';
              return (
                <tr key={key(f)} className="border-b border-[var(--border)] last:border-0 align-top">
                  <Td><div className="font-semibold text-[13px]">{f.receiver_name}</div></Td>
                  {locked ? (
                    <><Td>{doneRow()}</Td><Td /></>
                  ) : (
                    <>
                      <Td><textarea rows={2} className={`${FIELD} w-full`} maxLength={1000} placeholder="One thing they do well"
                        value={texts[key(f)]?.strength || ''} onChange={(e) => setText(f, 'strength', e.target.value)} /></Td>
                      <Td><textarea rows={2} className={`${FIELD} w-full`} maxLength={1000} placeholder="One thing they should improve"
                        value={texts[key(f)]?.improvement || ''} onChange={(e) => setText(f, 'improvement', e.target.value)} /></Td>
                    </>
                  )}
                </tr>
              );
            })}
          </tbody>
        </TableShell>
      </Section>

      {open.length > 0 && (
        <div className="sticky bottom-3 flex flex-wrap items-center gap-3 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] px-4 py-3 shadow-lg">
          {missing.length ? (
            <span className="flex-1 min-w-[200px] inline-flex items-start gap-1.5 text-[12px] text-[var(--accent-orange)]">
              <AlertTriangle size={13} className="mt-0.5 shrink-0" />
              <span>Still to fill: {missing.slice(0, 4).join(' · ')}{missing.length > 4 ? ` · +${missing.length - 4} more` : ''}</span>
            </span>
          ) : (
            <span className="flex-1 text-[12px] font-semibold text-[var(--accent-green)]">Everything is filled — ready to submit.</span>
          )}
          <button type="button" onClick={submit} disabled={busy || missing.length > 0}
            className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-lg bg-[var(--accent-indigo)] text-white text-[12.5px] font-black disabled:opacity-50">
            <Send size={14} /> {busy ? 'Submitting…' : `Submit feedback for ${open.length} department${open.length === 1 ? '' : 's'}`}
          </button>
        </div>
      )}
    </div>
  );
};

export default IdfCombinedForm;
