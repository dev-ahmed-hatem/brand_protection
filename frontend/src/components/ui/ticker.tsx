"use client";

import { useEffect, useRef } from "react";
import type { Locale } from "@/i18n";
import { fmtNum } from "@/lib/format";

/* ─────────────────────────────────────────────────────────────────────────
 * A figure that counts up to itself once, on arrival.
 *
 * Three things make this safe to put on a compliance console, and all three
 * are the reason it is written this way rather than with useState:
 *
 *   · The server renders the FINAL number. If JavaScript never arrives, if
 *     hydration fails, if the reader has scripting off — the correct figure
 *     is already in the HTML. The animation is an enhancement over a
 *     correct page, never the thing that produces one.
 *
 *   · It writes `textContent` from inside a ref rather than driving React
 *     state. A state-driven count re-renders the tree sixty times a second
 *     and, worse, would momentarily render 0 after hydration — a visible
 *     flash of the wrong number on a page about case counts.
 *
 *   · It runs once per mount and never on an update. A figure that
 *     re-animates because something elsewhere on the page changed would be
 *     actively misleading.
 *
 * It also stops dead under `prefers-reduced-motion`. The CSS kill-switch in
 * globals.css cannot reach a JavaScript animation, so this asks directly.
 * ───────────────────────────────────────────────────────────────────────── */

const DURATION = 600;

export function Ticker({
  value,
  locale,
  opts,
}: {
  value: number;
  locale: Locale;
  opts?: Intl.NumberFormatOptions;
}) {
  const ref = useRef<HTMLSpanElement>(null);
  // Formatting options arrive as a fresh object each render; freeze the first
  // one so the effect's dependency list cannot retrigger the animation.
  const frozen = useRef(opts);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    // Nothing to count through, and 0 -> 0 would still cost a frame.
    if (!Number.isFinite(value) || value === 0) return;

    const final = fmtNum(value, locale, frozen.current);
    const decimals = frozen.current?.maximumFractionDigits ?? 0;
    let raf = 0;
    let start: number | null = null;

    const frame = (now: number) => {
      if (start === null) start = now;
      const t = Math.min(1, (now - start) / DURATION);
      // Matches --ease-out closely enough that the figure and the card it
      // sits in feel like one movement.
      const eased = 1 - (1 - t) ** 3;
      if (t < 1) {
        const n = value * eased;
        el.textContent = fmtNum(
          decimals ? Number(n.toFixed(decimals)) : Math.round(n),
          locale,
          frozen.current,
        );
        raf = requestAnimationFrame(frame);
      } else {
        // Land on the formatted final value, never on a rounded guess.
        el.textContent = final;
      }
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
    // `value` and `locale` only: a change to either is a genuinely different
    // figure, and re-counting is then the right response.
  }, [value, locale]);

  return (
    <span ref={ref} suppressHydrationWarning>
      {fmtNum(value, locale, opts)}
    </span>
  );
}
