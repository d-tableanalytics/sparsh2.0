import React from 'react';
import {
  CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import { useTheme } from '../../../context/ThemeContext';
import { fmt } from '../tpscKit';
import { INK, MAX_SERIES, SERIES } from './scoreKit';

/* TPSC trend: one line per vertical (fixed categorical order) plus the company in ink.
   One 0–100 axis, 2px lines, 8px markers ringed in the surface colour, crosshair tooltip,
   a legend, and end-of-line names when there are four lines or fewer. */

const SURFACE = { light: '#ffffff', dark: '#191919' };
const GRID = { light: '#e7e7e7', dark: '#303030' };
const MUTED = { light: '#666666', dark: '#9c9c9c' };

const TipBox = ({ active, payload, label, series }) => {
  if (!active || !payload?.length) return null;
  const point = payload[0]?.payload || {};
  return (
    <div className="rounded-lg border border-[var(--border)] bg-[var(--bg-card)] px-3 py-2 shadow-md text-[12px]">
      <p className="font-black text-[var(--text-main)]">{label}{point.provisional ? ' · provisional' : ''}</p>
      {series.map((s) => (
        <p key={s.key} className="flex items-center gap-2 text-[var(--text-main)]">
          <span className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: s.color }} />
          <span className="flex-1">{s.name}</span>
          <b className="tabular-nums">{fmt(point[s.key])}</b>
        </p>
      ))}
    </div>
  );
};

const TrendChart = ({ data, verticals, showCompany, threshold }) => {
  const { theme } = useTheme() || {};
  const mode = theme === 'dark' ? 'dark' : 'light';
  // A 9th vertical is never a generated hue: beyond the palette, verticals stay in the table.
  const shown = verticals.slice(0, MAX_SERIES);
  const series = [
    ...(showCompany ? [{ key: 'company', name: 'Company', color: INK[mode], width: 2.5 }] : []),
    ...shown.map((v, i) => ({ key: v.id, name: v.code, color: SERIES[mode][i], width: 2 })),
  ];
  const directLabels = series.length <= 4;
  const last = data.length - 1;

  const endLabel = (s) => ({ index, x, y, value }) => (index === last && value !== null && value !== undefined ? (
    <text x={x + 8} y={y} dy={4} fontSize={11} fontWeight={700} fill={MUTED[mode]}>{s.name}</text>
  ) : null);

  return (
    <div className="space-y-2">
      {series.length >= 2 && (
        <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11.5px] font-bold text-[var(--text-muted)]">
          {series.map((s) => (
            <span key={s.key} className="inline-flex items-center gap-1.5">
              <span className="inline-block h-[3px] w-4 rounded-full" style={{ background: s.color }} />{s.name}
            </span>
          ))}
        </div>
      )}
      {verticals.length > MAX_SERIES && (
        <p className="text-[11px] text-[var(--text-muted)]">
          The chart shows the first {MAX_SERIES} verticals; every vertical is in the table.
        </p>
      )}
      <div style={{ height: 280 }}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={data} margin={{ top: 10, right: directLabels ? 64 : 16, bottom: 4, left: -8 }}>
            <CartesianGrid vertical={false} stroke={GRID[mode]} />
            <XAxis dataKey="label" tickLine={false} axisLine={{ stroke: GRID[mode] }} tick={{ fontSize: 11, fill: MUTED[mode] }} />
            <YAxis domain={[0, 100]} ticks={[0, 25, 50, 75, 100]} tickLine={false} axisLine={false} tick={{ fontSize: 11, fill: MUTED[mode] }} />
            {threshold !== null && threshold !== undefined && (
              <ReferenceLine y={threshold.min} stroke={MUTED[mode]} strokeDasharray="4 4"
                label={{ value: threshold.label, position: 'insideTopLeft', fontSize: 10, fill: MUTED[mode] }} />
            )}
            <Tooltip content={<TipBox series={series} />} cursor={{ stroke: MUTED[mode], strokeWidth: 1 }} />
            {series.map((s) => (
              <Line key={s.key} type="linear" dataKey={s.key} name={s.name} stroke={s.color} strokeWidth={s.width}
                connectNulls={false} isAnimationActive={false}
                dot={{ r: 4, fill: s.color, stroke: SURFACE[mode], strokeWidth: 2 }}
                activeDot={{ r: 5, fill: s.color, stroke: SURFACE[mode], strokeWidth: 2 }}
                label={directLabels ? endLabel(s) : false} />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
};

export default TrendChart;
