import React, { useState } from 'react';
import { ArrowDown, ArrowUp, Plus, Trash2, X, Crown } from 'lucide-react';
import { BTN, CARD, FIELD, METHOD_LABEL } from '../tpscKit';
import { Chip, Notice } from '../TpscBits';
import { Field, FieldLabel, InfoTip } from '../TpscHelp.jsx';
import {
  addNode, formulaText, labelOf, moveChild, moveTo, removeNode, unplaced, updateNode,
} from './draftOps';

/* The score tree: each score combines metrics or other scores. The root is the final TPSC.
   The default reproduces the concept note: KPI, COLA → ORM; training, departments, common
   functions → Other; ORM + Other → TPSC. */

const NA_HELP = {
  skip: 'Missing inputs are left out (average of what is available).',
  zero: 'Missing inputs count as 0 (fixed denominator, e.g. KPI ÷ 90).',
};

const NodeCard = ({ draft, setDraft, node, isRoot }) => {
  const free = unplaced(draft).filter((u) => u.key !== node.key);
  const set = (patch) => setDraft(updateNode(draft, node.key, patch));
  const weighted = node.method === 'weighted_average';

  return (
    <div className={`${CARD} p-4 space-y-3`}>
      <div className="flex flex-wrap items-center gap-2">
        {isRoot && <Chip tone="orange"><Crown size={10} className="inline -mt-px mr-0.5" />Final score</Chip>}
        <input className={`${FIELD} flex-1 min-w-[200px] font-bold`} value={node.label} maxLength={160} aria-label="Score name"
          onChange={(e) => set({ label: e.target.value })} />
        <span className="text-[11px] text-[var(--text-muted)]">key: {node.key}</span>
        {!isRoot && (
          <button type="button" aria-label={`Delete ${node.label}`}
            onClick={() => window.confirm(`Delete score "${node.label}"? Its inputs stay as unplaced metrics.`) && setDraft(removeNode(draft, node.key))}
            className="p-1.5 rounded-lg text-[var(--text-muted)] hover:text-[var(--accent-red)]"><Trash2 size={14} /></button>
        )}
      </div>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        <Field label="How it combines its inputs" tip="node.method">
          <select className={`${FIELD} w-full`} value={node.method} onChange={(e) => set({ method: e.target.value })}>
            {Object.entries(METHOD_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </Field>
        <div className="space-y-1">
          <Field label="When an input has no value" tip="node.na">
            <select className={`${FIELD} w-full`} value={node.na_policy || 'skip'} onChange={(e) => set({ na_policy: e.target.value })}>
              <option value="skip">Leave it out</option>
              <option value="zero">Count it as 0</option>
            </select>
          </Field>
          <span className="block text-[11px] text-[var(--text-muted)]">{NA_HELP[node.na_policy || 'skip']}</span>
        </div>
      </div>
      <div className="rounded-lg bg-[var(--input-bg)] px-3 py-2 text-[12px] text-[var(--text-main)]">
        <b>{node.label}</b> = {formulaText(draft, node)}
      </div>
      <div className="space-y-1.5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <FieldLabel label="Inputs" tip="node.inputs" />
          {weighted && <FieldLabel label="Weight (box next to each input)" tip="node.weight" />}
        </div>
        {(node.children || []).map((c, i) => (
          <div key={c} className="flex items-center gap-2 rounded-lg border border-[var(--border)] px-2.5 py-1.5">
            <span className="flex-1 truncate text-[12.5px]">{labelOf(draft, c)}</span>
            {(draft.nodes || []).some((n) => n.key === c) && <Chip tone="indigo">score</Chip>}
            {weighted && (
              <input type="number" min={0} step="any" className={`${FIELD} w-20 py-1`} aria-label={`Weight of ${labelOf(draft, c)}`}
                value={node.weights?.[c] ?? 1}
                onChange={(e) => set({ weights: { ...(node.weights || {}), [c]: Number(e.target.value) } })} />
            )}
            <button type="button" aria-label="Move up" disabled={i === 0} onClick={() => setDraft(moveChild(draft, node.key, i, -1))}
              className="p-1 text-[var(--text-muted)] disabled:opacity-30"><ArrowUp size={13} /></button>
            <button type="button" aria-label="Move down" disabled={i === node.children.length - 1}
              onClick={() => setDraft(moveChild(draft, node.key, i, 1))}
              className="p-1 text-[var(--text-muted)] disabled:opacity-30"><ArrowDown size={13} /></button>
            <button type="button" aria-label="Take out" onClick={() => setDraft(moveTo(draft, c, null))}
              className="p-1 text-[var(--text-muted)] hover:text-[var(--accent-red)]"><X size={13} /></button>
          </div>
        ))}
        {free.length > 0 && (
          <select className={`${FIELD} w-full sm:w-80`} value="" aria-label="Add an input"
            onChange={(e) => e.target.value && setDraft(moveTo(draft, e.target.value, node.key))}>
            <option value="">+ Add an input…</option>
            {free.map((u) => <option key={u.key} value={u.key}>{u.label}{u.kind === 'node' ? ' (score)' : ''}</option>)}
          </select>
        )}
      </div>
    </div>
  );
};

const TreeTab = ({ draft, setDraft }) => {
  const [label, setLabel] = useState('');
  const root = draft.rules?.root;
  // Root last, matching how the scorecard reads (inputs first, final score at the bottom).
  const nodes = [...(draft.nodes || [])].sort((a, b) => (a.key === root) - (b.key === root));
  const loose = unplaced(draft);

  return (
    <div className="space-y-4">
      <Notice>
        Each <b>score</b> combines metrics or other scores. The final score is chosen in Rules. Changing this tree changes how
        every month scored by this configuration is calculated — months already published keep their frozen numbers.
      </Notice>
      {loose.length > 0 && (
        <Notice tone="warn">Not part of any score yet: {loose.map((u) => u.label).join(', ')}.</Notice>
      )}
      {nodes.map((n) => <NodeCard key={n.key} draft={draft} setDraft={setDraft} node={n} isRoot={n.key === root} />)}
      <div className="flex flex-wrap items-center gap-2">
        <input className={`${FIELD} w-64`} placeholder="New score name" value={label} maxLength={160}
          onChange={(e) => setLabel(e.target.value)} />
        <button type="button" className={BTN} disabled={!label.trim()}
          onClick={() => { setDraft(addNode(draft, label.trim()).draft); setLabel(''); }}>
          <Plus size={13} /> Add score
        </button>
        <InfoTip id="node.add" label="Add score" />
      </div>
    </div>
  );
};

export default TreeTab;
