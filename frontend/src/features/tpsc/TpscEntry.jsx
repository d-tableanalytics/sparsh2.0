import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ClipboardEdit, RefreshCw, Save, Zap, Download, Upload, Rocket, Unlock, ChevronLeft, ChevronRight,
} from 'lucide-react';
import { DashboardHero, HeroButton, KpiTile } from '../tpms/common/dashboardKit';
import { useAuth } from '../../context/AuthContext';
import { useNotification } from '../../context/NotificationContext';
import {
  downloadTpscTemplate, getTpscEntries, publishTpscPeriod, reopenTpscPeriod, saveTpscEntries, syncTpscEntries,
} from '../../services/tpscApi';
import {
  BTN, BTN_PRIMARY, CARD, FIELD, addMonths, currentPeriod, dateTime, errList, errText, isStaffAdmin, monthName,
  saveBlob, useTpscAccess,
} from './tpscKit';
import { Chip, CompanyBar, Notice } from './TpscBits';
import { HelpLauncher, InfoTip, PageGuide } from './TpscHelp.jsx';
import { entryGuideStep } from './tpscHelpText.js';
import EntryGrid from './entry/EntryGrid';
import { ImportModal, PublishModal, ReopenModal } from './entry/EntryModals';
import { cellKey, differs, indexCells, pendingRequired } from './entry/entryKit';

/* ─────────────────────────────────────────────────────────────
   TPSC ▸ Data Entry. One month at a time: type manual values, refresh module values,
   override them with a reason, import from Excel, then publish (freeze) the month.
   ───────────────────────────────────────────────────────────── */

const TpscEntry = () => {
  const { user } = useAuth();
  const { showSuccess, showError } = useNotification();
  const staff = isStaffAdmin(user);
  const [companyId, setCompanyId] = useState('');
  const cid = staff ? companyId : undefined;
  const { access, loading: accessLoading } = useTpscAccess(staff ? companyId : undefined);
  const ready = !staff || !!companyId;

  const [period, setPeriod] = useState(currentPeriod());
  const [grid, setGrid] = useState(null);
  const [edits, setEdits] = useState({});
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState([]);
  const [warnings, setWarnings] = useState([]);
  const [dialog, setDialog] = useState(null); // 'import' | 'publish' | 'reopen'

  const server = useMemo(() => indexCells(grid), [grid]);
  const cells = useMemo(() => {
    const out = { ...server };
    Object.entries(edits).forEach(([k, patch]) => { out[k] = { ...server[k], ...patch }; });
    return out;
  }, [server, edits]);
  const changed = useMemo(() => Object.keys(edits).filter((k) => differs(server[k], cells[k])), [edits, server, cells]);
  const dirty = changed.length > 0;
  const locked = grid?.period_status?.status === 'published';
  const leader = access.is_staff || access.is_md;

  const load = useCallback(async () => {
    if (!ready || !access.can_view) return;
    setLoading(true); setProblems([]); setWarnings([]);
    try {
      const { data } = await getTpscEntries(period, cid);
      setGrid(data);
      setEdits({});
    } catch (e) {
      showError(errText(e, 'Could not load the values.'));
      setGrid(null);
    } finally {
      setLoading(false);
    }
  }, [ready, access.can_view, period, cid, showError]);
  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (!dirty) return undefined;
    const h = (e) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', h);
    return () => window.removeEventListener('beforeunload', h);
  }, [dirty]);

  const goMonth = (p) => {
    if (dirty && !window.confirm('Discard your unsaved values?')) return;
    setPeriod(p);
  };

  const onChange = (vid, mk, patch) => setEdits((e) => ({ ...e, [cellKey(vid, mk)]: { ...(e[cellKey(vid, mk)] || {}), ...patch } }));

  const run = async (fn) => {
    setBusy(true); setProblems([]);
    try {
      return await fn();
    } catch (e) {
      showError(errText(e));
      setProblems(errList(e).map((x) => (typeof x === 'string' ? x : `${x.metric} — ${x.vertical}`)));
      return null;
    } finally {
      setBusy(false);
    }
  };

  const save = async () => {
    const payload = changed.map((k) => {
      const c = cells[k];
      return {
        vertical_id: c.vertical_id || null, metric_key: c.metric_key,
        value: c.status === 'ok' ? c.value : null, status: c.status || 'pending',
        note: c.note || null, expected_updated_at: server[k]?.updated_at || null,
      };
    });
    const r = await run(() => saveTpscEntries({ period, cells: payload }, cid));
    if (r) {
      showSuccess(`${r.data.saved} value${r.data.saved === 1 ? '' : 's'} saved.`);
      setWarnings(r.data.warnings || []);
      await load();
      setWarnings(r.data.warnings || []);
    }
  };

  const sync = async () => {
    if (dirty && !window.confirm('Refreshing reloads the grid and discards your unsaved values. Continue?')) return;
    const r = await run(() => syncTpscEntries(period, cid));
    if (r) {
      const t = r.data.totals;
      const failed = (r.data.metrics || []).filter((m) => m.error);
      showSuccess(`Refreshed: ${t.ok} with a value, ${t.pending} waiting, ${t.na} NA${t.overrides_kept ? `, ${t.overrides_kept} overrides kept` : ''}.`);
      if (failed.length) setProblems(failed.map((m) => `${m.metric_key}: ${m.error}`));
      load();
    }
  };

  const template = async () => {
    const r = await run(() => downloadTpscTemplate(period, cid));
    if (r) saveBlob(r.data, `TPSC_values_${period}.xlsx`);
  };

  const publish = async (body) => {
    const r = await run(() => publishTpscPeriod(period, body, cid));
    if (r) {
      showSuccess(`${monthName(period)} published (revision ${r.data.revision}). Company score ${r.data.company_score ?? '—'}.`);
      setDialog(null); load();
    }
  };

  const reopen = async (reason) => {
    const r = await run(() => reopenTpscPeriod(period, { reason }, cid));
    if (r) { showSuccess(`${monthName(period)} reopened.`); setDialog(null); load(); }
  };

  const missing = grid ? pendingRequired(grid, cells) : [];
  const s = grid?.summary || {};
  const labels = grid ? {
    verticals: Object.fromEntries((grid.verticals || []).map((v) => [v.id, v.code || v.name])),
    metrics: Object.fromEntries((grid.metrics || []).map((m) => [m.key, m.label])),
  } : {};

  return (
    <div className="space-y-5">
      <DashboardHero icon={ClipboardEdit} title="TPSC Data Entry" highlight={monthName(period)}
        subtitle="Enter, refresh and publish the month's values">
        <HelpLauncher page="entry" />
        {ready && access.can_view && <HeroButton icon={RefreshCw} onClick={load}>Reload</HeroButton>}
        {dirty && <HeroButton icon={Save} onClick={save}>{busy ? 'Saving…' : `Save ${changed.length}`}</HeroButton>}
      </DashboardHero>

      <CompanyBar staff={staff} value={companyId} onChange={(v) => { setCompanyId(v); setGrid(null); setEdits({}); }} />
      {staff && !companyId && <Notice>Pick a company.</Notice>}
      {ready && !accessLoading && !access.can_view && (
        <Notice tone="warn">{access.reason || 'You have no TPSC values to enter or view.'}</Notice>
      )}

      {ready && access.can_view && (
        <>
          <PageGuide page="entry"
            current={entryGuideStep({ hasSetup: !!grid?.config_version, locked, dirty, missing: missing.length })} />
          <div className={`${CARD} p-3 flex flex-wrap items-center gap-2`}>
            <button type="button" className={BTN} aria-label="Previous month" onClick={() => goMonth(addMonths(period, -1))}><ChevronLeft size={14} /></button>
            <input type="month" className={FIELD} value={period} onChange={(e) => e.target.value && goMonth(e.target.value)} aria-label="Month" />
            <button type="button" className={BTN} aria-label="Next month" onClick={() => goMonth(addMonths(period, 1))}><ChevronRight size={14} /></button>
            <InfoTip id="entry.month" label="Month" />
            {grid && (
              <span className="inline-flex items-center gap-1">
                {locked
                  ? <Chip tone="green">Published · revision {grid.period_status.revision} · {dateTime(grid.period_status.published_at)}</Chip>
                  : <Chip tone="indigo">Open</Chip>}
                <InfoTip id="entry.status" label="Open or Published" />
              </span>
            )}
            {grid?.config_version && <Chip>Setup v{grid.config_version}</Chip>}
            <div className="ml-auto flex flex-wrap items-center gap-2">
              {leader && !locked && grid?.config_version && (
                <span className="inline-flex items-center gap-1">
                  <button type="button" className={BTN} disabled={busy} onClick={sync}><Zap size={13} /> Refresh from modules</button>
                  <InfoTip id="entry.refresh" label="Refresh from modules" />
                </span>
              )}
              {access.can_enter && !locked && grid?.config_version && (
                <>
                  <button type="button" className={BTN} disabled={busy} onClick={template}><Download size={13} /> Excel template</button>
                  <button type="button" className={BTN} disabled={busy || dirty} onClick={() => setDialog('import')}><Upload size={13} /> Import</button>
                </>
              )}
              {access.can_publish && grid?.config_version && (locked
                ? <button type="button" className={BTN} disabled={busy} onClick={() => setDialog('reopen')}><Unlock size={13} /> Reopen</button>
                : <button type="button" className={BTN_PRIMARY} disabled={busy || dirty} title={dirty ? 'Save first' : ''}
                  onClick={() => setDialog('publish')}><Rocket size={14} /> Publish month</button>)}
            </div>
          </div>

          {loading && <p className="text-[12.5px] font-bold text-[var(--text-muted)]">Loading…</p>}
          {problems.length > 0 && (
            <Notice tone="error"><b>Please fix these first</b><ul className="mt-1 list-disc pl-4 space-y-0.5">{problems.map((p) => <li key={p}>{p}</li>)}</ul></Notice>
          )}
          {warnings.length > 0 && <Notice tone="warn"><ul className="list-disc pl-4">{warnings.map((w) => <li key={w}>{w}</li>)}</ul></Notice>}

          {grid && !grid.config_version && (
            <Notice tone="warn">{grid.message || 'No TPSC setup governs this month.'} {access.can_configure ? 'Activate a setup from this month in TPSC ▸ Setup.' : ''}</Notice>
          )}

          {grid?.config_version && (
            <>
              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <KpiTile value={s.filled ?? 0} label="With a value" sub={`of ${s.cells ?? 0}`} tone="green" />
                <KpiTile value={s.na ?? 0} label="NA" sub="no score this month" tone="plain" />
                <KpiTile value={s.pending ?? 0} label="Not entered" tone="yellow" />
                <KpiTile value={missing.length} label="Required, still empty" sub="needed to publish" tone={missing.length ? 'red' : 'green'} />
              </div>
              {dirty && <Notice tone="warn">{changed.length} unsaved change{changed.length > 1 ? 's' : ''}. <button type="button" className="font-black underline" onClick={save}>Save now</button></Notice>}
              {!grid.metrics?.length && <Notice>No metrics are assigned to you.</Notice>}
              <EntryGrid grid={grid} cells={cells} onChange={onChange} locked={locked} />
            </>
          )}
        </>
      )}

      {dialog === 'import' && (
        <ImportModal companyId={cid} labels={labels} onClose={() => setDialog(null)}
          onDone={(d) => { showSuccess(`${d.saved} value${d.saved === 1 ? '' : 's'} imported.`); setDialog(null); load(); }} />
      )}
      {dialog === 'publish' && <PublishModal period={period} missing={missing} busy={busy} onClose={() => setDialog(null)} onConfirm={publish} />}
      {dialog === 'reopen' && <ReopenModal period={period} busy={busy} onClose={() => setDialog(null)} onConfirm={reopen} />}
    </div>
  );
};

export default TpscEntry;
