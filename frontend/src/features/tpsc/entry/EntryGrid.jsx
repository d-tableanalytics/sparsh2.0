import React, { useState } from 'react';
import { MessageSquare, Zap, Lock } from 'lucide-react';
import Modal from '../../../components/common/Modal';
import { BTN, BTN_PRIMARY, CARD, FIELD, TD, TH, dateTime, fmt } from '../tpscKit';
import { Chip } from '../TpscBits';
import { Field, InfoTip } from '../TpscHelp.jsx';
import { cellKey, reasonText } from './entryKit';

/* The entry grid: metrics × verticals, plus company-wide metrics as one column. Quick numeric
   entry inline for manual metrics; the note button opens a dialog to set NA, write a note, or
   override a module value (with a reason) / hand it back to the module. */

const CellDialog = ({ metric, cell, onClose, onApply }) => {
  const auto = metric.source !== 'manual';
  const [status, setStatus] = useState(cell.status === 'na' ? 'na' : 'ok');
  const [value, setValue] = useState(cell.value ?? '');
  const [note, setNote] = useState(cell.note || '');
  const d = cell.auto_detail || {};
  return (
    <Modal isOpen onClose={onClose} title={metric.label}>
      <div className="space-y-4">
        {auto && (
          <div className="rounded-lg bg-[var(--input-bg)] px-3 py-2 text-[12px] space-y-0.5">
            <p><b>From the module:</b> {cell.auto_status === 'ok' ? fmt(cell.auto_value) : reasonText(d.reason) || '—'}</p>
            {d.coverage !== undefined && d.coverage !== null && <p>Coverage: {d.rated} of {d.members} people rated ({d.coverage}%)</p>}
            {d.leaders !== undefined && <p>Leaders scored: {d.leaders}{d.cycle ? ` · cycle ${d.cycle}` : ''}</p>}
            {cell.synced_at && <p className="text-[var(--text-muted)]">Synced {dateTime(cell.synced_at)}</p>}
          </div>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <label className="inline-flex items-center gap-1.5 text-[12.5px] font-bold">
            <input type="radio" className="accent-[var(--accent-indigo)]" checked={status === 'ok'} onChange={() => setStatus('ok')} /> A value
          </label>
          <label className="inline-flex items-center gap-1.5 text-[12.5px] font-bold">
            <input type="radio" className="accent-[var(--accent-indigo)]" checked={status === 'na'} onChange={() => setStatus('na')} /> NA — no score this month
          </label>
          <InfoTip id="entry.valueOrNa" label="A value or NA" />
        </div>
        {status === 'ok' && (
          <Field label={metric.value_type === 'points' ? `Points (of ${metric.max})` : 'Percentage'} tip="entry.value">
            <input type="number" step="any" min={0} className={`${FIELD} w-full`} value={value} onChange={(e) => setValue(e.target.value)} />
          </Field>
        )}
        <Field label={auto ? 'Reason for overriding the module value (required)' : 'Note (optional)'}
          tip={auto ? 'entry.overrideReason' : 'entry.note'}>
          <textarea rows={2} maxLength={500} className={`${FIELD} w-full`} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        {cell.updated_by_name && <p className="text-[11px] text-[var(--text-muted)]">Last change: {cell.updated_by_name}, {dateTime(cell.updated_at)}</p>}
        <div className="flex flex-wrap justify-end gap-2">
          {auto && cell.origin === 'override' && (
            <button type="button" className={BTN} onClick={() => onApply({ status: 'pending', value: null, note: null })}>
              <Zap size={13} /> Use the module value
            </button>
          )}
          <button type="button" className={BTN} onClick={onClose}>Cancel</button>
          <button type="button" className={BTN_PRIMARY}
            disabled={(status === 'ok' && value === '') || (auto && !note.trim())}
            onClick={() => onApply({ status, value: status === 'ok' ? Number(value) : null, note: note.trim() || null })}>
            Apply
          </button>
        </div>
      </div>
    </Modal>
  );
};

const Cell = ({ metric, cell, onChange, onOpen, locked }) => {
  const editable = metric.editable && !locked;
  const auto = metric.source !== 'manual';
  const over = cell.value !== null && cell.value !== undefined && Number(cell.value) > Number(metric.max);
  const tone = cell.status === 'na' ? 'var(--text-muted)'
    : cell.origin === 'override' ? 'var(--accent-orange)'
      : cell.origin === 'auto' ? 'var(--accent-green)' : 'var(--text-main)';
  const title = [
    cell.status === 'pending' && auto ? reasonText(cell.auto_detail?.reason) : '',
    cell.origin === 'override' ? `Override (module: ${cell.auto_status === 'ok' ? fmt(cell.auto_value) : '—'})` : '',
    cell.note ? `Note: ${cell.note}` : '',
  ].filter(Boolean).join(' · ');

  return (
    <div className="flex items-center gap-1" title={title}>
      {cell.status === 'na' ? (
        <span className="inline-flex w-20 justify-center rounded-md bg-[var(--input-bg)] py-1 text-[11.5px] font-black text-[var(--text-muted)]">NA</span>
      ) : editable && !auto ? (
        <input type="number" step="any" min={0} aria-label={metric.label}
          className={`${FIELD} w-20 py-1 text-right tabular-nums ${over ? 'border-[var(--accent-orange)]' : ''}`}
          value={cell.value ?? ''} placeholder="—"
          onChange={(e) => onChange({ value: e.target.value === '' ? null : Number(e.target.value), status: e.target.value === '' ? 'pending' : 'ok' })} />
      ) : (
        <span className="inline-flex w-20 justify-end rounded-md px-2 py-1 text-[12.5px] font-bold tabular-nums" style={{ color: tone }}>
          {cell.status === 'ok' ? fmt(cell.value) : '—'}
        </span>
      )}
      {editable && (
        <button type="button" aria-label={`More for ${metric.label}`} onClick={onOpen}
          className={`p-1 rounded ${cell.note ? 'text-[var(--accent-indigo)]' : 'text-[var(--text-muted)]'} hover:bg-[var(--input-bg)]`}>
          <MessageSquare size={12} />
        </button>
      )}
    </div>
  );
};

const EntryGrid = ({ grid, cells, onChange, locked }) => {
  const [open, setOpen] = useState(null); // {metric, vid}
  const verticals = grid.verticals || [];
  const vMetrics = (grid.metrics || []).filter((m) => m.scope !== 'company');
  const cMetrics = (grid.metrics || []).filter((m) => m.scope === 'company');
  const get = (vid, mk) => cells[cellKey(vid, mk)];
  const applies = (m, vid) => !!get(vid, m.key);

  const legend = (
    <div className="flex flex-wrap gap-3 px-4 py-2 text-[11px] text-[var(--text-muted)] border-t border-[var(--border)]">
      <span><span className="font-black text-[var(--accent-green)]">green</span> from a module</span>
      <span><span className="font-black text-[var(--accent-orange)]">orange</span> override of a module value</span>
      <span><b>—</b> not entered</span><span><b>NA</b> no score this month</span>
      {locked && <span className="inline-flex items-center gap-1"><Lock size={11} /> published: read-only</span>}
    </div>
  );

  const row = (m, targets) => (
    <tr key={m.key} className="border-b border-[var(--border)] last:border-0">
      <td className={`${TD} sticky left-0 bg-[var(--bg-card)] min-w-[240px]`}>
        <div className="font-bold">{m.label}</div>
        <div className="mt-0.5 flex flex-wrap gap-1">
          {m.value_type === 'points' && <Chip>of {m.max}</Chip>}
          {m.source !== 'manual' && <Chip tone="green">Auto</Chip>}
          {m.required && <Chip tone="orange">Required</Chip>}
          {!m.editable && !locked && <Chip>view only</Chip>}
        </div>
      </td>
      {targets.map((vid) => (
        <td key={vid || 'c'} className={`${TD} text-center`}>
          {applies(m, vid)
            ? <Cell metric={m} cell={get(vid, m.key)} locked={locked}
              onChange={(patch) => onChange(vid, m.key, patch)} onOpen={() => setOpen({ metric: m, vid })} />
            : <span className="text-[var(--text-muted)]">·</span>}
        </td>
      ))}
    </tr>
  );

  return (
    <div className="space-y-4">
      {vMetrics.length > 0 && (
        <div className={`${CARD} overflow-hidden`}>
          <div className="overflow-x-auto">
            <table className="w-full" style={{ minWidth: 300 + verticals.length * 140 }}>
              <thead className="border-b border-[var(--border)]">
                <tr>
                  <th className={`${TH} sticky left-0 bg-[var(--bg-card)]`}>Metric</th>
                  {verticals.map((v) => <th key={v.id} className={`${TH} text-center`}>{v.code || v.name}</th>)}
                </tr>
              </thead>
              <tbody>{vMetrics.map((m) => row(m, verticals.map((v) => v.id)))}</tbody>
            </table>
          </div>
          {legend}
        </div>
      )}
      {cMetrics.length > 0 && (
        <div className={`${CARD} overflow-hidden`}>
          <div className="px-4 py-2.5 border-b border-[var(--border)] text-[12.5px] font-black">Company-wide (same value for every vertical)</div>
          <table className="w-full">
            <tbody>{cMetrics.map((m) => row(m, [null]))}</tbody>
          </table>
        </div>
      )}
      {open && (
        <CellDialog metric={open.metric} cell={get(open.vid, open.metric.key)} onClose={() => setOpen(null)}
          onApply={(patch) => { onChange(open.vid, open.metric.key, patch); setOpen(null); }} />
      )}
    </div>
  );
};

export default EntryGrid;
