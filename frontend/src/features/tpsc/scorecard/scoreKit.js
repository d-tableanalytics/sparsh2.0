import { fmt, shortMonth } from '../tpscKit';

/* Helpers for the TPSC scorecard (plain .js for the react-refresh lint rule). */

/* Categorical series colours, fixed order (never cycled), one per vertical in the
   configuration's order. Validated with the dataviz validator: light and dark both PASS
   lightness, chroma, CVD and normal-vision separation; on light, slots 2–5 sit below 3:1
   against the surface, so the chart always ships with a legend, tooltips and the full
   table beside it. The company line is drawn in the primary ink, not a series hue. */
export const SERIES = {
  light: ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'],
  dark: ['#338ced', '#e76624', '#00a888', '#d28e05', '#e24d8b', '#0aac23', '#9887ef', '#eb6263'],
};
export const INK = { light: '#191919', dark: '#efefef' };
export const MAX_SERIES = SERIES.light.length;

/** Months that have an engine result. */
export const withResults = (months) => (months || []).filter((m) => m.result);

/** Verticals across the range, in first-seen order (stable colour assignment). */
export const verticalsOf = (months) => {
  const seen = new Map();
  withResults(months).forEach((m) => (m.result.verticals || []).forEach((v) => {
    if (!seen.has(v.id)) seen.set(v.id, { id: v.id, code: v.code || v.name, name: v.name });
  }));
  return [...seen.values()];
};

/** Row order and labels from the most recent month with a result. */
export const rowsOf = (months) => {
  const r = withResults(months);
  return r.length ? r[r.length - 1].result.rows || [] : [];
};

/** The results map for a tab ('company' or a vertical id) in one month. */
export const resultsFor = (month, tab) => {
  if (!month?.result) return null;
  if (tab === 'company') return month.result.company?.results || null;
  return (month.result.verticals || []).find((v) => v.id === tab)?.results || null;
};

export const scoreFor = (month, tab) => {
  if (!month?.result) return null;
  if (tab === 'company') return month.result.company ? { score: month.result.company.score, band: month.result.company.band } : null;
  const v = (month.result.verticals || []).find((x) => x.id === tab);
  return v ? { score: v.score, band: v.band } : null;
};

/** One chart point per month: {period, label, company, [verticalId]: score}. */
export const trendData = (months, verticals, showCompany) => withResults(months).map((m) => {
  const p = { period: m.period, label: shortMonth(m.period), provisional: m.provisional };
  if (showCompany && m.result.company) p.company = m.result.company.score;
  verticals.forEach((v) => {
    const r = (m.result.verticals || []).find((x) => x.id === v.id);
    p[v.id] = r ? r.score : null;
  });
  return p;
});

const NA_REASON = {
  pending: 'Not entered yet', marked_na: 'Marked NA', no_data: 'No input had a value',
  zero_max: 'Total maximum is 0', zero_weight: 'Available weights add up to 0',
};

/** Text and tooltip for one table cell. */
export const cellView = (cell, kind) => {
  if (!cell || cell.status === 'not_applicable') return { text: '', title: 'Does not apply' };
  if (cell.status !== 'ok') return { text: 'NA', title: NA_REASON[cell.reason] || 'No value', na: true };
  const coverage = kind === 'node' && cell.expected ? `${cell.available} of ${cell.expected} inputs had a value` : '';
  return { text: fmt(cell.value), title: coverage };
};

/** A PDF of the table currently on screen (landscape, one page width). */
export const exportPdf = async ({ title, subtitle, months, rows, tab }) => {
  const { jsPDF } = await import('jspdf');
  const autoTable = (await import('jspdf-autotable')).default;
  const doc = new jsPDF({ orientation: 'landscape', unit: 'pt', format: 'a4' });
  doc.setFontSize(14);
  doc.text(title, 40, 40);
  doc.setFontSize(10);
  doc.text(subtitle, 40, 58);
  const head = [['Metric / Score', ...months.map((m) => `${shortMonth(m.period)}${m.provisional ? ' (prov.)' : ''}`)]];
  const body = rows.map((r) => [
    `${'  '.repeat(Math.max(0, 2 - r.depth))}${r.label}`,
    ...months.map((m) => cellView(resultsFor(m, tab)?.[r.key], r.kind).text),
  ]);
  autoTable(doc, {
    head, body, startY: 72, styles: { fontSize: 8, cellPadding: 3 },
    headStyles: { fillColor: [31, 78, 120] },
    didParseCell: (d) => {
      const r = rows[d.row.index];
      if (d.section === 'body' && r?.kind === 'node') { d.cell.styles.fontStyle = 'bold'; d.cell.styles.fillColor = [221, 235, 247]; }
      if (d.section === 'body' && d.column.index > 0) d.cell.styles.halign = 'center';
    },
  });
  doc.save(`${title.replace(/[^A-Za-z0-9]+/g, '_')}.pdf`);
};
