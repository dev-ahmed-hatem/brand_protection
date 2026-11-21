"use client";

import { useId, useMemo, useState } from "react";
import type { Severity } from "@/lib/types";
import { INK_HEX, TREND_HEX, fmtNum, sevHex, sevRingHex } from "@/lib/format";
import type { Locale } from "@/i18n";
import { cn } from "@/components/ui/primitives";

/* ─────────────────────────────────────────────────────────────────────────
 * Charts.
 *
 * Both charts here are rendered as inline SVG with no charting library, so
 * they also survive the server-side SVG rendering the report engine needs
 * (FR-REP-06: no client JavaScript required to view a report).
 *
 * Direction note: the plots stay LTR even under RTL. A numeric axis and a
 * time axis read left-to-right in Arabic data presentation too, and
 * mirroring them would invert the trend. Only the labels around the plot
 * follow document direction.
 * ───────────────────────────────────────────────────────────────────────── */

/* ── Severity distribution ──────────────────────────────────────────────
 * Form: magnitude across a small ordered set -> horizontal bars. Chosen
 * over a donut because the labels are long and the comparison is of length.
 * Every bar is directly labelled with its name and count: the severity ramp
 * is a status palette in the CVD floor band, so the label is the required
 * secondary encoding, not a nicety. */

export function SeverityDistribution({
  data,
  labels,
  locale,
  total,
  totalLabel,
}: {
  data: Array<{ severity: Severity; count: number }>;
  labels: Record<Severity, string>;
  locale: Locale;
  total: number;
  totalLabel: string;
}) {
  const max = Math.max(1, ...data.map((d) => d.count));
  const rows = data.filter((d) => d.count > 0);

  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col gap-2.5">
        {rows.map((d) => {
          const pct = (d.count / max) * 100;
          return (
            <li key={d.severity} className="flex items-center gap-3">
              <span className="flex min-w-0 shrink-0 items-center gap-1.5 basis-[108px]">
                <span
                  aria-hidden
                  className="marked inline-block size-2.5 shrink-0 rounded-[1px]"
                  style={{
                    backgroundColor: sevHex[d.severity],
                    ["--ring" as string]: sevRingHex[d.severity],
                  }}
                />
                <span className="truncate text-[12.5px] font-medium text-ink-2">
                  {labels[d.severity]}
                </span>
              </span>

              {/* Track + bar. 4px rounded data-end, anchored at the inline
                  start, so bars share a baseline and read as lengths. */}
              <span className="relative block h-3.5 min-w-0 grow rounded-[2px] bg-inset shadow-[inset_0_0_0_1px_rgba(21,20,15,0.05)]">
                <span
                  className="marked absolute inset-y-0 start-0 rounded-e-[4px]"
                  style={{
                    inlineSize: `${pct}%`,
                    backgroundColor: sevHex[d.severity],
                    ["--ring" as string]: sevRingHex[d.severity],
                  }}
                />
              </span>

              <span className="num shrink-0 basis-[34px] text-end text-[13px] font-medium text-ink">
                {fmtNum(d.count, locale)}
              </span>
            </li>
          );
        })}
      </ul>

      <div className="flex items-baseline justify-between border-t border-border pt-2">
        <span className="label">{totalLabel}</span>
        <span className="num text-[13px] font-medium text-ink">{fmtNum(total, locale)}</span>
      </div>
    </div>
  );
}

/* ── Detection and removal trend ────────────────────────────────────────
 * Form: two counts over 30 days -> a two-series line chart on ONE axis
 * (both series are counts of cases, so a shared scale is honest).
 * Interaction: crosshair plus a tooltip reading both series at the hovered
 * day. Both series are direct-labelled at the line end as well as in the
 * legend, so identity never rests on colour. */

const W = 760;
const H = 210;
const PAD = { top: 14, right: 58, bottom: 26, left: 32 };

export function DetectionTrend({
  data,
  locale,
  detectedLabel,
  removedLabel,
}: {
  data: Array<{ date: string; detected: number; removed: number }>;
  locale: Locale;
  detectedLabel: string;
  removedLabel: string;
}) {
  const clipId = useId();
  const [hover, setHover] = useState<number | null>(null);

  const geom = useMemo(() => {
    const max = Math.max(...data.flatMap((d) => [d.detected, d.removed]));
    const niceMax = Math.ceil(max / 5) * 5;
    const plotW = W - PAD.left - PAD.right;
    const plotH = H - PAD.top - PAD.bottom;
    const x = (i: number) => PAD.left + (i / (data.length - 1)) * plotW;
    const y = (v: number) => PAD.top + plotH - (v / niceMax) * plotH;
    const line = (key: "detected" | "removed") =>
      data.map((d, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(d[key]).toFixed(1)}`).join(" ");
    const ticks = [0, niceMax / 2, niceMax];
    return { max: niceMax, x, y, plotH, plotW, line, ticks };
  }, [data]);

  const active = hover == null ? null : data[hover];

  return (
    <div className="flex flex-col gap-2.5">
      {/* Legend — always present for two or more series. */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        {(
          [
            ["detected", detectedLabel, TREND_HEX.detected],
            ["removed", removedLabel, TREND_HEX.removed],
          ] as const
        ).map(([key, label, color]) => (
          <span key={key} className="flex items-center gap-1.5">
            <span aria-hidden className="inline-block h-0.5 w-4 rounded-full" style={{ backgroundColor: color }} />
            <span className="text-[12px] text-ink-2">{label}</span>
          </span>
        ))}
      </div>

      <div className="relative" dir="ltr">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          className="block h-auto w-full touch-none"
          role="img"
          aria-label={`${detectedLabel} and ${removedLabel} over the last ${data.length} days`}
          onMouseLeave={() => setHover(null)}
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const px = ((e.clientX - rect.left) / rect.width) * W;
            const ratio = (px - PAD.left) / geom.plotW;
            const idx = Math.round(ratio * (data.length - 1));
            setHover(Math.max(0, Math.min(data.length - 1, idx)));
          }}
        >
          <defs>
            <clipPath id={clipId}>
              <rect x={PAD.left} y={0} width={geom.plotW} height={H} />
            </clipPath>
          </defs>

          {/* Recessive gridlines and value axis. */}
          {geom.ticks.map((tv) => (
            <g key={tv}>
              <line
                x1={PAD.left}
                x2={W - PAD.right}
                y1={geom.y(tv)}
                y2={geom.y(tv)}
                stroke={tv === 0 ? INK_HEX.borderStrong : INK_HEX.border}
                strokeWidth={1}
              />
              <text
                x={PAD.left - 7}
                y={geom.y(tv) + 3.5}
                textAnchor="end"
                className="num"
                fontSize={10}
                fill={INK_HEX.muted}
              >
                {tv}
              </text>
            </g>
          ))}

          {/* Crosshair sits under the marks. */}
          {hover != null ? (
            <line
              x1={geom.x(hover)}
              x2={geom.x(hover)}
              y1={PAD.top - 4}
              y2={H - PAD.bottom}
              stroke={INK_HEX.borderStrong}
              strokeWidth={1}
              strokeDasharray="3 3"
            />
          ) : null}

          <g clipPath={`url(#${clipId})`}>
            <path d={geom.line("detected")} fill="none" stroke={TREND_HEX.detected} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            <path d={geom.line("removed")} fill="none" stroke={TREND_HEX.removed} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
          </g>

          {/* Hovered markers get a 2px surface ring so overlapping series
              stay separable. */}
          {hover != null && active
            ? (
                [
                  [active.detected, TREND_HEX.detected],
                  [active.removed, TREND_HEX.removed],
                ] as const
              ).map(([v, color], i) => (
                <circle
                  key={i}
                  cx={geom.x(hover)}
                  cy={geom.y(v)}
                  r={4.5}
                  fill={color}
                  stroke={INK_HEX.surface}
                  strokeWidth={2}
                />
              ))
            : null}

          {/* Direct end labels — identity without reading the legend. */}
          <text
            x={W - PAD.right + 8}
            y={geom.y(data[data.length - 1].detected) + 3.5}
            fontSize={10.5}
            fontWeight={600}
            fill={TREND_HEX.detected}
          >
            {data[data.length - 1].detected}
          </text>
          <text
            x={W - PAD.right + 8}
            y={geom.y(data[data.length - 1].removed) + 3.5}
            fontSize={10.5}
            fontWeight={600}
            fill={TREND_HEX.removed}
          >
            {data[data.length - 1].removed}
          </text>

          {/* Date axis: first, middle and last only. */}
          {[0, Math.floor(data.length / 2), data.length - 1].map((i) => (
            <text
              key={i}
              x={geom.x(i)}
              y={H - 8}
              textAnchor={i === 0 ? "start" : i === data.length - 1 ? "end" : "middle"}
              fontSize={10}
              fill={INK_HEX.muted}
            >
              {new Intl.DateTimeFormat(locale === "ar" ? "ar-SA" : "en-GB", {
                day: "numeric",
                month: "short",
                numberingSystem: "latn",
              }).format(new Date(data[i].date))}
            </text>
          ))}
        </svg>

        {/* Tooltip. Positioned in percentages so it tracks the responsive SVG. */}
        {hover != null && active ? (
          <div
            className="pointer-events-none absolute top-0 z-10 w-max rounded-[var(--radius-sm)] border border-border-strong bg-surface px-2.5 py-1.5 shadow-[0_2px_8px_rgba(21,20,15,0.1)]"
            style={{
              left: `${(geom.x(hover) / W) * 100}%`,
              transform: hover > data.length / 2 ? "translateX(-108%)" : "translateX(8%)",
            }}
          >
            <p className="mb-1 text-[11px] font-semibold text-ink">
              {new Intl.DateTimeFormat(locale === "ar" ? "ar-SA" : "en-GB", {
                day: "numeric",
                month: "short",
                numberingSystem: "latn",
              }).format(new Date(active.date))}
            </p>
            {(
              [
                [detectedLabel, active.detected, TREND_HEX.detected],
                [removedLabel, active.removed, TREND_HEX.removed],
              ] as const
            ).map(([label, v, color]) => (
              <p key={label} className="flex items-center gap-1.5 text-[11.5px] text-ink-2">
                <span
                  aria-hidden
                  className="marked inline-block size-2 rounded-[1px]"
                  style={{ backgroundColor: color, ["--ring" as string]: "rgba(21,20,15,0.2)" }}
                />
                <span>{label}</span>
                <span className="num ms-auto ps-2 font-medium text-ink">{v}</span>
              </p>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

/* ── Sparkline ──────────────────────────────────────────────────────────
 * A single series with no axis, used inside health rows. One series, so no
 * legend: the row label names it. */

export function Sparkline({
  values,
  tone = INK_HEX.accent,
  className,
}: {
  values: number[];
  tone?: string;
  className?: string;
}) {
  const w = 72;
  const h = 20;
  const max = Math.max(1, ...values);
  const d = values
    .map((v, i) => `${i === 0 ? "M" : "L"}${((i / (values.length - 1)) * w).toFixed(1)},${(h - (v / max) * (h - 2) - 1).toFixed(1)}`)
    .join(" ");
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={cn("block h-5 w-[72px] shrink-0", className)} aria-hidden>
      <path d={d} fill="none" stroke={tone} strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

/* ── Pipeline bar ───────────────────────────────────────────────────────
 * Takedown states as proportional segments with a 2px surface gap so
 * adjacent fills never bleed into one another. Each segment is labelled
 * below rather than inside, which keeps small segments readable. */

export function PipelineBar({
  stages,
  locale,
}: {
  stages: Array<{ label: string; count: number; color: string }>;
  locale: Locale;
}) {
  const total = stages.reduce((s, x) => s + x.count, 0) || 1;
  return (
    <div className="flex flex-col gap-2.5">
      <div className="flex h-5 w-full gap-0.5 overflow-hidden rounded-[2px]">
        {stages.map((s) =>
          s.count ? (
            <div
              key={s.label}
              className="marked h-full first:rounded-s-[2px] last:rounded-e-[2px]"
              style={{
                flexGrow: s.count,
                backgroundColor: s.color,
                ["--ring" as string]: "rgba(21,20,15,0.18)",
              }}
              title={`${s.label}: ${s.count}`}
            />
          ) : null,
        )}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1.5">
        {stages.map((s) => (
          <li key={s.label} className="flex items-center gap-1.5">
            <span
              aria-hidden
              className="marked inline-block size-2 shrink-0 rounded-[1px]"
              style={{ backgroundColor: s.color, ["--ring" as string]: "rgba(21,20,15,0.18)" }}
            />
            <span className="text-[12px] text-ink-2">{s.label}</span>
            <span className="num text-[12px] font-medium text-ink">{fmtNum(s.count, locale)}</span>
          </li>
        ))}
      </ul>
      <p className="label border-t border-border pt-2">
        {fmtNum(total, locale)}
      </p>
    </div>
  );
}
