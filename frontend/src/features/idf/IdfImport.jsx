import React, { useState } from 'react';
import { createPortal } from 'react-dom';
import { Upload, X, FileSpreadsheet, AlertTriangle, CheckCircle2, Info } from 'lucide-react';
import { useNotification } from '../../context/NotificationContext';
import { importIdfReport } from '../../services/idfApi';
import { FIELD, monthLabel } from './idfKit';

/* ─────────────────────────────────────────────────────────────
   Inter-Departmental Feedback ▸ Dashboard ▸ Import — load a compiled feedback report (the
   client's Compiled Excel layout, which is also what Download ▸ Excel gives) as one month's
   results. Choose the file and the month it is for → Preview → Import. It becomes a Completed
   cycle marked "(imported)" with its scores, bands and action plans. A month collected online
   is never overwritten; department names must match the department list. No email is sent.
   ───────────────────────────────────────────────────────────── */

const lastMonth = () => {
  const d = new Date();
  d.setDate(1); d.setMonth(d.getMonth() - 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
};

const IdfImportDialog = ({ companyId, onClose, onDone }) => {
  const { showSuccess } = useNotification();
  const [file, setFile] = useState(null);
  const [period, setPeriod] = useState(lastMonth);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');
  const [skipUnknown, setSkipUnknown] = useState(false);   // import without departments not in the list

  const reset = () => { setPreview(null); setError(''); setSkipUnknown(false); };
  const run = async (apply, skip = skipUnknown) => {
    if (!file) { setError('Choose the report file.'); return; }
    if (!/^\d{4}-\d{2}$/.test(period)) { setError('Choose the month this report is for.'); return; }
    setBusy(apply ? 'import' : 'preview'); setError('');
    try {
      const { data } = await importIdfReport(file, period, apply, companyId, skip);
      if (apply) {
        showSuccess(`${monthLabel(period)} feedback imported — ${data.ratings_imported} rating${data.ratings_imported === 1 ? '' : 's'}, ${data.actions_generated} action plan${data.actions_generated === 1 ? '' : 's'}.`);
        onDone(data.cycle_id);
      } else {
        setPreview(data);
      }
    } catch (e) {
      setPreview(null);
      setError(e?.response?.data?.detail || 'Could not read the report.');
    } finally {
      setBusy('');
    }
  };

  const blocked = !!preview?.unknown_departments?.length && !preview?.skipping_unknown;
  // Ticking / unticking re-reads the file so the counts show what will really be imported.
  const toggleSkip = (on) => { setSkipUnknown(on); run(false, on); };
  return createPortal(
    <div className="fixed inset-0 z-[300] bg-black/40 flex items-center justify-center p-4" onClick={onClose}>
      <div onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true"
        className="w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-2xl bg-[var(--bg-card)] shadow-2xl">
        <div className="flex items-start gap-3 px-5 py-4 border-b border-[var(--border)]">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[var(--accent-indigo-bg)] text-[var(--accent-indigo)]"><Upload size={17} /></span>
          <div className="flex-1 min-w-0">
            <h3 className="text-[15px] font-black text-[var(--text-main)]">Import a feedback report</h3>
            <p className="text-[11.5px] text-[var(--text-muted)]">The compiled feedback Excel — one "FEEDBACK FOR" sheet per department, a column per rating department.</p>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="p-1 rounded-lg text-[var(--text-muted)] hover:bg-[var(--input-bg)]"><X size={17} /></button>
        </div>

        <div className="px-5 py-4 space-y-3">
          <label className="block">
            <span className="block text-[11px] font-black uppercase tracking-wide text-[var(--text-muted)] mb-1">Report file (.xls / .xlsx)</span>
            <input type="file" accept=".xls,.xlsx,.xlsm" className={`${FIELD} w-full`}
              onChange={(e) => { setFile(e.target.files?.[0] || null); reset(); }} />
          </label>
          <label className="block">
            <span className="block text-[11px] font-black uppercase tracking-wide text-[var(--text-muted)] mb-1">This report is for the month</span>
            <input type="month" className={`${FIELD} w-full sm:w-56`} value={period} max={new Date().toISOString().slice(0, 7)}
              onChange={(e) => { setPeriod(e.target.value); reset(); }} />
          </label>

          {error && (
            <p className="flex items-start gap-1.5 rounded-lg bg-[var(--accent-red-bg)] px-3 py-2 text-[12px] font-semibold text-[var(--accent-red)]">
              <AlertTriangle size={14} className="mt-0.5 shrink-0" /> {error}
            </p>
          )}

          {preview && (
            <div className="rounded-xl border border-[var(--border)] p-3 space-y-2">
              <p className="flex items-center gap-1.5 text-[12.5px] font-black text-[var(--text-main)]">
                <FileSpreadsheet size={14} className="text-[var(--accent-indigo)]" />
                {monthLabel(preview.period)}: {preview.departments_rated} department{preview.departments_rated === 1 ? '' : 's'} rated, {preview.ratings_found} rater column{preview.ratings_found === 1 ? '' : 's'}
              </p>
              <ul className="text-[12px] text-[var(--text-main)] space-y-0.5 max-h-40 overflow-y-auto">
                {preview.sheets.map((s) => (
                  <li key={s.department}><b>{s.department}</b> <span className="text-[var(--text-muted)]">← rated by {s.raters.join(', ') || '—'}</span></li>
                ))}
              </ul>
              {!!preview.not_rated?.length && (
                <p className="text-[12px] text-[var(--text-muted)]">
                  No ratings (skipped): <b className="text-[var(--text-main)]">{preview.not_rated.join(', ')}</b>
                </p>
              )}
              {!!preview.unknown_departments?.length && (
                <div className={`rounded-lg px-3 py-2 text-[12px] font-semibold ${blocked ? 'bg-[var(--accent-red-bg)] text-[var(--accent-red)]' : 'bg-[var(--accent-yellow-bg)] text-[var(--accent-orange)]'}`}>
                  <p className="flex items-start gap-1.5">
                    <AlertTriangle size={14} className="mt-0.5 shrink-0" />
                    <span>
                      Not in the department list: <b>{preview.unknown_departments.join(', ')}</b>.{' '}
                      {blocked ? 'Correct the names in the file (or add the department in HRMS) and preview again — or import without them.'
                        : 'These are left out — their sheets and rating columns are not imported.'}
                    </span>
                  </p>
                  <label className="mt-1.5 flex items-center gap-2 cursor-pointer text-[var(--text-main)]">
                    <input type="checkbox" className="h-4 w-4 accent-[var(--accent-indigo)]" checked={skipUnknown} disabled={!!busy}
                      onChange={(e) => toggleSkip(e.target.checked)} />
                    Import without them
                  </label>
                </div>
              )}
              {blocked ? null : (
                <p className="flex items-start gap-1.5 text-[12px] font-semibold text-[var(--accent-green)]">
                  <CheckCircle2 size={14} className="mt-0.5 shrink-0" />
                  {preview.skipping_unknown ? 'Every other department matches — ready to import.' : 'Every department matches — ready to import.'}
                </p>
              )}
              {preview.replaces_existing && (
                <p className="flex items-start gap-1.5 text-[12px] font-semibold text-[var(--accent-orange)]">
                  <Info size={14} className="mt-0.5 shrink-0" /> {monthLabel(preview.period)} was imported before — this import replaces it.
                </p>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 px-5 py-3 border-t border-[var(--border)]">
          <button type="button" onClick={onClose}
            className="px-4 py-2 rounded-lg border border-[var(--border)] text-[12.5px] font-bold text-[var(--text-muted)] hover:bg-[var(--input-bg)]">Cancel</button>
          {!preview || blocked ? (
            <button type="button" onClick={() => run(false)} disabled={!!busy || !file}
              className="px-4 py-2 rounded-lg bg-[var(--accent-indigo)] text-white text-[12.5px] font-black disabled:opacity-50">
              {busy === 'preview' ? 'Reading…' : 'Preview'}
            </button>
          ) : (
            <button type="button" onClick={() => run(true)} disabled={!!busy}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[var(--accent-indigo)] text-white text-[12.5px] font-black disabled:opacity-50">
              <Upload size={14} /> {busy === 'import' ? 'Importing…' : `Import as ${monthLabel(preview.period)}`}
            </button>
          )}
        </div>
      </div>
    </div>, document.body);
};

export default IdfImportDialog;
