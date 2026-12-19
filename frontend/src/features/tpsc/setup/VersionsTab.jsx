import React from 'react';
import { CARD, TD, TH, dateTime, monthName } from '../tpscKit';
import { Chip, Notice } from '../TpscBits';

/* Every version of the configuration. A superseded version keeps governing the months before
   the next one's effective month, so history always reads with the rules of its time. */

const TONE = { active: 'green', draft: 'indigo', superseded: 'plain' };

const VersionsTab = ({ versions }) => (
  <div className="space-y-4">
    <Notice>
      Activating a draft makes it apply from its <b>effective month</b> onward; earlier months keep the version that was
      active for them. Published months are frozen whatever changes later.
    </Notice>
    <div className={`${CARD} overflow-x-auto`}>
      <table className="w-full min-w-[720px]">
        <thead className="border-b border-[var(--border)]">
          <tr><th className={TH}>Version</th><th className={TH}>Status</th><th className={TH}>Applies from</th>
            <th className={TH}>Verticals</th><th className={TH}>Metrics</th><th className={TH}>Activated</th><th className={TH}>Note</th></tr>
        </thead>
        <tbody>
          {(versions || []).map((v) => (
            <tr key={v.version} className="border-b border-[var(--border)] last:border-0">
              <td className={`${TD} font-black`}>v{v.version}</td>
              <td className={TD}><Chip tone={TONE[v.status]}>{v.status}</Chip></td>
              <td className={TD}>{v.effective_from ? monthName(v.effective_from) : '—'}</td>
              <td className={TD}>{v.verticals}</td>
              <td className={TD}>{v.metrics}</td>
              <td className={TD}>{v.activated_at ? dateTime(v.activated_at) : '—'}</td>
              <td className={`${TD} text-[var(--text-muted)]`}>{v.note || '—'}</td>
            </tr>
          ))}
          {!(versions || []).length && (
            <tr><td className={`${TD} text-[var(--text-muted)]`} colSpan={7}>No versions yet.</td></tr>
          )}
        </tbody>
      </table>
    </div>
  </div>
);

export default VersionsTab;
