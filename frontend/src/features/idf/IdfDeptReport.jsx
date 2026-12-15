import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import {
  Building2, ArrowLeft, Download, RefreshCw, AlertTriangle, ThumbsUp, Wrench, MessageSquare, Compass,
  ShieldHalf, Lock, Send, ArrowRight, MessageSquareReply, CheckCircle2, ChevronDown, FileText, FileSpreadsheet,
  FileDown, EyeOff,
} from 'lucide-react';
import {
  LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, ReferenceArea, CartesianGrid,
} from 'recharts';
import { useAuth } from '../../context/AuthContext';
import { useNotification } from '../../context/NotificationContext';
import { getIdfDeptReport, getIdfDeptReportOptions, downloadIdfDeptReport } from '../../services/idfApi';
import { BAND_STYLE, CARD, FIELD, bandOf, monthLabel, pctText, day, saveBlob, isStaffAdmin } from './idfKit';
import { BandChip, StatusChip, CompanyPicker } from './IdfBits';

/* ─────────────────────────────────────────────────────────────
   Inter-Departmental Feedback ▸ Department Report — one department's full results.

   MD / Sparsh Admin: any department (opened from the dashboard or Department Reports), with a
   department picker. HOD: "My Department Report" — their own department only, completed
   cycles only. The server sends only what the caller may see: an HOD never sees who rated
   them ("Department A/B…", or no rater-by-rater table below 3 raters); rank and "feedback we
   gave" may be off (Setup ▸ Department report). Downloads: PDF, Excel, CSV of the same report.
   URL: /idf/department/:deptId?cycle=<id>&company=<id, Sparsh Admin only>
   ───────────────────────────────────────────────────────────── */

const FORMATS = [
  ['pdf', 'PDF', 'Print-ready report', FileText],
  ['xlsx', 'Excel', 'One sheet per section, numbers you can work with', FileSpreadsheet],
  ['csv', 'CSV', 'Plain table file, opens anywhere', FileDown],
];

// "Planning · Coordination & Ownership", or "All parameters equal".
const extremes = (names, allEqual) => (allEqual ? 'All parameters equal' : (names || []).join(' · ') || '—');
const pts = (total, max) => (total == null ? '—' : `${total}/${max}`);

// Weakest / strongest cell of the rater table: short names (as in the column headers), full on hover.
const ExtCell = ({ names, allEqual, bold }) => {
  const list = allEqual ? [] : (names || []).filter(Boolean);
  const full = allEqual ? 'All parameters equal' : list.join(', ') || '—';
  return (
    <td className={`px-2 py-1.5 text-[11px] leading-snug text-[var(--text-muted)] min-w-[88px] max-w-[150px] ${bold ? 'font-bold' : ''}`} title={full}>
      {allEqual ? 'All equal' : list.map((n) => n.split(' ')[0]).join(', ') || '—'}
    </td>
  );
};

const LBL = 'text-[10px] font-black uppercase tracking-wide text-[var(--text-muted)]';
const TH = 'px-2 py-2 text-[10px] font-black uppercase tracking-wide text-[var(--text-muted)] whitespace-nowrap';
const tone = (pct) => BAND_STYLE[bandOf(pct)] || null;
const qs = (o) => new URLSearchParams(Object.entries(o).filter(([, v]) => v)).toString();
const shortMonth = (p) => {
  const [y, m] = String(p || '').split('-').map(Number);
  return y && m ? new Date(y, m - 1, 1).toLocaleDateString(undefined, { month: 'short', year: '2-digit' }) : p;
};

const Tile = ({ label, value, sub, color, subColor, title }) => (
  <div className={`${CARD} min-w-0 px-3.5 py-2.5`} title={title}>
    <p className={`${LBL} truncate`}>{label}</p>
    <p className="text-[21px] leading-tight font-black tabular-nums truncate" style={{ color: color || 'var(--text-main)' }}>{value}</p>
    <p className="text-[11px] font-semibold truncate" style={{ color: subColor || 'var(--text-muted)' }}>{sub || ' '}</p>
  </div>
);

const Tag = ({ kind }) => (kind === 'strongest'
  ? <span className="rounded-full bg-[var(--accent-green-bg)] px-1.5 text-[10px] font-black text-[var(--accent-green)]">strongest</span>
  : <span className="rounded-full bg-[var(--accent-red-bg)] px-1.5 text-[10px] font-black text-[var(--accent-red)]">weakest</span>);

const Panel = ({ title, hint, children, className = '' }) => (
  <div className={`${CARD} overflow-hidden ${className}`}>
    <div className="flex items-center justify-between gap-2 border-b border-[var(--border)] px-4 py-2.5">
      <h3 className="text-[12.5px] font-black text-[var(--text-main)]">{title}</h3>
      {hint && <span className="text-[11px] font-semibold text-[var(--text-muted)]">{hint}</span>}
    </div>
    {children}
  </div>
);

const Pill = ({ pct, strong }) => {
  const t = tone(pct);
  return pct == null ? <span className="text-[11px] text-[var(--text-muted)]">—</span> : (
    <span className={`inline-block min-w-[48px] rounded-md px-1.5 py-0.5 text-center text-[11.5px] tabular-nums ${strong ? 'font-black' : 'font-bold'}`}
      style={{ color: t?.c, background: t?.bg }}>{pctText(pct)}</span>
  );
};

// One 1–5 rating, coloured by the band it would score (×20).
const RatingCell = ({ v }) => {
  const t = v == null ? null : tone(v * 20);
  return (
    <span className="inline-flex h-[26px] w-[30px] items-center justify-center rounded-md text-[12px] font-black"
      style={{ color: t?.c || 'var(--text-muted)', background: t?.bg || 'var(--input-bg)' }}>{v ?? '–'}</span>
  );
};

const Empty = ({ children }) => <p className="px-4 py-8 text-center text-[12px] text-[var(--text-muted)]">{children}</p>;

const TrendChart = ({ trend, name }) => {
  const data = trend.map((t) => ({ period: shortMonth(t.period), dept: t.pct, company: t.company_pct }));
  return (
    <div className="h-[230px] px-2 pt-3">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 14, right: 16, bottom: 0, left: -12 }}>
          <ReferenceArea y1={40} y2={60} fill="var(--accent-red)" fillOpacity={0.06} />
          <ReferenceArea y1={60} y2={80} fill="var(--accent-orange)" fillOpacity={0.06} />
          <ReferenceArea y1={80} y2={100} fill="var(--accent-green)" fillOpacity={0.06} />
          <CartesianGrid stroke="var(--border)" vertical={false} />
          <XAxis dataKey="period" tick={{ fontSize: 11, fill: 'var(--text-muted)' }} axisLine={false} tickLine={false} />
          <YAxis domain={[40, 100]} ticks={[40, 60, 80, 100]} tick={{ fontSize: 11, fill: 'var(--text-muted)' }} axisLine={false} tickLine={false} />
          <Tooltip formatter={(v, k) => [`${v}%`, k === 'dept' ? name : 'Company']}
            contentStyle={{ background: 'var(--bg-card)', border: '1px solid var(--border)', borderRadius: 10, fontSize: 12 }} />
          <Line dataKey="company" stroke="var(--text-muted)" strokeDasharray="5 4" strokeWidth={2} dot={false} connectNulls />
          <Line dataKey="dept" stroke="var(--accent-indigo)" strokeWidth={2.5} dot={{ r: 4 }} connectNulls
            label={{ position: 'top', fontSize: 11, fontWeight: 800, fill: 'var(--text-main)', formatter: (v) => (v == null ? '' : `${v}%`) }} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
};

const IdfDeptReport = () => {
  const { deptId } = useParams();
  const [sp, setSp] = useSearchParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const { showError } = useNotification();
  const staff = isStaffAdmin(user);
  const companyId = staff ? (sp.get('company') || '') : '';
  const cycleId = sp.get('cycle') || '';
  const [rep, setRep] = useState(null);
  const [noDept, setNoDept] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [tab, setTab] = useState('feedback');
  const [rater, setRater] = useState('all');
  const [downloading, setDownloading] = useState(null);
  // Download menu: its screen position (fixed), kept inside the window whatever the button's place.
  const [menu, setMenu] = useState(null);
  const MENU_W = 240;
  const toggleMenu = (e) => {
    if (menu) { setMenu(null); return; }
    const r = e.currentTarget.getBoundingClientRect();
    setMenu({ top: r.bottom + 6, left: Math.max(8, Math.min(r.right - MENU_W, window.innerWidth - MENU_W - 8)) });
  };
  useEffect(() => {
    if (!menu) return undefined;
    const close = () => setMenu(null);
    window.addEventListener('resize', close);
    window.addEventListener('scroll', close, true);
    return () => { window.removeEventListener('resize', close); window.removeEventListener('scroll', close, true); };
  }, [menu]);

  const open = useCallback((id, extra = {}) => {
    navigate(`/idf/department/${id}?${qs({ cycle: cycleId, company: companyId, ...extra })}`);
  }, [navigate, cycleId, companyId]);

  const load = useCallback(async () => {
    if (staff && !companyId) return;
    setLoading(true); setError(null);
    try {
      if (!deptId) {
        // /idf/department: open the default department (MD: lowest-scoring; HOD: their own).
        const { data } = await getIdfDeptReportOptions(companyId || undefined);
        if (data.default_department_id) {
          navigate(`/idf/department/${data.default_department_id}?${qs({ cycle: cycleId, company: companyId })}`, { replace: true });
        } else {
          setNoDept(true);
        }
        return;
      }
      const { data } = await getIdfDeptReport({ deptId, cycleId, companyId: companyId || undefined });
      setRep(data);
    } catch (e) {
      setError(e?.response?.data?.detail || 'Could not load the department report.');
      setRep(null);
    } finally {
      setLoading(false);
    }
  }, [staff, companyId, deptId, cycleId, navigate]);
  // Fetch on open / department / cycle / company change; state is set only after the request returns.
  useEffect(() => { load(); }, [load]);
  // A different department starts on its feedback, all raters.
  useEffect(() => { setTab('feedback'); setRater('all'); }, [deptId]);

  const hod = rep?.role === 'hod';
  const s = rep?.score;
  const c = rep?.company;
  const name = rep?.department?.name || '';
  const raterNames = useMemo(() => [...new Set((rep?.raters || []).map((r) => r.from))], [rep]);
  const pick = (arr) => (rater === 'all' ? arr : arr.filter((x) => x.from === rater));
  const openActions = (rep?.actions || []).filter((a) => a.status !== 'Closed').length;
  // Counted on the server (the rater rows may be withheld from an HOD).
  const hotIn = rep?.red_relationships ?? (rep?.raters || []).filter((r) => r.pct < 60).length;

  const download = async (format) => {
    setMenu(null);
    setDownloading(format);
    try {
      // The department and cycle on screen (not the URL, which may already point at the next one
      // while it loads); the server checks again that the caller may download it.
      const res = await downloadIdfDeptReport({ deptId: rep.department.id, cycleId: rep.cycle.id, companyId: companyId || undefined }, format);
      const safe = name.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'Department';
      saveBlob(res.data, `Department_Report_${safe}_${rep.cycle.period}.${format}`);
    } catch (e) {
      // A refused download comes back as a blob holding the server's JSON reason.
      let detail = null;
      try { detail = JSON.parse(await e?.response?.data?.text?.())?.detail; } catch { /* not JSON */ }
      showError(typeof detail === 'string' ? detail : 'Could not download the report.');
    } finally {
      setDownloading(null);
    }
  };

  const backToDashboard = () => navigate(`/idf/dashboard?${qs({ cycle: rep?.cycle?.id, company: companyId })}`);

  const header = (
    <div className="flex flex-wrap items-center gap-2.5">
      {!hod && rep && (
        <button type="button" onClick={backToDashboard} title="Back to the dashboard" aria-label="Back to the dashboard"
          className="p-2 rounded-lg border border-[var(--border)] text-[var(--text-muted)] hover:text-[var(--accent-indigo)] hover:bg-[var(--accent-indigo-bg)]">
          <ArrowLeft size={15} />
        </button>
      )}
      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl text-white"
        style={{ background: s ? BAND_STYLE[s.band]?.c : 'var(--accent-indigo)' }}><Building2 size={19} /></span>
      <div className="mr-auto min-w-0">
        <h1 className="text-[17px] font-black leading-tight text-[var(--text-main)]">{name ? `${name} — Department Report` : 'Department Report'}</h1>
        {rep?.cycle && (
          <p className="text-[11.5px] text-[var(--text-muted)]">
            {monthLabel(rep.cycle.period)}{rep.department.heads?.length ? ` · HOD ${rep.department.heads.join(', ')}` : ''}
            {` · rated by ${rep.raters_submitted} of ${rep.raters_total} departments`}
            {rep.pending_raters?.length ? ` (${rep.pending_raters.join(', ')} did not submit)`
              : rep.pending_count ? ` (${rep.pending_count} did not submit)` : ''}
          </p>
        )}
      </div>
      {staff && (
        <CompanyPicker value={companyId} className="w-full sm:w-56 font-bold"
          onChange={(v) => navigate(`/idf/department?${qs({ company: v })}`)} />
      )}
      {hod ? (
        <span className="inline-flex items-center gap-1.5 text-[11px] font-bold text-[var(--text-muted)]">
          <Lock size={12} /> Your department only · confidential
        </span>
      ) : rep?.departments?.length > 0 && (
        <select aria-label="Department" className={`${FIELD} w-full sm:w-44 font-bold`} value={deptId || ''} onChange={(e) => open(e.target.value)}>
          {rep.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      )}
      {hod && rep?.departments?.length > 1 && (
        <select aria-label="Department" className={`${FIELD} w-full sm:w-44 font-bold`} value={deptId || ''} onChange={(e) => open(e.target.value)}>
          {rep.departments.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      )}
      {rep?.cycles?.length > 0 && (
        <select aria-label="Feedback cycle" className={`${FIELD} w-full sm:w-56 font-bold`} value={rep.cycle?.id || ''}
          onChange={(e) => setSp(qs({ cycle: e.target.value, company: companyId }))}>
          {rep.cycles.map((cy) => (
            <option key={cy.id} value={cy.id}>{monthLabel(cy.period)} — {cy.status}{cy.source === 'import' ? ' (imported)' : ''}{cy.cycle_type === 'pulse' ? ' (pulse)' : ''}</option>
          ))}
        </select>
      )}
      <button type="button" onClick={load} title="Refresh" aria-label="Refresh"
        className="p-2 rounded-lg border border-[var(--border)] text-[var(--text-muted)] hover:text-[var(--accent-indigo)] hover:bg-[var(--accent-indigo-bg)]">
        <RefreshCw size={15} className={loading ? 'animate-spin' : ''} />
      </button>
      {rep?.rated && !rep.cycle?.provisional && (
        <div>
          <button type="button" onClick={toggleMenu} disabled={!!downloading}
            aria-haspopup="menu" aria-expanded={!!menu}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[var(--accent-indigo)] text-white text-[12px] font-black disabled:opacity-60">
            <Download size={13} /> {downloading ? 'Preparing…' : 'Download report'} <ChevronDown size={13} />
          </button>
          {menu && (
            <>
              <button type="button" aria-label="Close" className="fixed inset-0 z-[40] cursor-default" onClick={() => setMenu(null)} />
              <div role="menu" className={`${CARD} fixed z-[41] overflow-hidden p-1 shadow-xl`}
                style={{ top: menu.top, left: menu.left, width: MENU_W }}>
                {FORMATS.map((f) => {
                  const [fmt, label, hint, FmtIcon] = f;
                  return (
                    <button key={fmt} type="button" role="menuitem" onClick={() => download(fmt)}
                      className="flex w-full items-start gap-2.5 rounded-lg px-2.5 py-2 text-left hover:bg-[var(--input-bg)]">
                      <FmtIcon size={16} className="mt-0.5 shrink-0 text-[var(--accent-indigo)]" />
                      <span>
                        <span className="block text-[12.5px] font-black text-[var(--text-main)]">{label}</span>
                        <span className="block text-[11px] text-[var(--text-muted)]">{hint}</span>
                      </span>
                    </button>
                  );
                })}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );

  if (!rep?.cycle) {
    return (
      <div className="space-y-4">
        {header}
        {loading && !rep && <p className="text-[12.5px] font-bold text-[var(--text-muted)]">Loading…</p>}
        {error && <p className="text-[12.5px] font-bold text-[var(--accent-red)]">{error}</p>}
        {staff && !companyId && <div className={`${CARD} p-8 text-center text-[12.5px] text-[var(--text-muted)]`}>Choose a company to see its department reports.</div>}
        {noDept && <div className={`${CARD} p-8 text-center text-[12.5px] text-[var(--text-muted)]`}>No departments to show.</div>}
        {rep && !rep.cycle && <div className={`${CARD} p-8 text-center text-[12.5px] text-[var(--text-muted)]`}>{rep.message}</div>}
      </div>
    );
  }

  const given = rep.given;
  const fb = rep.feedback;
  const tabs = [
    ['feedback', 'What raters said', fb.strengths.length + fb.improvements.length + fb.comments.length],
    ['actions', 'Action plan', rep.actions.length],
    ['yousaid', 'You said, we did'],
  ];

  return (
    <div className="space-y-3">
      {header}
      {error && <p className="text-[12.5px] font-bold text-[var(--accent-red)]">{error}</p>}

      {rep.cycle.provisional && (
        <div className="flex items-center gap-2 rounded-lg border border-[var(--accent-yellow-border)] bg-[var(--accent-yellow-bg)] px-3 py-1.5 text-[12px] font-semibold text-[var(--accent-orange)]">
          <AlertTriangle size={14} className="shrink-0" /> Still collecting feedback: scores are provisional.
        </div>
      )}

      {!rep.rated ? (
        <div className={`${CARD} p-8 text-center text-[12.5px] text-[var(--text-muted)]`}>
          {name} was not reviewed in this cycle{rep.raters_total ? ' (no ratings received yet)' : ''}.
        </div>
      ) : (
        <>
          {/* Band: what it means and who acts */}
          <div className="flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-[12px]"
            style={{ borderColor: BAND_STYLE[s.band]?.c, background: BAND_STYLE[s.band]?.bg }}>
            {s.band === 'Green' ? <ThumbsUp size={16} className="mt-0.5 shrink-0" style={{ color: BAND_STYLE[s.band].c }} />
              : <AlertTriangle size={16} className="mt-0.5 shrink-0" style={{ color: BAND_STYLE[s.band].c }} />}
            <div className="min-w-0 text-[var(--text-main)]">
              <b style={{ color: BAND_STYLE[s.band]?.c }}>{s.category} · {s.stage}</b>
              <span className="text-[var(--text-muted)]"> · Led by {s.led_by} · {s.response_time}</span>
              <p className="mt-0.5 flex items-center gap-1.5"><Compass size={12} className="shrink-0 text-[var(--accent-indigo)]" />
                <span><b>Leadership focus:</b> {rep.leadership_focus || '—'}
                  {hotIn > 0 && s.band !== 'Red' && <b className="text-[var(--accent-red)]"> · {hotIn} rater relationship{hotIn > 1 ? 's' : ''} below 60% get the Red repair steps.</b>}</span></p>
            </div>
          </div>

          {/* Headline tiles */}
          <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-7 gap-2.5">
            <Tile label="Department score" value={pctText(s.pct)} color={BAND_STYLE[s.band]?.c}
              sub={s.change == null ? `${s.band} · ${s.stage}` : `${s.change >= 0 ? '▲ +' : '▼ '}${s.change} vs last · ${s.stage}`}
              subColor={s.change == null ? undefined : s.change >= 0 ? 'var(--accent-green)' : 'var(--accent-red)'} />
            {s.rank != null
              ? <Tile label="Rank" value={<>{s.rank} <span className="text-[13px] text-[var(--text-muted)]">of {s.rank_of}</span></>} sub={`company avg ${pctText(c.pct)}`} />
              : <Tile label="Company average" value={pctText(c.pct)} color={tone(c.pct)?.c}
                sub={`${s.pct - c.pct >= 0 ? '+' : ''}${(s.pct - c.pct).toFixed(1)} vs company`} />}
            <Tile label="Strongest parameter" value={pctText(s.strongest_param_pct)} color={tone(s.strongest_param_pct)?.c}
              sub={extremes(s.strongest_params || (s.strongest_param ? [s.strongest_param] : []), s.params_equal)}
              title={extremes(s.strongest_params, s.params_equal)} />
            <Tile label="Weakest parameter" value={pctText(s.weakest_param_pct)} color={tone(s.weakest_param_pct)?.c}
              sub={extremes(s.weakest_params || (s.weakest_param ? [s.weakest_param] : []), s.params_equal)}
              title={extremes(s.weakest_params, s.params_equal)} />
            {s.lowest_rater
              ? <Tile label="Lowest rater" value={pctText(s.lowest_rater_pct)} color={tone(s.lowest_rater_pct)?.c} sub={s.lowest_rater} />
              : <Tile label="Lowest rater" value="—" sub={rep.raters_hidden ? `shown from ${rep.min_raters} raters` : '—'}
                title="Kept anonymous: with so few rating departments a single score could be traced back." />}
            <Tile label="Red relationships" value={hotIn} color={hotIn ? 'var(--accent-red)' : 'var(--accent-green)'} sub="raters below 60%" />
            <Tile label="Action plans" value={openActions}
              sub={rep.you_said ? `open · you said: ${rep.you_said.status === 'Submitted' ? 'answered' : rep.you_said.overdue ? 'overdue' : 'pending'}` : 'open'}
              subColor={rep.you_said?.overdue ? 'var(--accent-red)' : undefined} />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            <Panel title="Parameter scorecard" hint={`bar = ${name} · line = company`} className="lg:col-span-5">
              <ul className="divide-y divide-[var(--border)]">
                {rep.parameters.map((p) => {
                  const v = s.param_pct?.[p.code];
                  const cv = c.param_pct?.[p.code];
                  const gap = v != null && cv != null ? Number((v - cv).toFixed(1)) : null;
                  const t = tone(v);
                  const weakest = !s.params_equal && (s.weakest_params || [s.weakest_param]).includes(p.name);
                  const strongest = !s.params_equal && (s.strongest_params || [s.strongest_param]).includes(p.name);
                  const n = s.param_count?.[p.code];
                  return (
                    <li key={p.code} className="px-4 py-2.5 space-y-1.5">
                      <div className="flex items-baseline justify-between gap-2">
                        <span className="flex min-w-0 items-center gap-1.5 truncate text-[12.5px] font-bold text-[var(--text-main)]">
                          {p.name}
                          {strongest && <Tag kind="strongest" />}
                          {weakest && <Tag kind="weakest" />}
                        </span>
                        <span className="text-[15px] font-black tabular-nums" style={{ color: t?.c }}>{pctText(v)}</span>
                      </div>
                      <div className="relative h-2 rounded-full bg-[var(--input-bg)]">
                        <div className="h-full rounded-full" style={{ width: `${Math.max(0, Math.min(100, v || 0))}%`, background: t?.c || 'var(--text-muted)' }} />
                        {cv != null && <span className="absolute -top-1 h-4 w-0.5 rounded bg-[var(--text-main)] opacity-60" style={{ left: `${cv}%` }} title={`Company ${cv}%`} />}
                      </div>
                      <p className="text-[11px] text-[var(--text-muted)]">
                        Company {pctText(cv)}
                        {gap != null && <> · <b style={{ color: gap < 0 ? 'var(--accent-red)' : 'var(--accent-green)' }}>{gap > 0 ? '+' : ''}{gap} pts</b></>}
                        {s.param_avg?.[p.code] != null && ` · avg rating ${s.param_avg[p.code].toFixed(2)} / 5`}
                        {s.param_total?.[p.code] != null && n ? ` · total ${s.param_total[p.code]}/${n * 5}` : ''}
                      </p>
                    </li>
                  );
                })}
                <li className="flex items-baseline justify-between gap-2 bg-[var(--input-bg)] px-4 py-2.5">
                  <span className="text-[12.5px] font-black text-[var(--text-main)]">
                    Total {pts(s.total, s.max)} points
                    <span className="font-semibold text-[var(--text-muted)]"> · {s.count} ratings · avg {s.avg != null ? Number(s.avg).toFixed(2) : '—'} / 5</span>
                  </span>
                  <span className="text-[15px] font-black tabular-nums" style={{ color: tone(s.pct)?.c }}>{pctText(s.pct)}</span>
                </li>
                {s.params_equal && (
                  <li className="px-4 py-2 text-[11px] text-[var(--text-muted)]">All parameters scored the same: no single strongest or weakest.</li>
                )}
              </ul>
            </Panel>

            <Panel title="Who rated us — score by rating department" hint="ratings 1–5 · lowest first" className="lg:col-span-7">
              <div className="overflow-x-auto">
                <table className="w-full">
                  <thead><tr className="border-b border-[var(--border)]">
                    <th className={`${TH} text-left pl-4`}>Rating department</th>
                    {rep.parameters.map((p) => <th key={p.code} className={`${TH} text-center`} title={p.name}>{p.name.split(' ')[0]}</th>)}
                    <th className={`${TH} text-center`} title="Points given ÷ maximum possible (ratings × 5)">Total</th>
                    <th className={`${TH} text-center`}>Score</th>
                    <th className={`${TH} text-left`}>Weakest</th>
                    <th className={`${TH} text-left`}>Strongest</th>
                  </tr></thead>
                  <tbody>
                    {rep.raters.map((r) => (
                      <tr key={r.from} className="border-b border-[var(--border)]">
                        <td className="pl-4 pr-2 py-1.5 text-[12px] font-bold text-[var(--text-main)] min-w-[96px]">
                          {r.from}
                          {r.pct < 60 && <span className="ml-1.5 inline-block whitespace-nowrap rounded-full bg-[var(--accent-red-bg)] px-1.5 text-[10px] font-black text-[var(--accent-red)]">Red repair</span>}
                        </td>
                        {rep.parameters.map((p) => <td key={p.code} className="px-1 py-1.5 text-center"><RatingCell v={r.ratings?.[p.code]} /></td>)}
                        <td className="px-1.5 py-1.5 text-center text-[11.5px] font-bold tabular-nums text-[var(--text-main)] whitespace-nowrap">{pts(r.total, r.max)}</td>
                        <td className="px-1.5 py-1.5 text-center"><Pill pct={r.pct} strong /></td>
                        <ExtCell names={r.weakest_params?.length ? r.weakest_params : [r.weakest]} allEqual={r.all_equal} />
                        <ExtCell names={r.strongest_params?.length ? r.strongest_params : [r.strongest]} allEqual={r.all_equal} />
                      </tr>
                    ))}
                    {rep.raters_hidden && (
                      <tr className="border-b border-[var(--border)]">
                        <td colSpan={rep.parameters.length + 5} className="px-4 py-3 text-[11.5px] text-[var(--text-muted)]">
                          <span className="inline-flex items-start gap-1.5">
                            <EyeOff size={13} className="mt-0.5 shrink-0" />
                            {rep.raters_submitted} department{rep.raters_submitted === 1 ? '' : 's'} rated {name}. Rater-by-rater scores are shown from {rep.min_raters} raters,
                            so that no rating can be traced back to a department. The totals below include every rating.
                          </span>
                        </td>
                      </tr>
                    )}
                    {rep.pending_raters.map((p) => (
                      <tr key={`p-${p}`} className="border-b border-[var(--border)] opacity-60">
                        <td className="pl-4 pr-2 py-1.5 text-[12px] font-bold text-[var(--text-main)]">{p}</td>
                        <td colSpan={rep.parameters.length + 4} className="px-2 py-1.5 text-[11px] text-[var(--text-muted)]">Not submitted this cycle: not counted in the score</td>
                      </tr>
                    ))}
                    <tr className="bg-[var(--input-bg)]">
                      <td className="pl-4 pr-2 py-1.5 text-[12px] font-black text-[var(--text-main)]">{name} overall</td>
                      {rep.parameters.map((p) => (
                        <td key={p.code} className="px-1 py-1.5 text-center text-[11.5px] font-black tabular-nums" style={{ color: tone(s.param_pct?.[p.code])?.c }}
                          title={s.param_total?.[p.code] != null ? `Total ${s.param_total[p.code]}/${(s.param_count?.[p.code] || 0) * 5}` : undefined}>
                          {pctText(s.param_pct?.[p.code])}
                        </td>
                      ))}
                      <td className="px-1.5 py-1.5 text-center text-[11.5px] font-black tabular-nums text-[var(--text-main)] whitespace-nowrap">{pts(s.total, s.max)}</td>
                      <td className="px-1.5 py-1.5 text-center"><Pill pct={s.pct} strong /></td>
                      <ExtCell names={s.weakest_params} allEqual={s.params_equal} bold />
                      <ExtCell names={s.strongest_params} allEqual={s.params_equal} bold />
                    </tr>
                  </tbody>
                </table>
              </div>
              <p className="px-4 py-2.5 text-[11px] text-[var(--text-muted)]">
                Score = total points ÷ maximum points × 100 = average rating ÷ 5 × 100 (not applicable / blank left out). A rater below 60% starts the Red repair steps for that relationship.
                {hod && !rep.raters_hidden && ' Rating departments are shown as Department A, B, … — feedback stays anonymous.'}
              </p>
            </Panel>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-3">
            <Panel title="Trend" hint={rep.trend.length > 1 ? `last ${rep.trend.length} completed cycles` : null} className="lg:col-span-5">
              {rep.trend.length > 1 ? (
                <>
                  <TrendChart trend={rep.trend} name={name} />
                  <p className="flex flex-wrap gap-x-4 px-4 pb-3 text-[11px] font-semibold text-[var(--text-muted)]">
                    <span><span className="mr-1 inline-block h-2 w-2 rounded-full bg-[var(--accent-indigo)]" />{name}</span>
                    <span>- - - Company average</span>
                    <span>Shaded: Red &lt;60 · Amber 60–79.9 · Green ≥80</span>
                  </p>
                </>
              ) : <Empty>The trend builds up as more cycles complete.</Empty>}
            </Panel>

            <div className={`${CARD} flex flex-col overflow-hidden lg:col-span-7`}>
              <div className="no-scrollbar flex gap-0.5 overflow-x-auto border-b border-[var(--border)] px-2 pt-2">
                {tabs.map(([k, label, n]) => (
                  <button key={k} type="button" onClick={() => setTab(k)}
                    className={`shrink-0 whitespace-nowrap rounded-t-lg border-b-2 px-2.5 py-2 text-[12px] font-black transition-colors ${tab === k
                      ? 'border-[var(--accent-indigo)] text-[var(--accent-indigo)]' : 'border-transparent text-[var(--text-muted)] hover:text-[var(--text-main)]'}`}>
                    {label}{n != null && <span className="ml-1.5 rounded-full bg-[var(--input-bg)] px-1.5 text-[10px]">{n}</span>}
                  </button>
                ))}
              </div>
              <div className="max-h-[440px] min-h-0 flex-1 overflow-y-auto">
                {tab === 'feedback' && (
                  <div className="space-y-3 p-3">
                    {raterNames.length > 1 && (
                      <div className="flex items-center justify-between gap-2">
                        <span className={LBL}>Filter by rater</span>
                        <select aria-label="Rater" className={`${FIELD} w-48 py-1.5 text-[12px] font-bold`} value={rater} onChange={(e) => setRater(e.target.value)}>
                          <option value="all">All rating departments</option>
                          {raterNames.map((n) => <option key={n} value={n}>{n}</option>)}
                        </select>
                      </div>
                    )}
                    {[
                      ['Does well', pick(fb.strengths), ThumbsUp, 'var(--accent-green)'],
                      ['Should improve', pick(fb.improvements), Wrench, 'var(--accent-orange)'],
                      ['Comments on ratings', pick(fb.comments), MessageSquare, 'var(--accent-indigo)'],
                    ].map((row) => {
                      const [label, items, ListIcon, col] = row;
                      return items.length ? (
                        <div key={label} className="space-y-1.5">
                          <p className="flex items-center gap-1.5 text-[10.5px] font-black uppercase tracking-wide" style={{ color: col }}><ListIcon size={12} /> {label} ({items.length})</p>
                          {items.map((it, i) => (
                            <div key={i} className="rounded-lg border border-[var(--border)] bg-[var(--input-bg)] px-3 py-1.5">
                              <p className="text-[12px] leading-snug text-[var(--text-main)]">{it.text}</p>
                              <p className="text-[10.5px] font-bold text-[var(--text-muted)]">From {it.from}{it.parameter ? ` · ${it.parameter}` : ''}</p>
                            </div>
                          ))}
                        </div>
                      ) : null;
                    })}
                    {!pick(fb.strengths).length && !pick(fb.improvements).length && !pick(fb.comments).length && <Empty>No written feedback.</Empty>}
                  </div>
                )}
                {tab === 'actions' && (rep.actions.length ? (
                  <>
                    <ul className="divide-y divide-[var(--border)]">
                      {rep.actions.map((a) => (
                        <li key={a.id} className="px-4 py-3 space-y-1">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="flex items-center gap-2 text-[12.5px] font-black text-[var(--text-main)]"><BandChip band={a.band} /> {a.type}</span>
                            <StatusChip status={a.status} />
                          </div>
                          <p className="text-[11.5px] text-[var(--text-muted)]">
                            {a.feedback_from && <>Feedback from <b className="text-[var(--text-main)]">{a.feedback_from}</b> · </>}
                            {a.parameter && <>on <b className="text-[var(--text-main)]">{a.parameter}</b> · </>}
                            {a.coach_department && <>coach <b className="text-[var(--text-main)]">{a.coach_department}</b> · </>}
                            owner <b className="text-[var(--text-main)]">{a.owner_name || '—'}</b>
                          </p>
                          <p className="text-[11.5px]" style={{ color: a.overdue ? 'var(--accent-red)' : 'var(--text-muted)' }}>
                            Target {day(a.target_date)}{a.overdue ? ' · overdue' : ''}
                            {a.review_date && a.status !== 'Closed' ? ` · next review ${day(a.review_date)}` : ''}
                            {a.rescore_pct != null ? ` · pulse re-score ${a.rescore_pct}%` : a.rescore_date ? ` · re-score ${day(a.rescore_date)}` : ''}
                            {a.process_fix ? ` · fix: ${a.process_fix}` : ''}{a.updates ? ` · ${a.updates} update(s)` : ''}
                          </p>
                          {!!a.steps?.length && (
                            <ol className="list-decimal space-y-0.5 pl-5 text-[11.5px] leading-snug text-[var(--text-muted)]">
                              {a.steps.map((x, i) => <li key={i}>{x}</li>)}
                            </ol>
                          )}
                        </li>
                      ))}
                    </ul>
                    <div className="px-4 pb-3">
                      <button type="button" onClick={() => navigate('/idf/actions')}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--accent-indigo)] px-3 py-1.5 text-[12px] font-black text-[var(--accent-indigo)] hover:bg-[var(--accent-indigo-bg)]">
                        {hod ? 'Update in My Actions' : 'Open Action Plans'} <ArrowRight size={13} />
                      </button>
                    </div>
                  </>
                ) : <Empty>No action plan for this department in this cycle.</Empty>)}
                {tab === 'yousaid' && (rep.you_said ? (
                  <div className="space-y-2 p-4">
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2 text-[12.5px] font-black text-[var(--text-main)]"><MessageSquareReply size={15} className="text-[var(--accent-indigo)]" /> {name} → its raters</span>
                      <StatusChip status={rep.you_said.status === 'Submitted' ? 'Completed' : rep.you_said.overdue ? 'Overdue' : 'Pending'} />
                    </div>
                    <p className="text-[11.5px] text-[var(--text-muted)]">
                      Due {day(rep.you_said.due_date)} · tell {rep.you_said.raters.join(', ') || 'the raters'} what will change and by when.
                    </p>
                    {rep.you_said.items.map((it, i) => (
                      <div key={i} className="flex gap-2 rounded-lg border border-[var(--border)] bg-[var(--input-bg)] px-3 py-1.5 text-[12px] text-[var(--text-main)]">
                        <CheckCircle2 size={13} className="mt-0.5 shrink-0 text-[var(--accent-green)]" />
                        <span>{it.what} <span className="text-[var(--text-muted)]">— by {day(it.by_when)}</span></span>
                      </div>
                    ))}
                    {rep.you_said.note && <p className="text-[11.5px] italic text-[var(--text-muted)]">“{rep.you_said.note}”</p>}
                    {hod && (
                      <button type="button" onClick={() => navigate('/idf/forms')}
                        className="inline-flex items-center gap-1.5 rounded-lg bg-[var(--accent-indigo)] px-3.5 py-1.5 text-[12px] font-black text-white">
                        <MessageSquareReply size={13} /> {rep.you_said.status === 'Submitted' ? 'View / update' : 'Answer the raters'}
                      </button>
                    )}
                  </div>
                ) : <Empty>Created when the results are out (not for imported cycles).</Empty>)}
              </div>
            </div>
          </div>
        </>
      )}

      {given && (
        <Panel title={<span className="inline-flex items-center gap-1.5"><Send size={13} /> Feedback {name} gave to other departments</span>}
          hint={hod ? 'your own ratings' : 'outgoing'}>
          {given.length ? (
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead><tr className="border-b border-[var(--border)]">
                  <th className={`${TH} text-left pl-4`}>Rated department</th>
                  {rep.parameters.map((p) => <th key={p.code} className={`${TH} text-center`} title={p.name}>{p.name.split(' ')[0]}</th>)}
                  <th className={`${TH} text-center`}>Total</th>
                  <th className={`${TH} text-center`}>Score given</th>
                  <th className={`${TH} text-left`}>Their action plan</th>
                </tr></thead>
                <tbody>
                  {given.map((g) => (
                    <tr key={g.to} className="border-b border-[var(--border)] last:border-0">
                      <td className="pl-4 pr-2 py-1.5 text-[12px] font-bold text-[var(--text-main)] whitespace-nowrap">{g.to}</td>
                      {rep.parameters.map((p) => <td key={p.code} className="px-1 py-1.5 text-center"><RatingCell v={g.ratings?.[p.code]} /></td>)}
                      <td className="px-1.5 py-1.5 text-center text-[11.5px] font-bold tabular-nums text-[var(--text-main)] whitespace-nowrap">{pts(g.total, g.max)}</td>
                      <td className="px-1.5 py-1.5 text-center"><Pill pct={g.pct} /></td>
                      <td className="px-2 py-1.5 text-[11.5px] text-[var(--text-muted)]">
                        {g.their_action ? `${g.their_action.type} · ${g.their_action.status}` : '—'}
                        {g.they_answered && <b className="text-[var(--accent-green)]"> · they answered you</b>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <Empty>{name} did not rate any department in this cycle.</Empty>}
        </Panel>
      )}

      <div className="flex items-center gap-1.5 px-1 text-[11.5px] text-[var(--text-muted)]">
        <ShieldHalf size={13} className="shrink-0" /><span>{rep.no_retaliation}</span>
      </div>
    </div>
  );
};

export default IdfDeptReport;
