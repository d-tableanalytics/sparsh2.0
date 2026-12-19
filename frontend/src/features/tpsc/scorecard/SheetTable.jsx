import React from 'react';
import { CARD, TH, shortMonth } from '../tpscKit';
import { Chip } from '../TpscBits';
import { InfoTip } from '../TpscHelp.jsx';
import { cellView, resultsFor } from './scoreKit';

/* The scorecard as the client's sheet reads it: metrics then the score they feed, final score
   last and highlighted; one column per month, each marked published or provisional. Rows that
   do not apply to this tab in any month are left out. */

const SheetTable = ({ months, rows, tab, root }) => {
  const shown = rows.filter((r) => months.some((m) => {
    const c = resultsFor(m, tab)?.[r.key];
    return c && c.status !== 'not_applicable';
  }));

  return (
    <div className={`${CARD} overflow-hidden`}>
      <div className="overflow-x-auto">
        <table className="w-full" style={{ minWidth: 320 + months.length * 110 }}>
          <thead className="border-b border-[var(--border)]">
            <tr>
              <th className={`${TH} sticky left-0 bg-[var(--bg-card)]`}>
                <span className="inline-flex items-center gap-1">Metric / Score<InfoTip id="score.table" label="Metric / Score" /></span>
              </th>
              {months.map((m, i) => (
                <th key={m.period} className={`${TH} text-center`}>
                  <div>{shortMonth(m.period)}</div>
                  <div className="mt-1 inline-flex items-center gap-1">
                    {m.provisional ? <Chip tone="indigo">Provisional</Chip> : <Chip tone="green">Published r{m.revision}</Chip>}
                    {/* One ⓘ is enough: on the first month only. */}
                    {i === 0 && <InfoTip id="score.monthStatus" label="Provisional or Published" />}
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((r) => {
              const isRoot = r.key === root;
              const node = r.kind === 'node';
              const bg = isRoot ? 'var(--accent-yellow-bg)' : node ? 'var(--accent-indigo-bg)' : 'transparent';
              return (
                <tr key={r.key} className="border-b border-[var(--border)] last:border-0" style={{ background: bg }}>
                  <td className="sticky left-0 px-3 py-2 text-[12.5px] text-[var(--text-main)]"
                    style={{ background: bg === 'transparent' ? 'var(--bg-card)' : bg, paddingLeft: `${12 + Math.max(0, 2 - r.depth) * 14}px` }}>
                    <span className={node ? 'font-black' : ''}>{r.label}</span>
                    {r.kind === 'metric' && r.value_type === 'points' && <span className="ml-1.5 text-[10.5px] text-[var(--text-muted)]">/ {r.max}</span>}
                    {r.scope === 'company' && <span className="ml-1.5 text-[10.5px] text-[var(--text-muted)]">(company-wide)</span>}
                  </td>
                  {months.map((m) => {
                    const v = cellView(resultsFor(m, tab)?.[r.key], r.kind);
                    return (
                      <td key={m.period} title={v.title}
                        className={`px-3 py-2 text-center tabular-nums text-[12.5px] ${node ? 'font-black' : 'font-semibold'} ${v.na ? 'text-[var(--text-muted)]' : 'text-[var(--text-main)]'}`}>
                        {v.text}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
            {!shown.length && (
              <tr><td className="px-3 py-6 text-center text-[12.5px] text-[var(--text-muted)]" colSpan={months.length + 1}>No scores in this range.</td></tr>
            )}
          </tbody>
        </table>
      </div>
      <div className="px-4 py-2 text-[11px] text-[var(--text-muted)] border-t border-[var(--border)]">
        <b>NA</b> no score (hover for why) · blank: does not apply · hover a score for how many of its inputs had a value.
        Provisional months are calculated live and can still change; published months are frozen.
      </div>
    </div>
  );
};

export default SheetTable;
