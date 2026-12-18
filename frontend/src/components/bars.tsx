"use client";

import { useState } from "react";

export type Bar = { label: string; value: number; detail?: string };

/** One series of vertical bars with a hover tooltip and a table view. */
export function BarChart({ title, bars, unit, format = (value) => value.toLocaleString("en-US") }: {
  title: string; bars: Bar[]; unit: string; format?: (value: number) => string;
}) {
  const [hover, setHover] = useState<number | null>(null);
  const width = 640;
  const height = 200;
  const top = 16;
  const bottom = 28;
  const left = 36;
  const max = Math.max(1, ...bars.map((bar) => bar.value));
  const slot = (width - left) / Math.max(1, bars.length);
  const barWidth = Math.max(4, Math.min(36, slot - 2));
  const y = (value: number) => top + (height - top - bottom) * (1 - value / max);
  // Whole-number ticks, each shown once.
  const ticks = [...new Set([0, Math.round(max / 2), max])];
  const shown = hover === null ? null : bars[hover];
  // Label at most about eight bars, so labels never collide.
  const every = Math.ceil(bars.length / 8);

  return (
    <figure className="space-y-2">
      <figcaption className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-semibold">{title}</span>
        <span className="text-sm text-soft" aria-live="polite">
          {shown ? `${shown.label}: ${format(shown.value)} ${unit}${shown.detail ? `, ${shown.detail}` : ""}` : `Hover a bar for its value`}
        </span>
      </figcaption>
      {bars.length === 0 ? <p className="text-soft">No data yet.</p> : (
        <svg viewBox={`0 0 ${width} ${height}`} className="h-auto w-full" role="img"
          aria-label={`${title}. The table below lists every value.`} onMouseLeave={() => setHover(null)}>
          {ticks.map((tick) => (
            <g key={tick}>
              <line x1={left} x2={width} y1={y(tick)} y2={y(tick)} stroke="var(--line)" strokeWidth={1} />
              <text x={left - 6} y={y(tick) + 4} textAnchor="end" fontSize={11} fill="var(--soft)">
                {format(tick)}
              </text>
            </g>
          ))}
          {bars.map((bar, index) => {
            const x = left + index * slot + (slot - barWidth) / 2;
            const barTop = y(bar.value);
            const tall = height - bottom - barTop;
            return (
              <g key={index} onMouseEnter={() => setHover(index)}>
                {/* The hit area covers the whole slot, larger than the bar. */}
                <rect x={left + index * slot} y={top} width={slot} height={height - top - bottom} fill="transparent" />
                {bar.value > 0 && (
                  <path fill="var(--chart)" opacity={hover === null || hover === index ? 1 : 0.55}
                    d={`M${x},${height - bottom} v${-Math.max(0, tall - 4)} q0,-4 4,-4 h${barWidth - 8} q4,0 4,4 v${Math.max(0, tall - 4)} z`} />
                )}
                {index % every === 0 && (
                  <text x={left + index * slot + slot / 2} y={height - 8} textAnchor="middle" fontSize={11} fill="var(--soft)">
                    {bar.label}
                  </text>
                )}
              </g>
            );
          })}
          <line x1={left} x2={width} y1={height - bottom} y2={height - bottom} stroke="var(--line-strong)" strokeWidth={1} />
        </svg>
      )}
      {bars.length > 0 && (
        <details className="text-sm">
          <summary className="cursor-pointer text-soft">Show as a table</summary>
          <table className="mt-2 w-full">
            <thead><tr className="text-left text-soft"><th className="font-normal">Item</th><th className="text-right font-normal">{unit}</th></tr></thead>
            <tbody>
              {bars.map((bar, index) => (
                <tr key={index} className="border-t border-line">
                  <td className="py-1">{bar.label}{bar.detail && <span className="text-soft">, {bar.detail}</span>}</td>
                  <td className="py-1 text-right tabular-nums">{format(bar.value)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}
    </figure>
  );
}
