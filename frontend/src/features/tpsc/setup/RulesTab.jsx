import React from 'react';
import { Plus, Trash2 } from 'lucide-react';
import { BTN, CARD, COMPANY_METHOD_HELP, FIELD } from '../tpscKit';
import { Notice } from '../TpscBits';
import { Field, FieldLabel, InfoTip } from '../TpscHelp.jsx';
import { labelOf } from './draftOps';

/* Company-wide rules: the final score, how the company score is formed, leadership month
   mapping and anonymity floor, bands, rounding and who sees what. */

const Card = ({ title, tip, hint, children }) => (
  <div className={`${CARD} p-4 space-y-3`}>
    <div>
      <div className="flex items-center gap-1.5">
        <h3 className="text-[14px] font-black text-[var(--text-main)]">{title}</h3>
        {tip && <InfoTip id={tip} label={title} />}
      </div>
      {hint && <p className="text-[11.5px] text-[var(--text-muted)]">{hint}</p>}
    </div>
    {children}
  </div>
);

const RulesTab = ({ draft, setDraft, staff }) => {
  const rules = draft.rules || {};
  const set = (patch) => setDraft({ ...draft, rules: { ...rules, ...patch } });
  const nodes = draft.nodes || [];
  const flat = rules.flat_rows || [];
  const flatKeys = new Set(flat.map((f) => f.key));
  const ls = rules.leadership || {};
  const bands = rules.bands || [];

  return (
    <div className="space-y-4">
      <Card title="Final score" tip="rules.root" hint="The score shown as each vertical's TPSC.">
        <select className={`${FIELD} w-full sm:w-80`} value={rules.root || ''} aria-label="Final score"
          onChange={(e) => set({ root: e.target.value })}>
          <option value="">Choose a score…</option>
          {nodes.map((n) => <option key={n.key} value={n.key}>{n.label}</option>)}
        </select>
      </Card>

      <Card title="Company score" tip="rules.companyMethod" hint="Every company row is the average of the verticals' available values. The Company TPSC itself is formed by:">
        <div className="space-y-2">
          {Object.entries(COMPANY_METHOD_HELP).map(([k, help]) => (
            <label key={k} className="flex cursor-pointer items-start gap-2.5 rounded-lg border border-[var(--border)] bg-[var(--input-bg)] px-3 py-2.5">
              <input type="radio" name="company_method" className="mt-0.5 accent-[var(--accent-indigo)]"
                checked={(rules.company_method || 'flat_rows') === k} onChange={() => set({ company_method: k })} />
              <span>
                <span className="block text-[12.5px] font-bold text-[var(--text-main)]">
                  {{ flat_rows: 'Average of the company rows', avg_of_verticals: 'Average of the verticals', recompute: 'Recompute on company rows' }[k]}
                </span>
                <span className="block text-[11px] text-[var(--text-muted)]">{help}</span>
              </span>
            </label>
          ))}
        </div>
        {(rules.company_method || 'flat_rows') === 'flat_rows' && (
          <div className="space-y-2">
            <FieldLabel label="Rows averaged" tip="rules.flatRows" />
            {flat.map((f, i) => (
              <div key={f.key} className="flex flex-wrap items-center gap-3 rounded-lg border border-[var(--border)] px-3 py-1.5">
                <span className="flex-1 text-[12.5px] font-bold">{labelOf(draft, f.key)}</span>
                {nodes.some((n) => n.key === f.key) && (
                  <label className="inline-flex items-center gap-1.5 text-[12px]">
                    <input type="checkbox" className="accent-[var(--accent-indigo)]" checked={!!f.expand}
                      onChange={(e) => set({ flat_rows: flat.map((x, j) => (j === i ? { ...x, expand: e.target.checked } : x)) })} />
                    each of its rows separately
                  </label>
                )}
                <button type="button" aria-label="Remove" onClick={() => set({ flat_rows: flat.filter((_, j) => j !== i) })}
                  className="p-1 text-[var(--text-muted)] hover:text-[var(--accent-red)]"><Trash2 size={13} /></button>
              </div>
            ))}
            <select className={`${FIELD} w-full sm:w-80`} value="" aria-label="Add a row"
              onChange={(e) => e.target.value && set({ flat_rows: [...flat, { key: e.target.value, expand: false }] })}>
              <option value="">+ Add a row…</option>
              {nodes.filter((n) => !flatKeys.has(n.key)).map((n) => <option key={n.key} value={n.key}>{n.label}</option>)}
            </select>
          </div>
        )}
      </Card>

      <Card title="Leadership score" hint="Leadership runs in two-month cycles and is anonymous.">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="A cycle's score applies to" tip="rules.monthMapping">
            <select className={`${FIELD} w-full`} value={ls.month_mapping || 'both_months'}
              onChange={(e) => set({ leadership: { ...ls, month_mapping: e.target.value } })}>
              <option value="both_months">Both months of the cycle (as the sample sheet)</option>
              <option value="closing_month">Only the cycle's closing month</option>
            </select>
          </Field>
          <div className="space-y-1">
            <Field label="Minimum leaders to show a vertical's score" tip="rules.minLeaders">
              <input type="number" min={1} max={20} className={`${FIELD} w-full`} value={ls.min_leaders ?? 3}
                onChange={(e) => set({ leadership: { ...ls, min_leaders: Number(e.target.value) } })} />
            </Field>
            <span className="block text-[11px] text-[var(--text-muted)]">Fewer would let an average reveal individual scores.</span>
          </div>
        </div>
      </Card>

      <Card title="Bands" tip="rules.bands" hint="Label shown next to a score that reaches the minimum.">
        {bands.map((b, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2">
            <span className="text-[12px] text-[var(--text-muted)]">From</span>
            <input type="number" className={`${FIELD} w-24`} value={b.min} aria-label="Minimum"
              onChange={(e) => set({ bands: bands.map((x, j) => (j === i ? { ...x, min: Number(e.target.value) } : x)) })} />
            <input className={`${FIELD} w-48`} value={b.label} maxLength={60} aria-label="Label"
              onChange={(e) => set({ bands: bands.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)) })} />
            <button type="button" aria-label="Remove band" onClick={() => set({ bands: bands.filter((_, j) => j !== i) })}
              className="p-1 text-[var(--text-muted)] hover:text-[var(--accent-red)]"><Trash2 size={13} /></button>
          </div>
        ))}
        <button type="button" className={BTN} onClick={() => set({ bands: [...bands, { min: 70, label: 'Good' }] })}>
          <Plus size={13} /> Add band
        </button>
      </Card>

      <Card title="Display and access">
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <Field label="Decimals" tip="rules.decimals">
            <input type="number" min={0} max={6} className={`${FIELD} w-full`} value={rules.decimals ?? 2}
              onChange={(e) => set({ decimals: Number(e.target.value) })} />
          </Field>
          <Field label="HODs can see" tip="rules.hodVisibility">
            <select className={`${FIELD} w-full`} value={rules.hod_visibility || 'none'} onChange={(e) => set({ hod_visibility: e.target.value })}>
              <option value="none">Nothing (MD and Sparsh admins only)</option>
              <option value="own_vertical">The verticals holding their department</option>
              <option value="all">Every vertical and the company</option>
            </select>
          </Field>
        </div>
        <div className="flex items-start gap-1.5">
          <label className="flex items-start gap-2.5 text-[12.5px]">
            <input type="checkbox" className="mt-0.5 accent-[var(--accent-indigo)]" checked={rules.client_can_configure !== false}
              onChange={(e) => set({ client_can_configure: e.target.checked })} />
            <span>
              <b>The company MD can change this setup</b>
              <span className="block text-[11px] text-[var(--text-muted)]">Off: only Sparsh admins can.</span>
            </span>
          </label>
          <span className="mt-0.5"><InfoTip id="rules.clientConfigure" label="The company MD can change this setup" /></span>
        </div>
        {!staff && rules.client_can_configure === false && (
          <Notice tone="warn">Once activated with this off, you will no longer be able to change the setup yourself.</Notice>
        )}
      </Card>
    </div>
  );
};

export default RulesTab;
