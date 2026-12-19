import React, { useState } from 'react';
import { Upload, Rocket, Unlock } from 'lucide-react';
import Modal from '../../../components/common/Modal';
import { importTpscEntries } from '../../../services/tpscApi';
import { BTN, BTN_PRIMARY, FIELD, errList, errText, fmt, monthName } from '../tpscKit';
import { Notice } from '../TpscBits';
import { Field } from '../TpscHelp.jsx';

/* Import (preview, then commit), Publish and Reopen dialogs for the Data Entry page. */

export const ImportModal = ({ companyId, labels = {}, onClose, onDone }) => {
  const vLabel = (id) => (id ? labels.verticals?.[id] || id : 'Company');
  const mLabel = (k) => labels.metrics?.[k] || k;
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [errors, setErrors] = useState([]);
  const [busy, setBusy] = useState(false);

  const run = async (dryRun) => {
    setBusy(true); setErrors([]);
    try {
      const { data } = await importTpscEntries(file, dryRun, companyId);
      if (dryRun) setPreview(data);
      else onDone(data);
    } catch (e) {
      const list = errList(e);
      setErrors(list.length ? list : [errText(e, 'The file could not be imported.')]);
      setPreview(null);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal isOpen onClose={onClose} title="Import values from Excel" wide>
      <div className="space-y-4">
        <p className="text-[12px] text-[var(--text-muted)]">
          Use the downloaded template (one row per value). You will see what changes before anything is saved;
          if any row has a problem, nothing is imported.
        </p>
        <Field label="Excel file (.xlsx)" tip="entry.file">
          <input type="file" accept=".xlsx" className="block text-[12.5px]"
            onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); setErrors([]); }} />
        </Field>
        {errors.length > 0 && (
          <Notice tone="error">
            <b>Nothing was imported</b>
            <ul className="mt-1 list-disc pl-4 space-y-0.5 max-h-56 overflow-y-auto">{errors.map((x) => <li key={String(x)}>{String(x)}</li>)}</ul>
          </Notice>
        )}
        {preview && (
          <div className="space-y-2">
            <Notice tone={preview.would_save ? 'info' : 'ok'}>
              {preview.would_save
                ? <><b>{preview.would_save}</b> value{preview.would_save > 1 ? 's' : ''} will change, from {preview.rows} rows.</>
                : 'Everything in the file already matches. Nothing to import.'}
            </Notice>
            {preview.periods.map((p) => (
              <div key={p.period} className="rounded-lg border border-[var(--border)] px-3 py-2 text-[12px]">
                <p className="font-black">{monthName(p.period)} — {p.would_save} change{p.would_save === 1 ? '' : 's'}, {p.unchanged} unchanged</p>
                {p.warnings?.length > 0 && <p className="text-[var(--accent-orange)]">{p.warnings.join(' · ')}</p>}
                <ul className="mt-1 max-h-32 overflow-y-auto text-[11.5px] text-[var(--text-muted)]">
                  {p.changes.slice(0, 50).map((c) => (
                    <li key={`${c.vertical_id}|${c.metric_key}`}>
                      {mLabel(c.metric_key)} · {vLabel(c.vertical_id)}:{c.old.status === 'ok' ? fmt(c.old.value) : (c.old.status || '—')} → {c.new.status === 'ok' ? fmt(c.new.value) : c.new.status}
                    </li>
                  ))}
                  {p.changes.length > 50 && <li>… and {p.changes.length - 50} more</li>}
                </ul>
              </div>
            ))}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className={BTN} onClick={onClose}>Cancel</button>
          {!preview && <button type="button" className={BTN_PRIMARY} disabled={!file || busy} onClick={() => run(true)}><Upload size={14} /> {busy ? 'Checking…' : 'Preview'}</button>}
          {preview && preview.would_save > 0 && (
            <button type="button" className={BTN_PRIMARY} disabled={busy} onClick={() => run(false)}>
              {busy ? 'Importing…' : `Import ${preview.would_save} value${preview.would_save > 1 ? 's' : ''}`}
            </button>
          )}
        </div>
      </div>
    </Modal>
  );
};

export const PublishModal = ({ period, missing, onClose, onConfirm, busy }) => {
  const [ack, setAck] = useState(false);
  const [reason, setReason] = useState('');
  const incomplete = missing.length > 0;
  return (
    <Modal isOpen onClose={onClose} title={`Publish ${monthName(period)}`}>
      <div className="space-y-4">
        <p className="text-[12.5px] text-[var(--text-main)]">
          Module values are refreshed first, then the month&apos;s numbers are <b>frozen</b> and the month is locked.
          It can be reopened later with a reason; every publish is kept as a revision.
        </p>
        {incomplete && (
          <Notice tone="warn">
            <b>{missing.length} required value{missing.length > 1 ? 's are' : ' is'} still empty</b>
            <ul className="mt-1 list-disc pl-4 max-h-40 overflow-y-auto">{missing.map((m) => <li key={`${m.metric}|${m.vertical}`}>{m.metric} — {m.vertical}</li>)}</ul>
            <label className="mt-2 flex items-center gap-2 font-bold">
              <input type="checkbox" className="accent-[var(--accent-indigo)]" checked={ack} onChange={(e) => setAck(e.target.checked)} />
              Publish anyway
            </label>
            {ack && (
              <Field label="Reason (recorded)" tip="entry.publishReason" className="mt-2">
                <input className={`${FIELD} w-full`} placeholder="Why publish incomplete?" maxLength={500}
                  value={reason} onChange={(e) => setReason(e.target.value)} />
              </Field>
            )}
          </Notice>
        )}
        <div className="flex justify-end gap-2">
          <button type="button" className={BTN} onClick={onClose}>Cancel</button>
          <button type="button" className={BTN_PRIMARY} disabled={busy || (incomplete && (!ack || !reason.trim()))}
            onClick={() => onConfirm({ allow_incomplete: incomplete, reason: reason.trim() || null })}>
            <Rocket size={14} /> {busy ? 'Publishing…' : 'Publish'}
          </button>
        </div>
      </div>
    </Modal>
  );
};

export const ReopenModal = ({ period, onClose, onConfirm, busy }) => {
  const [reason, setReason] = useState('');
  return (
    <Modal isOpen onClose={onClose} title={`Reopen ${monthName(period)}`}>
      <div className="space-y-4">
        <p className="text-[12.5px]">The month becomes editable again and the scorecard shows it as provisional until it is published again. The published revision is kept.</p>
        <Field label="Reason (recorded)" tip="entry.reopenReason">
          <input className={`${FIELD} w-full`} maxLength={500} value={reason} placeholder="e.g. IT DRM score corrected"
            onChange={(e) => setReason(e.target.value)} />
        </Field>
        <div className="flex justify-end gap-2">
          <button type="button" className={BTN} onClick={onClose}>Cancel</button>
          <button type="button" className={BTN_PRIMARY} disabled={busy || reason.trim().length < 5} onClick={() => onConfirm(reason.trim())}>
            <Unlock size={14} /> {busy ? 'Reopening…' : 'Reopen'}
          </button>
        </div>
      </div>
    </Modal>
  );
};
