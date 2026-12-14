import React, { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, Plus, Trash2, Building2 } from 'lucide-react';
import { BTN, CARD, FIELD, LABEL, SOURCE_LABEL } from '../tpscKit';
import { Chip, Notice } from '../TpscBits';
import {
  addDepartmentMetric, addMetric, moveTo, parentOf, removeMetric, updateMetric,
} from './draftOps';

/* Every metric: where its value comes from, which verticals it applies to, its scale, and
   who may enter it. Placement in the score is shown here and edited fully in Score tree. */

const FORM_TYPES = [['culture', 'Culture'], ['ownership', 'Ownership'], ['accountability', 'Accountability']];

const Field = ({ label, children, className = '' }) => (
  <label className={`space-y-1 ${className}`}><span className={LABEL}>{label}</span>{children}</label>
);

const MetricEditor = ({ draft, setDraft, metric, people }) => {
  const m = metric;
  const set = (patch) => setDraft(updateMetric(draft, m.key, patch));
  const verticals = draft.verticals || [];
  const all = m.applies_to === 'all';
  const src = m.source?.type || 'manual';
  const assigned = new Set(m.entry_user_ids || []);

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3 border-t border-[var(--border)] bg-[var(--input-bg)] px-4 py-3">
      <Field label="Name" className="xl:col-span-2">
        <input className={`${FIELD} w-full`} value={m.label} maxLength={160} onChange={(e) => set({ label: e.target.value })} />
      </Field>
      <Field label="Key (fixed)">
        <input className={`${FIELD} w-full opacity-70`} value={m.key} readOnly />
      </Field>
      <Field label="Part of">
        <select className={`${FIELD} w-full`} value={parentOf(draft, m.key) || ''}
          onChange={(e) => setDraft(moveTo(draft, m.key, e.target.value || null))}>
          <option value="">— not scored —</option>
          {(draft.nodes || []).map((n) => <option key={n.key} value={n.key}>{n.label}</option>)}
        </select>
      </Field>

      <Field label="Scope">
        <select className={`${FIELD} w-full`} value={m.scope}
          onChange={(e) => set({ scope: e.target.value, ...(e.target.value === 'company' ? { applies_to: 'all' } : {}) })}>
          <option value="vertical">Each vertical has its own value</option>
          <option value="company">One company-wide value (e.g. Accounts / HR / IT)</option>
        </select>
      </Field>
      <div className="space-y-1 xl:col-span-3">
        <span className={LABEL}>Applies to</span>
        {m.scope === 'company' ? (
          <p className="text-[12px] text-[var(--text-muted)] py-2">Every vertical uses the same company value.</p>
        ) : (
          <div className="flex flex-wrap items-center gap-3 py-1">
            <label className="inline-flex items-center gap-1.5 text-[12.5px] font-bold">
              <input type="checkbox" className="accent-[var(--accent-indigo)]" checked={all}
                onChange={(e) => set({ applies_to: e.target.checked ? 'all' : verticals.map((v) => v.id) })} />
              All verticals
            </label>
            {!all && verticals.map((v) => (
              <label key={v.id} className="inline-flex items-center gap-1.5 text-[12.5px]">
                <input type="checkbox" className="accent-[var(--accent-indigo)]"
                  checked={(m.applies_to || []).includes(v.id)}
                  onChange={(e) => set({
                    applies_to: e.target.checked
                      ? [...(m.applies_to || []), v.id]
                      : (m.applies_to || []).filter((a) => a !== v.id),
                  })} />
                {v.code || v.name}
              </label>
            ))}
          </div>
        )}
      </div>

      <Field label="Value is">
        <select className={`${FIELD} w-full`} value={m.value_type}
          onChange={(e) => set({ value_type: e.target.value, ...(e.target.value === 'percent' ? { max: 100 } : {}) })}>
          <option value="percent">A percentage (0–100)</option>
          <option value="points">Points out of a maximum</option>
        </select>
      </Field>
      <Field label={m.value_type === 'points' ? 'Maximum points' : 'Maximum'}>
        <input type="number" min={0.01} step="any" className={`${FIELD} w-full`} value={m.max}
          onChange={(e) => set({ max: Number(e.target.value) })} />
      </Field>
      <label className="flex items-center gap-2 pt-5 text-[12.5px]">
        <input type="checkbox" className="accent-[var(--accent-indigo)]" checked={m.cap !== false}
          onChange={(e) => set({ cap: e.target.checked })} />
        Cap values above the maximum
      </label>
      <label className="flex items-center gap-2 pt-5 text-[12.5px]">
        <input type="checkbox" className="accent-[var(--accent-indigo)]" checked={!!m.required}
          onChange={(e) => set({ required: e.target.checked })} />
        Required before a month can be published
      </label>

      <Field label="Value comes from" className="xl:col-span-2">
        <select className={`${FIELD} w-full`} value={src}
          onChange={(e) => set({
            source: {
              type: e.target.value,
              params: e.target.value === 'cola_forms' ? { form_type: m.source?.params?.form_type || 'culture' } : {},
            },
          })}>
          {Object.entries(SOURCE_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </Field>
      {src === 'cola_forms' && (
        <Field label="Form">
          <select className={`${FIELD} w-full`} value={m.source?.params?.form_type || 'culture'}
            onChange={(e) => set({ source: { type: 'cola_forms', params: { form_type: e.target.value } } })}>
            {FORM_TYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
      )}
      <label className="flex items-center gap-2 pt-5 text-[12.5px]">
        <input type="checkbox" className="accent-[var(--accent-indigo)]" checked={m.active !== false}
          onChange={(e) => set({ active: e.target.checked })} />
        Active
      </label>

      <div className="space-y-1 md:col-span-2 xl:col-span-4">
        <span className={LABEL}>Who may enter it (besides the MD and Sparsh admins)</span>
        <div className="flex flex-wrap items-center gap-1.5">
          {(m.entry_user_ids || []).map((id) => {
            const p = people.find((x) => x.id === id);
            return (
              <span key={id} className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-indigo-bg)] px-2 py-0.5 text-[11.5px] font-bold text-[var(--accent-indigo)]">
                {p ? p.name : 'Unknown person'}
                <button type="button" aria-label="Remove" onClick={() => set({ entry_user_ids: m.entry_user_ids.filter((x) => x !== id) })}>×</button>
              </span>
            );
          })}
          <select className={`${FIELD} py-1 text-[11.5px]`} value="" aria-label="Assign a person"
            onChange={(e) => e.target.value && set({ entry_user_ids: [...(m.entry_user_ids || []), e.target.value] })}>
            <option value="">+ Assign a person</option>
            {people.filter((p) => !assigned.has(p.id)).map((p) => (
              <option key={p.id} value={p.id}>{p.name}{p.department ? ` — ${p.department}` : ''}</option>
            ))}
          </select>
        </div>
      </div>
    </div>
  );
};

const MetricsTab = ({ draft, setDraft, departments, people }) => {
  const [open, setOpen] = useState(null);
  const [newLabel, setNewLabel] = useState('');
  const [newNode, setNewNode] = useState('');

  const groups = useMemo(() => {
    const byNode = (draft.nodes || []).map((n) => ({
      node: n,
      metrics: (n.children || []).map((c) => draft.metrics.find((m) => m.key === c)).filter(Boolean),
    })).filter((g) => g.metrics.length);
    const placed = new Set(byNode.flatMap((g) => g.metrics.map((m) => m.key)));
    const loose = (draft.metrics || []).filter((m) => !placed.has(m.key));
    return loose.length ? [...byNode, { node: { key: '', label: 'Not part of any score' }, metrics: loose }] : byNode;
  }, [draft]);

  const deptsUsed = new Set((draft.metrics || []).map((m) => m.department_id).filter(Boolean));
  const deptsFree = departments.filter((d) => !deptsUsed.has(d.id));
  const vName = (id) => (draft.verticals || []).find((v) => v.id === id)?.code || '?';

  return (
    <div className="space-y-4">
      <Notice>
        Metrics are the rows of the scorecard. A metric fed by a module (TPMS forms, Leadership) is filled when values are
        synced; typing over it is an <b>override</b> that needs a reason. Points metrics (e.g. KPI 18 of 20) are added up by
        a <i>Sum ÷ total max</i> score; percentage metrics are averaged.
      </Notice>

      {groups.map(({ node, metrics }) => (
        <div key={node.key || 'loose'} className={`${CARD} overflow-hidden`}>
          <div className="px-4 py-2.5 border-b border-[var(--border)] text-[12.5px] font-black text-[var(--text-main)]">
            {node.label} <span className="font-bold text-[var(--text-muted)]">· {metrics.length}</span>
          </div>
          {metrics.map((m) => (
            <div key={m.key} className="border-b border-[var(--border)] last:border-0">
              <div className="flex flex-wrap items-center gap-2 px-4 py-2.5">
                <button type="button" onClick={() => setOpen(open === m.key ? null : m.key)}
                  className="inline-flex min-w-0 flex-1 items-center gap-2 text-left">
                  {open === m.key ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  <span className={`truncate text-[13px] font-bold ${m.active === false ? 'line-through text-[var(--text-muted)]' : ''}`}>{m.label}</span>
                </button>
                {m.scope === 'company' && <Chip tone="indigo">Company-wide</Chip>}
                {m.scope !== 'company' && Array.isArray(m.applies_to) && <Chip>{m.applies_to.map(vName).join(', ') || 'no vertical'}</Chip>}
                <Chip>{m.value_type === 'points' ? `of ${m.max}` : '%'}</Chip>
                {m.source?.type !== 'manual' && <Chip tone="green">Auto</Chip>}
                {m.required && <Chip tone="orange">Required</Chip>}
                {(m.entry_user_ids || []).length > 0 && <Chip>{m.entry_user_ids.length} assigned</Chip>}
                <button type="button" aria-label={`Delete ${m.label}`}
                  onClick={() => window.confirm(`Delete metric "${m.label}" from this draft?`) && setDraft(removeMetric(draft, m.key))}
                  className="p-1.5 rounded-lg text-[var(--text-muted)] hover:text-[var(--accent-red)]"><Trash2 size={14} /></button>
              </div>
              {open === m.key && <MetricEditor draft={draft} setDraft={setDraft} metric={m} people={people} />}
            </div>
          ))}
        </div>
      ))}

      <div className={`${CARD} p-4 grid grid-cols-1 lg:grid-cols-2 gap-4`}>
        <div className="space-y-2">
          <span className={LABEL}>Add a department score</span>
          <div className="flex flex-wrap gap-2">
            <select className={`${FIELD} min-w-[220px]`} value="" aria-label="Department"
              onChange={(e) => {
                const d = departments.find((x) => x.id === e.target.value);
                if (!d) return;
                const r = addDepartmentMetric(draft, d);
                setDraft(r.draft);
                setOpen(r.key);
              }}>
              <option value="">{deptsFree.length ? 'Choose a department…' : 'Every department has a score'}</option>
              {deptsFree.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select>
          </div>
          <p className="text-[11.5px] text-[var(--text-muted)]">
            <Building2 size={11} className="inline mr-1" />
            Added to <b>Other Score</b> for the verticals that hold the department, entered by hand until a DRM module exists.
          </p>
        </div>
        <div className="space-y-2">
          <span className={LABEL}>Add another metric</span>
          <div className="flex flex-wrap gap-2">
            <input className={`${FIELD} flex-1 min-w-[180px]`} placeholder="Metric name" value={newLabel} maxLength={160}
              onChange={(e) => setNewLabel(e.target.value)} />
            <select className={FIELD} value={newNode} onChange={(e) => setNewNode(e.target.value)} aria-label="Part of">
              <option value="">Part of…</option>
              {(draft.nodes || []).map((n) => <option key={n.key} value={n.key}>{n.label}</option>)}
            </select>
            <button type="button" className={BTN} disabled={!newLabel.trim()}
              onClick={() => {
                const r = addMetric(draft, newLabel.trim(), newNode || null);
                setDraft(r.draft); setOpen(r.key); setNewLabel('');
              }}><Plus size={13} /> Add</button>
          </div>
        </div>
      </div>
    </div>
  );
};

export default MetricsTab;
