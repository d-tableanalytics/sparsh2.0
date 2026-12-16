import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Trophy, RefreshCw, FileSpreadsheet, FileText, TrendingUp } from 'lucide-react';
import { DashboardHero, HeroButton, KpiTile, Section } from '../tpms/common/dashboardKit';
import { useAuth } from '../../context/AuthContext';
import { useNotification } from '../../context/NotificationContext';
import { downloadTpscExport, getTpscScorecard } from '../../services/tpscApi';
import {
  BTN, CARD, FIELD, addMonths, currentPeriod, errText, fmt, isStaffAdmin, monthName, saveBlob, useTpscAccess,
} from './tpscKit';
import { CompanyBar, Notice, Tabs } from './TpscBits';
import { HelpLauncher, InfoTip, PageGuide } from './TpscHelp.jsx';
import TrendChart from './scorecard/TrendChart';
import SheetTable from './scorecard/SheetTable';
import {
  exportPdf, resultsFor, rowsOf, scoreFor, trendData, verticalsOf, withResults,
} from './scorecard/scoreKit';

/* ─────────────────────────────────────────────────────────────
   TPSC ▸ Scorecard. Company and vertical scorecards month by month, as the client's
   workbook reads, with the trend. Published months come from their frozen snapshot.
   ───────────────────────────────────────────────────────────── */

const toneOf = (score, bands) => {
  if (score === null || score === undefined) return 'plain';
  const top = [...(bands || [])].sort((a, b) => b.min - a.min)[0];
  if (top && score >= top.min) return 'green';
  return score >= 60 ? 'blue' : 'red';
};

const TpscScorecard = () => {
  const { user } = useAuth();
  const { showError } = useNotification();
  const staff = isStaffAdmin(user);
  const [companyId, setCompanyId] = useState('');
  const cid = staff ? companyId : undefined;
  const { access, loading: accessLoading } = useTpscAccess(staff ? companyId : undefined);
  const ready = !staff || !!companyId;

  const [end, setEnd] = useState(currentPeriod());
  const [start, setStart] = useState(addMonths(currentPeriod(), -5));
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState('company');
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    if (!ready || !access.can_view || start > end) return;
    setLoading(true);
    try {
      const { data: d } = await getTpscScorecard({ start, end, companyId: cid });
      setData(d);
    } catch (e) {
      showError(errText(e, 'Could not load the scorecard.'));
      setData(null);
    } finally {
      setLoading(false);
    }
  }, [ready, access.can_view, start, end, cid, showError]);
  useEffect(() => { load(); }, [load]);

  const months = useMemo(() => withResults(data?.months), [data]);
  const verticals = useMemo(() => verticalsOf(data?.months), [data]);
  const rows = useMemo(() => rowsOf(data?.months), [data]);
  const hasCompany = months.some((m) => m.result.company);
  const activeTab = tab === 'company' && !hasCompany ? (verticals[0]?.id || 'company')
    : (tab !== 'company' && !verticals.some((v) => v.id === tab) ? (hasCompany ? 'company' : verticals[0]?.id) : tab);
  const tabName = activeTab === 'company' ? 'Company' : (verticals.find((v) => v.id === activeTab)?.code || '');

  const latest = months[months.length - 1];
  const prev = months[months.length - 2];
  const root = latest?.result?.root;
  const bands = latest?.result?.bands || [];
  // The top band (e.g. ≥ 85 Excellent) as the chart's reference line.
  const threshold = [...bands].sort((a, b) => b.min - a.min)[0] || null;
  const now = scoreFor(latest, activeTab);
  const before = scoreFor(prev, activeTab);
  const change = now?.score !== null && now?.score !== undefined && before?.score !== null && before?.score !== undefined
    ? Math.round((now.score - before.score) * 100) / 100 : null;
  const parts = rows.filter((r) => r.parent === root && r.kind === 'node');
  const latestResults = resultsFor(latest, activeTab) || {};

  const setPreset = (n) => { setEnd(currentPeriod()); setStart(addMonths(currentPeriod(), -(n - 1))); };

  const excel = async () => {
    setBusy(true);
    try {
      const { data: blob } = await downloadTpscExport({ start, end, companyId: cid });
      saveBlob(blob, `TPSC_${start}${start !== end ? `_to_${end}` : ''}.xlsx`);
    } catch (e) {
      showError(errText(e, 'Could not export.'));
    } finally {
      setBusy(false);
    }
  };

  const pdf = async () => {
    setBusy(true);
    try {
      await exportPdf({
        title: `TPSC — ${tabName}`, subtitle: `${monthName(start)} to ${monthName(end)}`, months, rows, tab: activeTab,
      });
    } catch (e) {
      showError(errText(e, 'Could not create the PDF.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-5">
      <DashboardHero icon={Trophy} title="Team Productivity Score Card" highlight={tabName || undefined}
        subtitle={`${monthName(start)} – ${monthName(end)}`}>
        <HelpLauncher page="scorecard" />
        {ready && access.can_view && <HeroButton icon={RefreshCw} onClick={load}>Refresh</HeroButton>}
        {months.length > 0 && <HeroButton icon={FileSpreadsheet} onClick={excel}>{busy ? 'Working…' : 'Excel'}</HeroButton>}
        {months.length > 0 && <HeroButton icon={FileText} onClick={pdf}>PDF</HeroButton>}
      </DashboardHero>

      <CompanyBar staff={staff} value={companyId} onChange={(v) => { setCompanyId(v); setData(null); }} />
      {staff && !companyId && <Notice>Pick a company.</Notice>}
      {ready && !accessLoading && !access.can_view && (
        <Notice tone="warn">{access.reason || 'You do not have access to the TPSC scorecard.'}</Notice>
      )}

      {ready && access.can_view && (
        <>
          <PageGuide page="scorecard" />
          <div className={`${CARD} p-3 flex flex-wrap items-center gap-2`}>
            <span className="text-[12px] font-black uppercase tracking-wide text-[var(--text-muted)]">From</span>
            <input type="month" className={FIELD} value={start} max={end} onChange={(e) => e.target.value && setStart(e.target.value)} aria-label="From month" />
            <span className="text-[12px] font-black uppercase tracking-wide text-[var(--text-muted)]">to</span>
            <input type="month" className={FIELD} value={end} min={start} onChange={(e) => e.target.value && setEnd(e.target.value)} aria-label="To month" />
            {[3, 6, 12].map((n) => <button key={n} type="button" className={BTN} onClick={() => setPreset(n)}>Last {n}</button>)}
            <InfoTip id="score.range" label="Months" />
          </div>
          {start > end && <Notice tone="warn">The start month is after the end month.</Notice>}
          {loading && <p className="text-[12.5px] font-bold text-[var(--text-muted)]">Loading…</p>}

          {!loading && data && !months.length && (
            <Notice>No TPSC scores in this range yet. Values are entered in TPSC ▸ Data Entry once a setup is active.</Notice>
          )}

          {months.length > 0 && (
            <>
              <Tabs value={activeTab} onChange={setTab} tabs={[
                ...(hasCompany ? [['company', 'Company']] : []),
                ...verticals.map((v) => [v.id, v.code]),
              ]} />

              <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                <KpiTile value={fmt(now?.score)} label={`${tabName} TPSC — ${monthName(latest.period)}`}
                  sub={now?.band || (latest.provisional ? 'Provisional' : `Published r${latest.revision}`)}
                  tone={toneOf(now?.score, bands)} icon={Trophy} />
                <KpiTile value={change === null ? '—' : `${change > 0 ? '+' : ''}${change}`} label="Change vs previous month"
                  sub={prev ? monthName(prev.period) : 'no earlier month'} tone={change === null ? 'plain' : change >= 0 ? 'green' : 'red'}
                  icon={TrendingUp} />
                {parts.slice(0, 2).map((p) => (
                  <KpiTile key={p.key} value={latestResults[p.key]?.status === 'ok' ? fmt(latestResults[p.key].value) : 'NA'}
                    label={p.label} sub={latestResults[p.key]?.expected ? `${latestResults[p.key].available} of ${latestResults[p.key].expected} inputs` : ''}
                    tone="plain" />
                ))}
              </div>

              <Section title="Trend" subtitle="Final score by month" icon={TrendingUp}>
                <div className="p-4">
                  {months.length >= 2
                    ? <TrendChart data={trendData(data.months, verticals, hasCompany)} verticals={verticals} showCompany={hasCompany} threshold={threshold} />
                    : <p className="text-[12.5px] text-[var(--text-muted)]">The trend appears once two months have scores.</p>}
                </div>
              </Section>

              <SheetTable months={months} rows={rows} tab={activeTab} root={root} />
            </>
          )}
        </>
      )}
    </div>
  );
};

export default TpscScorecard;
