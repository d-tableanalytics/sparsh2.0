import React from 'react';
import { Plus, Trash2, X } from 'lucide-react';
import { BTN, CARD, FIELD, LABEL, TD, TH } from '../tpscKit';
import { Notice } from '../TpscBits';
import { InfoTip } from '../TpscHelp.jsx';
import { addVertical, removeVertical, updateVertical } from './draftOps';

const HeadTip = ({ label, tip }) => (
  <th className={TH}>
    <span className="inline-flex items-center gap-1">{label}<InfoTip id={tip} label={label} /></span>
  </th>
);

/* Verticals of the company and the departments each one holds. A person belongs to a vertical
   through their department, which is how automatic COLA scores are split by vertical. */

const DeptPicker = ({ value, departments, onChange }) => {
  const chosen = departments.filter((d) => value.includes(d.id));
  const unknown = value.filter((id) => !departments.some((d) => d.id === id));
  const free = departments.filter((d) => !value.includes(d.id));
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {chosen.map((d) => (
        <span key={d.id} className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-indigo-bg)] px-2 py-0.5 text-[11.5px] font-bold text-[var(--accent-indigo)]">
          {d.name}
          <button type="button" aria-label={`Remove ${d.name}`} onClick={() => onChange(value.filter((x) => x !== d.id))}><X size={11} /></button>
        </span>
      ))}
      {unknown.map((id) => (
        <span key={id} className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-red-bg)] px-2 py-0.5 text-[11.5px] font-bold text-[var(--accent-red)]"
          title="Not in this company's department list">
          Unknown department
          <button type="button" aria-label="Remove unknown department" onClick={() => onChange(value.filter((x) => x !== id))}><X size={11} /></button>
        </span>
      ))}
      {free.length > 0 && (
        <select className={`${FIELD} py-1 text-[11.5px]`} value="" aria-label="Add department"
          onChange={(e) => e.target.value && onChange([...value, e.target.value])}>
          <option value="">+ Add department</option>
          {free.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      )}
    </div>
  );
};

const VerticalsTab = ({ draft, setDraft, departments }) => {
  const verticals = [...(draft.verticals || [])].sort((a, b) => (a.order ?? 0) - (b.order ?? 0));
  const usage = {};
  verticals.forEach((v) => (v.department_ids || []).forEach((d) => { usage[d] = (usage[d] || 0) + 1; }));
  const unassigned = departments.filter((d) => !usage[d.id]);

  return (
    <div className="space-y-4">
      <Notice>
        A <b>vertical</b> is a business unit scored on its own (e.g. MLD, CBL, SPM); the company score consolidates them.
        Add the <b>departments</b> each vertical holds — people reach a vertical through their department.
        A department may sit in more than one vertical.
      </Notice>
      <div className={`${CARD} overflow-x-auto`}>
        <table className="w-full min-w-[820px]">
          <thead className="border-b border-[var(--border)]">
            <tr>
              <HeadTip label="Order" tip="vertical.order" />
              <HeadTip label="Code" tip="vertical.code" />
              <HeadTip label="Name" tip="vertical.name" />
              <HeadTip label="Departments" tip="vertical.departments" />
              <HeadTip label="Active" tip="vertical.active" />
              <th className={TH}><span className="sr-only">Remove</span></th>
            </tr>
          </thead>
          <tbody>
            {verticals.map((v) => (
              <tr key={v.id} className="border-b border-[var(--border)] last:border-0">
                <td className={TD}>
                  <input type="number" className={`${FIELD} w-16`} value={v.order ?? 0} aria-label="Order"
                    onChange={(e) => setDraft(updateVertical(draft, v.id, { order: Number(e.target.value) }))} />
                </td>
                <td className={TD}>
                  <input className={`${FIELD} w-24 uppercase`} value={v.code} maxLength={20} aria-label="Code"
                    onChange={(e) => setDraft(updateVertical(draft, v.id, { code: e.target.value.replace(/[^A-Za-z0-9_-]/g, '') }))} />
                </td>
                <td className={TD}>
                  <input className={`${FIELD} w-48`} value={v.name} maxLength={120} aria-label="Name"
                    onChange={(e) => setDraft(updateVertical(draft, v.id, { name: e.target.value }))} />
                </td>
                <td className={TD}>
                  <DeptPicker value={v.department_ids || []} departments={departments}
                    onChange={(ids) => setDraft(updateVertical(draft, v.id, { department_ids: ids }))} />
                </td>
                <td className={TD}>
                  <input type="checkbox" className="accent-[var(--accent-indigo)]" checked={v.active !== false} aria-label="Active"
                    onChange={(e) => setDraft(updateVertical(draft, v.id, { active: e.target.checked }))} />
                </td>
                <td className={TD}>
                  <button type="button" aria-label={`Remove ${v.name}`}
                    onClick={() => window.confirm(`Remove vertical ${v.name}? Metrics limited to it lose it too.`) && setDraft(removeVertical(draft, v.id))}
                    className="p-1.5 rounded-lg text-[var(--text-muted)] hover:text-[var(--accent-red)]"><Trash2 size={14} /></button>
                </td>
              </tr>
            ))}
            {!verticals.length && (
              <tr><td className={`${TD} text-[var(--text-muted)]`} colSpan={6}>No verticals yet.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className={BTN} onClick={() => setDraft(addVertical(draft))}><Plus size={13} /> Add vertical</button>
        <span className="text-[11.5px] text-[var(--text-muted)]">
          Retiring a vertical? Untick <b>Active</b> rather than removing it, to keep its history readable.
        </span>
      </div>
      {departments.length > 0 && unassigned.length > 0 && (
        <div className="space-y-1">
          <span className={LABEL}>Departments in no vertical</span>
          <p className="text-[12px] text-[var(--text-muted)]">{unassigned.map((d) => d.name).join(', ')}</p>
        </div>
      )}
      {!departments.length && (
        <Notice tone="warn">This company has no departments yet. Add them in HRMS ▸ Departments, then assign them here.</Notice>
      )}
    </div>
  );
};

export default VerticalsTab;
