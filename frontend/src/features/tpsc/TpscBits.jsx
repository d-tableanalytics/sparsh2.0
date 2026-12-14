import React from 'react';
import { AlertTriangle, CheckCircle2, Info, XCircle } from 'lucide-react';
import { CompanyPicker } from '../idf/IdfBits';
import { CARD } from './tpscKit';

/* Small shared components for the TPSC pages. */

/** Company picker card for a Sparsh Admin; renders nothing for client users. */
export const CompanyBar = ({ staff, value, onChange }) => (staff ? (
  <div className={`${CARD} p-4 flex flex-wrap items-center gap-3`}>
    <span className="text-[12px] font-black uppercase tracking-wide text-[var(--text-muted)]">Company</span>
    <CompanyPicker value={value} onChange={onChange} />
  </div>
) : null);

const TONES = {
  info: { I: Info, c: 'var(--accent-indigo)', bg: 'var(--input-bg)', bd: 'var(--border)' },
  warn: { I: AlertTriangle, c: 'var(--accent-orange)', bg: 'var(--accent-yellow-bg)', bd: 'var(--accent-yellow-border)' },
  error: { I: XCircle, c: 'var(--accent-red)', bg: 'var(--accent-red-bg)', bd: 'var(--accent-red-border)' },
  ok: { I: CheckCircle2, c: 'var(--accent-green)', bg: 'var(--accent-green-bg)', bd: 'var(--accent-green-border)' },
};

export const Notice = ({ tone = 'info', children, className = '' }) => {
  const t = TONES[tone] || TONES.info;
  return (
    <div className={`flex items-start gap-2 rounded-xl border px-4 py-3 text-[12.5px] ${className}`}
      style={{ background: t.bg, borderColor: t.bd }}>
      <t.I size={15} className="mt-0.5 shrink-0" style={{ color: t.c }} />
      <div className="min-w-0 text-[var(--text-main)]">{children}</div>
    </div>
  );
};

/** Errors (block activation) and warnings (do not) from the server's validation. */
export const ValidationPanel = ({ validation }) => {
  if (!validation) return null;
  const { errors = [], warnings = [] } = validation;
  if (!errors.length && !warnings.length) {
    return <Notice tone="ok"><b>The draft is valid.</b> It can be activated.</Notice>;
  }
  return (
    <div className="space-y-2">
      {errors.length > 0 && (
        <Notice tone="error">
          <b>{errors.length} problem{errors.length > 1 ? 's' : ''} — fix before activating</b>
          <ul className="mt-1 list-disc pl-4 space-y-0.5">{errors.map((e) => <li key={e}>{e}</li>)}</ul>
        </Notice>
      )}
      {warnings.length > 0 && (
        <Notice tone="warn">
          <b>{warnings.length} warning{warnings.length > 1 ? 's' : ''}</b>
          <ul className="mt-1 list-disc pl-4 space-y-0.5">{warnings.map((w) => <li key={w}>{w}</li>)}</ul>
        </Notice>
      )}
    </div>
  );
};

export const Tabs = ({ tabs, value, onChange }) => (
  <div className="flex flex-wrap gap-1 rounded-xl border border-[var(--border)] bg-[var(--bg-card)] p-1">
    {tabs.map(([key, label, count]) => (
      <button key={key} type="button" onClick={() => onChange(key)}
        className={`px-3.5 py-1.5 rounded-lg text-[12.5px] font-bold transition-colors ${value === key
          ? 'bg-[var(--accent-indigo)] text-white'
          : 'text-[var(--text-muted)] hover:bg-[var(--input-bg)]'}`}>
        {label}{count !== undefined && <span className="ml-1.5 opacity-75">{count}</span>}
      </button>
    ))}
  </div>
);

export const Chip = ({ children, tone = 'plain', title }) => {
  const s = {
    plain: { c: 'var(--text-muted)', bg: 'var(--input-bg)' },
    indigo: { c: 'var(--accent-indigo)', bg: 'var(--accent-indigo-bg)' },
    green: { c: 'var(--accent-green)', bg: 'var(--accent-green-bg)' },
    orange: { c: 'var(--accent-orange)', bg: 'var(--accent-yellow-bg)' },
    red: { c: 'var(--accent-red)', bg: 'var(--accent-red-bg)' },
  }[tone] || {};
  return (
    <span title={title} className="inline-block px-2 py-0.5 rounded-full text-[10.5px] font-black whitespace-nowrap"
      style={{ color: s.c, background: s.bg }}>{children}</span>
  );
};
