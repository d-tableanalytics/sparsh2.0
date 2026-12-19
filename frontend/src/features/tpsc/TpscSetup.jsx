import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  SlidersHorizontal, RefreshCw, Save, CheckCircle2, Rocket, Trash2, FilePlus2, Copy, LayoutTemplate,
} from 'lucide-react';
import { DashboardHero, HeroButton } from '../tpms/common/dashboardKit';
import { useAuth } from '../../context/AuthContext';
import { useNotification } from '../../context/NotificationContext';
import Modal from '../../components/common/Modal';
import { CompanyPicker } from '../idf/IdfBits';
import {
  activateTpscDraft, applyTpscTemplate, copyTpscFrom, createTpscTemplate, discardTpscDraft,
  getTpscConfig, getTpscDepartments, getTpscDraft, getTpscPeople, getTpscPeriods, getTpscTemplates,
  getTpscVersions, newTpscDraft, saveTpscDraft, validateTpscDraft,
} from '../../services/tpscApi';
import {
  BTN, BTN_PRIMARY, CARD, FIELD, addMonths, currentPeriod, dateTime, errList, errText,
  isStaffAdmin, monthName, useTpscAccess,
} from './tpscKit';
import { CompanyBar, Notice, Tabs, ValidationPanel } from './TpscBits';
import { Field, HelpLauncher, PageGuide } from './TpscHelp.jsx';
import { setupGuideStep } from './tpscHelpText.js';
import { structureOf, toPayload } from './setup/draftOps';
import VerticalsTab from './setup/VerticalsTab';
import MetricsTab from './setup/MetricsTab';
import TreeTab from './setup/TreeTab';
import RulesTab from './setup/RulesTab';
import VersionsTab from './setup/VersionsTab';

/* ─────────────────────────────────────────────────────────────
   TPSC ▸ Setup. The company's configuration is versioned: edit a DRAFT, then activate it from
   a month. Verticals, metrics, the score tree and the rules travel together in one version.
   ───────────────────────────────────────────────────────────── */

const StartDraft = ({ active, templates, staff, companyId, busy, onStart }) => {
  const [tpl, setTpl] = useState('default');
  const [source, setSource] = useState('');
  return (
    <div className={`${CARD} p-5 space-y-4`}>
      <div>
        <h3 className="text-[15px] font-black text-[var(--text-main)]">Start a draft</h3>
        <p className="text-[12px] text-[var(--text-muted)]">
          {active
            ? `Changes are made on a draft and take effect only when you activate it. Active now: v${active.version} from ${monthName(active.effective_from)}.`
            : 'This company has no TPSC setup yet. Start from the concept-note default, a template, or another company.'}
        </p>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        {active && (
          <button type="button" disabled={busy} onClick={() => onStart('active')}
            className="rounded-xl border border-[var(--border)] bg-[var(--input-bg)] p-4 text-left hover:border-[var(--accent-indigo)] disabled:opacity-50">
            <FilePlus2 size={18} className="text-[var(--accent-indigo)]" />
            <p className="mt-2 text-[13px] font-black">Edit the current setup</p>
            <p className="text-[11.5px] text-[var(--text-muted)]">A copy of v{active.version} to change.</p>
          </button>
        )}
        <div className="rounded-xl border border-[var(--border)] bg-[var(--input-bg)] p-4 space-y-2">
          <LayoutTemplate size={18} className="text-[var(--accent-indigo)]" />
          <p className="text-[13px] font-black">From a template</p>
          <select className={`${FIELD} w-full`} value={tpl} onChange={(e) => setTpl(e.target.value)} aria-label="Template">
            {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
          <button type="button" className={BTN} disabled={busy} onClick={() => onStart('template', tpl)}>Use template</button>
        </div>
        {staff && (
          <div className="rounded-xl border border-[var(--border)] bg-[var(--input-bg)] p-4 space-y-2">
            <Copy size={18} className="text-[var(--accent-indigo)]" />
            <p className="text-[13px] font-black">Same as another company</p>
            <CompanyPicker value={source} onChange={setSource} className="w-full" />
            <button type="button" className={BTN} disabled={busy || !source || source === companyId}
              onClick={() => onStart('copy', source)}>Copy its setup</button>
          </div>
        )}
      </div>
    </div>
  );
};

// Mounted only while open, so every opening starts from a fresh month and note.
const ActivateModal = ({ onClose, onConfirm, busy, validation, minMonth, defaultMonth, activeFrom }) => {
  const [month, setMonth] = useState(defaultMonth);
  const [note, setNote] = useState('');
  return (
    <Modal isOpen onClose={onClose} title="Activate this draft">
      <div className="space-y-4">
        <div className="space-y-1">
          <Field label="Applies from" tip="activate.from">
            <input type="month" className={`${FIELD} w-full`} value={month} min={minMonth || undefined} onChange={(e) => setMonth(e.target.value)} />
          </Field>
          <span className="block text-[11px] text-[var(--text-muted)]">
            Months before keep {activeFrom ? `the version active from ${monthName(activeFrom)}` : 'no setup'}. Published months never change.
          </span>
        </div>
        <Field label="Note (optional)" tip="activate.note">
          <input className={`${FIELD} w-full`} value={note} maxLength={500} placeholder="What changed and why"
            onChange={(e) => setNote(e.target.value)} />
        </Field>
        {validation?.warnings?.length > 0 && <ValidationPanel validation={{ errors: [], warnings: validation.warnings }} />}
        <div className="flex justify-end gap-2">
          <button type="button" className={BTN} onClick={onClose}>Cancel</button>
          <button type="button" className={BTN_PRIMARY} disabled={busy || !month} onClick={() => onConfirm(month, note)}>
            <Rocket size={14} /> {busy ? 'Activating…' : `Activate from ${monthName(month)}`}
          </button>
        </div>
      </div>
    </Modal>
  );
};

const TpscSetup = () => {
  const { user } = useAuth();
  const { showSuccess, showError } = useNotification();
  const staff = isStaffAdmin(user);
  const [companyId, setCompanyId] = useState('');
  const cid = staff ? companyId : undefined;
  const { access, loading: accessLoading } = useTpscAccess(staff ? companyId : undefined);

  const [active, setActive] = useState(null);
  const [saved, setSaved] = useState(null);      // the draft as last saved on the server
  const [draft, setDraft] = useState(null);      // the draft being edited
  const [validation, setValidation] = useState(null);
  const [versions, setVersions] = useState([]);
  const [departments, setDepartments] = useState([]);
  const [people, setPeople] = useState([]);
  const [templates, setTemplates] = useState([]);
  const [lastPublished, setLastPublished] = useState(null);
  const [tab, setTab] = useState('verticals');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState([]);
  const [activating, setActivating] = useState(false);
  const [unmatched, setUnmatched] = useState([]);

  const ready = !staff || !!companyId;
  const dirty = useMemo(() => !!draft && !!saved && structureOf(draft) !== structureOf(saved), [draft, saved]);

  const applyDraft = (payload) => {
    setSaved(payload?.draft || null);
    setDraft(payload?.draft || null);
    setValidation(payload?.validation || null);
  };

  const load = useCallback(async () => {
    if (!ready || !access.can_configure) return;
    setLoading(true); setProblems([]);
    try {
      const [cfg, dr, ver, dep, ppl, tpl, per] = await Promise.all([
        getTpscConfig(cid), getTpscDraft(cid), getTpscVersions(cid), getTpscDepartments(cid),
        getTpscPeople(cid), getTpscTemplates(cid), getTpscPeriods(cid),
      ]);
      setActive(cfg.data?.config || null);
      applyDraft(dr.data);
      setVersions(ver.data?.versions || []);
      setDepartments(dep.data?.departments || []);
      setPeople(ppl.data?.people || []);
      setTemplates(tpl.data?.templates || []);
      const published = (per.data?.periods || []).filter((p) => p.status === 'published').map((p) => p.period).sort();
      setLastPublished(published.length ? published[published.length - 1] : null);
    } catch (e) {
      showError(errText(e, 'Could not load the TPSC setup.'));
    } finally {
      setLoading(false);
    }
  }, [ready, access.can_configure, cid, showError]);
  useEffect(() => { load(); }, [load]);

  // Leaving with unsaved edits asks first.
  useEffect(() => {
    if (!dirty) return undefined;
    const h = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', h);
    return () => window.removeEventListener('beforeunload', h);
  }, [dirty]);

  const run = async (fn, okMsg) => {
    setBusy(true); setProblems([]);
    try {
      const r = await fn();
      if (okMsg) showSuccess(okMsg);
      return r;
    } catch (e) {
      showError(errText(e));
      setProblems(errList(e));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const start = async (kind, arg) => {
    const r = await run(() => (kind === 'template' ? applyTpscTemplate({ template_id: arg }, cid)
      : kind === 'copy' ? copyTpscFrom({ source_company_id: arg }, cid)
        : newTpscDraft({ source: 'active' }, cid)), 'Draft started.');
    if (r) {
      applyDraft(r.data);
      setUnmatched(r.data?.unmatched_departments || []);
      setTab('verticals');
      getTpscVersions(cid).then(({ data }) => setVersions(data?.versions || [])).catch(() => {});
    }
  };

  const save = async () => {
    const r = await run(() => saveTpscDraft(toPayload(draft, draft.note, saved?.updated_at), cid), 'Draft saved.');
    if (r) applyDraft(r.data);
  };

  const validate = async () => {
    if (dirty) { await save(); return; }
    const r = await run(() => validateTpscDraft(cid));
    if (r) setValidation(r.data);
  };

  const discard = async () => {
    if (!window.confirm('Discard this draft and every change in it?')) return;
    const r = await run(() => discardTpscDraft(cid), 'Draft discarded.');
    if (r) { applyDraft(null); setUnmatched([]); load(); }
  };

  const activate = async (month, note) => {
    const r = await run(() => activateTpscDraft({ effective_from: month, note: note || null }, cid),
      `Setup active from ${monthName(month)}.`);
    if (r) { setActivating(false); setUnmatched([]); load(); }
  };

  const saveAsTemplate = async () => {
    const name = window.prompt('Template name');
    if (!name || !name.trim()) return;
    const r = await run(() => createTpscTemplate({ name: name.trim(), source_company_id: companyId }), 'Template saved.');
    if (r) getTpscTemplates(cid).then(({ data }) => setTemplates(data?.templates || [])).catch(() => {});
  };

  // The earliest month a draft may take effect from — the same rule the server enforces: after
  // the last published month and not before the active version's own month. Past months are
  // allowed (backfilling history, e.g. the client's Jun–Sep sheet); without any floor the picker
  // simply opens on the current month.
  const minMonth = (() => {
    const floors = [];
    if (lastPublished) floors.push(addMonths(lastPublished, 1));
    if (active?.effective_from) floors.push(active.effective_from);
    return floors.sort().pop() || '';
  })();
  const defaultMonth = minMonth && minMonth > currentPeriod() ? minMonth : currentPeriod();

  const counts = draft ? {
    verticals: (draft.verticals || []).length, metrics: (draft.metrics || []).length, nodes: (draft.nodes || []).length,
  } : {};

  return (
    <div className="space-y-5">
      <DashboardHero icon={SlidersHorizontal} title="TPSC Setup" subtitle="Verticals, metrics, score tree and rules — versioned per company">
        <HelpLauncher page="setup" />
        {ready && access.can_configure && <HeroButton icon={RefreshCw} onClick={load}>Refresh</HeroButton>}
        {draft && <HeroButton icon={Save} onClick={save}>{busy ? 'Saving…' : dirty ? 'Save draft *' : 'Save draft'}</HeroButton>}
      </DashboardHero>

      <CompanyBar staff={staff} value={companyId} onChange={(v) => { setCompanyId(v); applyDraft(null); }} />
      {staff && !companyId && <Notice>Pick a company to set up its TPSC.</Notice>}
      {ready && !accessLoading && !access.can_configure && (
        <Notice tone="warn">{access.reason || 'The TPSC setup of your company is managed by Sparsh admins.'}</Notice>
      )}
      {loading && <p className="text-[12.5px] font-bold text-[var(--text-muted)]">Loading…</p>}
      {problems.length > 0 && (
        <Notice tone="error"><ul className="list-disc pl-4 space-y-0.5">{problems.map((p) => <li key={String(p)}>{String(p)}</li>)}</ul></Notice>
      )}

      {ready && access.can_configure && !loading && (
        <>
          <PageGuide page="setup" current={setupGuideStep({ hasDraft: !!draft, tab })} />
          <div className={`${CARD} p-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-[12.5px]`}>
            <span><b>Active:</b> {active ? `v${active.version} from ${monthName(active.effective_from)}` : 'none yet'}</span>
            <span><b>Draft:</b> {draft ? `v${draft.version}${dirty ? ' (unsaved changes)' : ''} · saved ${dateTime(saved?.updated_at)}` : 'none'}</span>
            {lastPublished && <span><b>Last published month:</b> {monthName(lastPublished)}</span>}
            {staff && active && <button type="button" className={`${BTN} ml-auto`} onClick={saveAsTemplate}><LayoutTemplate size={13} /> Save active setup as template</button>}
          </div>

          {!draft && (
            <StartDraft active={active} templates={templates} staff={staff} companyId={companyId} busy={busy} onStart={start} />
          )}

          {draft && (
            <>
              {unmatched.length > 0 && (
                <Notice tone="warn">
                  These departments do not exist in this company and were left out: <b>{unmatched.join(', ')}</b>.
                  Add them in HRMS ▸ Departments or pick other departments on the Verticals tab.
                </Notice>
              )}
              <ValidationPanel validation={dirty ? null : validation} />
              {dirty && <Notice tone="warn">You have unsaved changes. Save the draft to check it again.</Notice>}

              <Tabs value={tab} onChange={setTab} tabs={[
                ['verticals', 'Verticals', counts.verticals], ['metrics', 'Metrics', counts.metrics],
                ['tree', 'Score tree', counts.nodes], ['rules', 'Rules'], ['versions', 'Versions', versions.length],
              ]} />

              {tab === 'verticals' && <VerticalsTab draft={draft} setDraft={setDraft} departments={departments} />}
              {tab === 'metrics' && <MetricsTab draft={draft} setDraft={setDraft} departments={departments} people={people} />}
              {tab === 'tree' && <TreeTab draft={draft} setDraft={setDraft} />}
              {tab === 'rules' && <RulesTab draft={draft} setDraft={setDraft} staff={staff} />}
              {tab === 'versions' && <VersionsTab versions={versions} />}

              <div className="flex flex-wrap justify-end gap-2">
                <button type="button" className={BTN} disabled={busy} onClick={discard}><Trash2 size={13} /> Discard draft</button>
                <button type="button" className={BTN} disabled={busy} onClick={validate}><CheckCircle2 size={13} /> Check</button>
                <button type="button" className={BTN} disabled={busy || !dirty} onClick={save}><Save size={13} /> Save draft</button>
                <button type="button" className={BTN_PRIMARY} disabled={busy || dirty || !validation?.valid}
                  title={dirty ? 'Save first' : !validation?.valid ? 'Fix the problems first' : ''}
                  onClick={() => setActivating(true)}><Rocket size={14} /> Activate…</button>
              </div>
            </>
          )}

          {!draft && versions.length > 0 && <VersionsTab versions={versions} />}
        </>
      )}

      {activating && (
        <ActivateModal onClose={() => setActivating(false)} onConfirm={activate} busy={busy}
          validation={validation} minMonth={minMonth} defaultMonth={defaultMonth} activeFrom={active?.effective_from} />
      )}
    </div>
  );
};

export default TpscSetup;
