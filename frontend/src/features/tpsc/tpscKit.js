import { useCallback, useEffect, useState } from 'react';
import { getTpscAccess } from '../../services/tpscApi';

/* Shared helpers for the TPSC pages. Plain .js (no JSX) so the react-refresh lint rule stays
   happy about the .jsx pages exporting only components. The server decides every permission;
   these helpers only decide what the UI offers. */

export const CARD = 'rounded-2xl border border-[var(--border)] bg-[var(--bg-card)]';
export const FIELD = 'px-3 py-2 rounded-lg bg-[var(--input-bg)] border border-[var(--border)] text-[12.5px] text-[var(--text-main)] outline-none focus:border-[var(--accent-indigo)]';
export const LABEL = 'block text-[11px] font-black uppercase tracking-wide text-[var(--text-muted)]';
export const TH = 'text-left px-3 py-2 text-[10.5px] font-black uppercase tracking-wide text-[var(--text-muted)] whitespace-nowrap';
export const TD = 'px-3 py-2 text-[12.5px] text-[var(--text-main)] align-top';
export const BTN = 'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--border)] text-[12px] font-bold text-[var(--text-main)] hover:bg-[var(--input-bg)] disabled:opacity-40';
export const BTN_PRIMARY = 'inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[var(--accent-indigo)] text-white text-[12.5px] font-black disabled:opacity-50';

export const isStaffAdmin = (user) => ['superadmin', 'admin'].includes(user?.role);

/** Sidebar gate: staff always; a client user only while their company has TPSC on. */
export const canSeeTpscModule = (user) => isStaffAdmin(user)
  || (['clientadmin', 'clientuser'].includes(user?.role) && user?.tpsc_enabled === true);

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export const currentPeriod = () => {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
};

/** 'YYYY-MM' -> "Jun'26" (the client sheet's column heading). */
export const shortMonth = (p) => {
  const m = /^(\d{4})-(\d{2})$/.exec(String(p || ''));
  return m ? `${MONTHS[Number(m[2]) - 1]}'${m[1].slice(2)}` : String(p || '');
};

/** 'YYYY-MM' -> 'Jun 2026'. */
export const monthName = (p) => {
  const m = /^(\d{4})-(\d{2})$/.exec(String(p || ''));
  return m ? `${MONTHS[Number(m[2]) - 1]} ${m[1]}` : String(p || '—');
};

export const addMonths = (p, n) => {
  const [y, m] = String(p).split('-').map(Number);
  const d = new Date(y, m - 1 + n, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
};

export const fmt = (v, dash = '—') => (v === null || v === undefined || Number.isNaN(v) ? dash
  : String(Math.round(Number(v) * 100) / 100));

export const slug = (text) => String(text || '').trim().toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');

export const dateTime = (iso) => {
  if (!iso) return '—';
  const s = String(iso);
  const d = new Date(/T/.test(s) && !/[zZ]|[+-]\d\d:?\d\d$/.test(s) ? `${s}Z` : s);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('en-IN', {
    day: '2-digit', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit', hour12: true,
  });
};

/**
 * Readable text from an axios error. TPSC answers 422s with {message, errors[]} (or
 * {message, missing[]} on publish); Pydantic answers with a list of {loc, msg}.
 */
export const errText = (e, fallback = 'Something went wrong. Please try again.') => {
  const d = e?.response?.data?.detail;
  if (typeof d === 'string' && d.trim()) return d;
  if (d && typeof d === 'object' && !Array.isArray(d)) return d.message || fallback;
  if (Array.isArray(d) && d.length) {
    return d.map((x) => {
      const field = (Array.isArray(x?.loc) ? x.loc : []).filter((p) => typeof p === 'string' && p !== 'body').pop();
      const msg = String(x?.msg || '').replace(/^Value error,\s*/, '');
      return field ? `${field}: ${msg}` : msg;
    }).join(' ');
  }
  return fallback;
};

/** The list half of a structured 422 ({errors} or {missing}), if any. */
export const errList = (e) => {
  const d = e?.response?.data?.detail;
  if (d && typeof d === 'object' && !Array.isArray(d)) return d.errors || d.missing || [];
  return [];
};

/** Download a blob response with a file name. */
export const saveBlob = (data, name) => {
  const url = URL.createObjectURL(new Blob([data]));
  const a = document.createElement('a');
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  URL.revokeObjectURL(url);
};

const NO_ACCESS = {
  can_view: false, can_configure: false, can_enter: false, can_publish: false,
  can_manage_templates: false, is_staff: false, is_md: false, enabled: false,
  assigned_metrics: [], visible_verticals: [],
};

/**
 * The caller's TPSC flags for a company (staff pass the company they picked).
 * Until the server answers — or if it fails — nothing is allowed.
 */
export const useTpscAccess = (companyId) => {
  const [access, setAccess] = useState(NO_ACCESS);
  const [loading, setLoading] = useState(true);
  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const { data } = await getTpscAccess(companyId || undefined);
      setAccess({ ...NO_ACCESS, ...(data || {}) });
    } catch {
      setAccess(NO_ACCESS);
    } finally {
      setLoading(false);
    }
  }, [companyId]);
  useEffect(() => { reload(); }, [reload]);
  return { access, loading, reload };
};

export const METHOD_LABEL = {
  sum_over_max: 'Sum ÷ total max × 100',
  average: 'Average',
  weighted_average: 'Weighted average',
};

export const SOURCE_LABEL = {
  manual: 'Manual entry',
  cola_forms: 'TPMS form (Culture / Ownership / Accountability)',
  leadership: 'Leadership Score (published cycle)',
};

export const COMPANY_METHOD_HELP = {
  flat_rows: 'Average of the company ORM score and every row of Other (concept note; the sample Company sheet).',
  avg_of_verticals: 'Average of the verticals’ final scores.',
  recompute: 'Run the same score tree on the company’s averaged rows.',
};
