/* Helpers for the TPSC Data Entry page (plain .js for the react-refresh lint rule). */

export const cellKey = (verticalId, metricKey) => `${verticalId || '_company'}|${metricKey}`;

const REASON = {
  no_ratings: 'No ratings yet for this month',
  no_members: 'No people in this vertical’s departments',
  cycle_not_published: 'The Leadership cycle is not published yet',
  not_cycle_closing_month: 'Leadership counts only in the cycle’s closing month',
  anonymity_floor: 'Too few leaders to show anonymously',
  pending: 'Not entered yet',
};

export const reasonText = (r) => REASON[r] || r || '';

/** Server cells by key. */
export const indexCells = (grid) => Object.fromEntries((grid?.cells || []).map((c) => [cellKey(c.vertical_id, c.metric_key), c]));

/** Did an edit change the stored cell? */
export const differs = (server, edited) => (server?.status || 'pending') !== (edited?.status || 'pending')
  || (server?.value ?? null) !== (edited?.value ?? null)
  || (server?.note || null) !== (edited?.note || null);

/** Required cells still pending, as {metric, vertical} labels. */
export const pendingRequired = (grid, cells) => {
  const vname = Object.fromEntries((grid?.verticals || []).map((v) => [v.id, v.code || v.name]));
  return (grid?.metrics || []).filter((m) => m.required).flatMap((m) => Object.values(cells)
    .filter((c) => c.metric_key === m.key && (c.status || 'pending') === 'pending')
    .map((c) => ({ metric: m.label, vertical: c.vertical_id ? vname[c.vertical_id] : 'Company' })));
};
