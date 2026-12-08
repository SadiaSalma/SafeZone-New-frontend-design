"use client";
/**
 * Frontend (web) · DonutChart.tsx - a pie chart with a hole: each crime category's share of all crimes.
 *
 * Rules it follows (so it stays easy to read):
 *   - at most 6 slices: the 5 biggest categories, the rest folded into "Other" (more slices can't be told apart)
 *   - biggest slice first, clockwise from the top; colours in a fixed order that colour-blind readers can
 *     still tell apart (light and dark versions in globals.css, .sz-donut); "Other" is always grey
 *   - a thin gap in the page colour between slices
 *   - the legend underneath always shows every slice with its number and share, so colour is never the
 *     only way to tell them apart, and it doubles as the table of the numbers
 *   - hover or tap a slice (or a legend row) and the middle of the ring shows that slice's name, number and share
 */
import { useState } from "react";

type Row = { label: string; value: number };
type Slice = Row & { share: number; colour: string; start: number; end: number };

const MAX_SLICES = 6;
const SIZE = 220, CX = 110, CY = 110, R_OUT = 100, R_IN = 64;

function point(angle: number, r: number) {
  return [CX + r * Math.sin(angle), CY - r * Math.cos(angle)]; // 0 = top, clockwise
}

function arc(start: number, end: number) {
  const sweep = Math.min(end - start, Math.PI * 2 - 1e-4); // a single 100% slice is still drawn as a ring
  const big = sweep > Math.PI ? 1 : 0;
  const [x1, y1] = point(start, R_OUT), [x2, y2] = point(start + sweep, R_OUT);
  const [x3, y3] = point(start + sweep, R_IN), [x4, y4] = point(start, R_IN);
  return `M${x1} ${y1}A${R_OUT} ${R_OUT} 0 ${big} 1 ${x2} ${y2}L${x3} ${y3}A${R_IN} ${R_IN} 0 ${big} 0 ${x4} ${y4}Z`;
}

export function DonutChart({ rows, otherLabel, totalLabel, label }: {
  rows: Row[]; otherLabel: string; totalLabel: string; label: string;
}) {
  const [active, setActive] = useState<number | null>(null);
  const sorted = [...rows].filter((r) => r.value > 0).sort((a, b) => b.value - a.value);
  const top = sorted.length > MAX_SLICES ? sorted.slice(0, MAX_SLICES - 1) : sorted;
  const rest = sorted.length > MAX_SLICES ? sorted.slice(MAX_SLICES - 1).reduce((sum, r) => sum + r.value, 0) : 0;
  const parts: Row[] = rest > 0 ? [...top, { label: otherLabel, value: rest }] : top;
  const total = parts.reduce((sum, r) => sum + r.value, 0);
  if (!total) return null;

  const turn = (value: number) => (value / total) * Math.PI * 2;
  const slices: Slice[] = parts.map((r, i) => {
    const start = turn(parts.slice(0, i).reduce((sum, p) => sum + p.value, 0)); // everything before this slice
    return { ...r, share: r.value / total, start, end: start + turn(r.value),
             colour: rest > 0 && i === parts.length - 1 ? "var(--donut-other)" : `var(--donut-${i + 1})` };
  });
  const percent = (share: number) => `${share < 0.01 ? "<1" : Math.round(share * 100)}%`;
  const shown = active !== null ? slices[active] : null;

  return (
    <div className="sz-donut">
      <div className="relative mx-auto w-full max-w-[220px]">
        <svg viewBox={`0 0 ${SIZE} ${SIZE}`} role="img" aria-label={label} className="block w-full">
          {slices.map((s, i) => (
            <path key={s.label} d={arc(s.start, s.end)} fill={s.colour}
                  stroke="var(--surface)" strokeWidth="2" strokeLinejoin="round"
                  opacity={active === null || active === i ? 1 : 0.35}
                  onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)}
                  onClick={() => setActive(active === i ? null : i)} className="cursor-pointer transition-opacity">
              <title>{`${s.label}: ${s.value.toLocaleString()} (${percent(s.share)})`}</title>
            </path>
          ))}
        </svg>
        {/* the middle of the ring: the total, or the slice under the pointer */}
        <div className="pointer-events-none absolute inset-0 grid place-items-center text-center" aria-live="polite">
          <div className="max-w-[7.5rem]">
            <p className="text-2xl font-semibold text-ink">{shown ? percent(shown.share) : total.toLocaleString()}</p>
            <p className="truncate text-xs text-ink-soft">{shown ? shown.label : totalLabel}</p>
            {shown && <p className="text-xs text-ink-soft">{shown.value.toLocaleString()}</p>}
          </div>
        </div>
      </div>

      <ul className="mt-4 space-y-1.5 text-sm">
        {slices.map((s, i) => (
          <li key={s.label}>
            <button type="button" onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)}
                    onFocus={() => setActive(i)} onBlur={() => setActive(null)}
                    className={`grid w-full grid-cols-[0.75rem_minmax(0,1fr)_auto_2.75rem] items-center gap-2 rounded-lg px-1.5 py-1 text-left transition-colors ${active === i ? "bg-bg-soft" : ""}`}>
              <span className="size-3 rounded-[3px]" style={{ background: s.colour }} aria-hidden />
              <span className="truncate text-ink">{s.label}</span>
              <span className="text-xs text-ink-soft tabular-nums">{s.value.toLocaleString()}</span>
              <span className="text-right text-xs font-medium text-ink tabular-nums">{percent(s.share)}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
