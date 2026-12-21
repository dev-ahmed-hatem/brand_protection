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
                <span className="truncate text-body font-medium text-ink-2">
                  {labels[d.severity]}
                </span>
              </span>

              {/* Track + bar. 4px rounded data-end, anchored at the inline
                  start, so bars share a baseline and read as lengths. */}
              <span className="relative block h-3.5 min-w-0 grow rounded-xs bg-inset shadow-[inset_0_0_0_1px_rgb(15_23_42_/_0.05)]">
                <span
                  className="marked absolute inset-y-0 start-0 rounded-e-xs"
                  style={{
                    inlineSize: `${pct}%`,
                    backgroundColor: sevHex[d.severity],
                    ["--ring" as string]: sevRingHex[d.severity],
                  }}
                />
              </span>

              <span className="num shrink-0 basis-[34px] text-end text-ui font-medium text-ink">
                {fmtNum(d.count, locale)}
              </span>
            </li>
          );
        })}
      </ul>

      <div className="flex items-baseline justify-between border-t border-border pt-2">
        <span className="label">{totalLabel}</span>
        <span className="num text-ui font-medium text-ink">{fmtNum(total, locale)}</span>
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

/* Two geometries, not one.
 *
 * The plot used to be a single 760x210 viewBox scaled to fit. That is fine
 * at 700px wide and illegible at 330: the SVG scales uniformly, so a 10-unit
 * axis label lands at about 4.5 CSS pixels on a phone. Nothing about the
 * chart was wrong except that its text had been scaled past readability.
 *
 * So the narrow screen gets its own geometry rather than a shrunk copy of
 * the wide one: a viewBox close to the actual rendered width, so one unit
 * is roughly one pixel and the labels come out at their intended size, with
 * proportionally more room for them and fewer date ticks to fit.
 *
 * Both are rendered and CSS picks one. That is deliberately NOT a measured
 * breakpoint in JavaScript: this chart has to survive the server-side SVG
 * rendering the report engine does (FR-REP-06, no client JS required to
 * view a report), and a ResizeObserver would leave the static HTML holding
 * whichever size the server happened to guess. The cost is one extra copy
 * of ~30 path elements in the markup, which is nothing against the
 * alternative of an unreadable chart on every phone. */
interface Geometry {
  W: number;
  H: number;
  PAD: { top: number; right: number; bottom: number; left: number };
  /** Axis and end-label text, in viewBox units -- so, near CSS pixels. */
  fs: number;
  /** How many date ticks fit along the bottom without colliding. */
  dateTicks: 2 | 3;
}

const WIDE: Geometry = {
  W: 760,
  H: 210,
  PAD: { top: 14, right: 58, bottom: 26, left: 32 },
  fs: 10,
  dateTicks: 3,
};

const NARROW: Geometry = {
  W: 340,
  H: 190,
  PAD: { top: 12, right: 40, bottom: 24, left: 26 },
  fs: 10,
  dateTicks: 2,
};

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
  const [hover, setHover] = useState<number | null>(null);

  return (
    <div className="flex flex-col gap-2.5">
      {/* Legend -- always present for two or more series. */}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
        {(
          [
            ["detected", detectedLabel, TREND_HEX.detected],
            ["removed", removedLabel, TREND_HEX.removed],
          ] as const
        ).map(([key, label, color]) => (
          <span key={key} className="flex items-center gap-1.5">
            <span aria-hidden className="inline-block h-0.5 w-4 rounded-full" style={{ backgroundColor: color }} />
            <span className="text-body text-ink-2">{label}</span>
          </span>
        ))}
      </div>

      {/* The hover index is shared, so moving between the two at a resize
          boundary does not reset the reading. */}
      <div className="md:hidden">
        <TrendPlot
          geo={NARROW}
          data={data}
          locale={locale}
          detectedLabel={detectedLabel}
          removedLabel={removedLabel}
          hover={hover}
          setHover={setHover}
        />
      </div>
      <div className="hidden md:block">
        <TrendPlot
          geo={WIDE}
          data={data}
          locale={locale}
          detectedLabel={detectedLabel}
          removedLabel={removedLabel}
          hover={hover}
          setHover={setHover}
        />
      </div>
    </div>
  );
}

function TrendPlot({
  geo,
  data,
  locale,
  detectedLabel,
  removedLabel,
  hover,
  setHover,
}: {
  geo: Geometry;
  data: Array<{ date: string; detected: number; removed: number }>;
  locale: Locale;
  detectedLabel: string;
  removedLabel: string;
  hover: number | null;
  setHover: (i: number | null) => void;
}) {
  const clipId = useId();
  const { W, H, PAD } = geo;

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
  }, [data, W, H, PAD]);

  const active = hover == null ? null : data[hover];

  const fmtDay = (iso: string) =>
    new Intl.DateTimeFormat(locale === "ar" ? "ar-SA" : "en-GB", {
      day: "numeric",
      month: "short",
      numberingSystem: "latn",
    }).format(new Date(iso));

  const dateIdx =
    geo.dateTicks === 2 ? [0, data.length - 1] : [0, Math.floor(data.length / 2), data.length - 1];

  return (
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
              y={geom.y(tv) + geo.fs * 0.35}
              textAnchor="end"
              className="num"
              fontSize={geo.fs}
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
          <path
            d={geom.line("detected")}
            pathLength={1}
            className="draw"
            fill="none"
            stroke={TREND_HEX.detected}
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
          <path
            d={geom.line("removed")}
            pathLength={1}
            /* Half a beat behind the first line, so the eye reads two
               series rather than one thick one. */
            className="draw [animation-delay:90ms]"
            fill="none"
            stroke={TREND_HEX.removed}
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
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

        {/* Direct end labels -- identity without reading the legend. */}
        {(
          [
            ["detected", TREND_HEX.detected],
            ["removed", TREND_HEX.removed],
          ] as const
        ).map(([key, color]) => (
          <text
            key={key}
            x={W - PAD.right + 7}
            y={geom.y(data[data.length - 1][key]) + geo.fs * 0.35}
            fontSize={geo.fs + 0.5}
            fontWeight={600}
            fill={color}
          >
            {data[data.length - 1][key]}
          </text>
        ))}

        {/* Date axis: the ends, plus the midpoint where there is room. */}
        {dateIdx.map((i) => (
          <text
            key={i}
            x={geom.x(i)}
            y={H - 8}
            textAnchor={i === 0 ? "start" : i === data.length - 1 ? "end" : "middle"}
            fontSize={geo.fs}
            fill={INK_HEX.muted}
          >
            {fmtDay(data[i].date)}
          </text>
        ))}
      </svg>

      {/* Tooltip. Positioned in percentages so it tracks the responsive SVG. */}
      {hover != null && active ? (
        <div
          className="pointer-events-none absolute top-0 z-10 w-max rounded-sm border border-border-strong bg-surface px-2.5 py-1.5 shadow-md"
          style={{
            left: `${(geom.x(hover) / W) * 100}%`,
            transform: hover > data.length / 2 ? "translateX(-108%)" : "translateX(8%)",
          }}
        >
          <p className="mb-1 text-meta font-semibold text-ink">{fmtDay(active.date)}</p>
          {(
            [
              [detectedLabel, active.detected, TREND_HEX.detected],
              [removedLabel, active.removed, TREND_HEX.removed],
            ] as const
          ).map(([label, v, color]) => (
            <p key={label} className="flex items-center gap-1.5 text-meta text-ink-2">
              <span
                aria-hidden
                className="marked inline-block size-2 rounded-[1px]"
                style={{ backgroundColor: color, ["--ring" as string]: "rgb(15 23 42 / 0.2)" }}
              />
              <span>{label}</span>
              <span className="num ms-auto ps-2 font-medium text-ink">{v}</span>
            </p>
          ))}
        </div>
      ) : null}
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
      <path
        d={d}
        pathLength={1}
        className="draw"
        fill="none"
        stroke={tone}
        strokeWidth={1.5}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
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
      <div className="flex h-5 w-full gap-0.5 overflow-hidden rounded-xs">
        {stages.map((s) =>
          s.count ? (
            <div
              key={s.label}
              className="marked h-full first:rounded-s-xs last:rounded-e-xs"
              style={{
                flexGrow: s.count,
                backgroundColor: s.color,
                ["--ring" as string]: "rgb(15 23 42 / 0.18)",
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
              style={{ backgroundColor: s.color, ["--ring" as string]: "rgb(15 23 42 / 0.18)" }}
            />
            <span className="text-body text-ink-2">{s.label}</span>
            <span className="num text-body font-medium text-ink">{fmtNum(s.count, locale)}</span>
          </li>
        ))}
      </ul>
      <p className="label border-t border-border pt-2">
        {fmtNum(total, locale)}
      </p>
    </div>
  );
}
