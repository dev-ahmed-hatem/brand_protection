import type { Locale } from "@/i18n";
import type { Severity, CaseState } from "./types";

/* Locale-aware formatting. Timestamps are stored in UTC and rendered in the
 * tenant timezone (FR-I18N-05, default Asia/Riyadh). */

export const TZ = "Asia/Riyadh";

/** Fixed "now" so a demo never drifts between renders or between server and
 *  client. Swap for Date.now() when the real API lands. */
export const NOW = new Date("2026-11-21T09:40:00Z");

const localeTag = (l: Locale) => (l === "ar" ? "ar-SA" : "en-GB");

export function fmtDate(iso: string, locale: Locale): string {
  return new Intl.DateTimeFormat(localeTag(locale), {
    day: "numeric",
    month: "short",
    year: "numeric",
    timeZone: TZ,
    numberingSystem: "latn",
  }).format(new Date(iso));
}

export function fmtDateTime(iso: string, locale: Locale): string {
  return new Intl.DateTimeFormat(localeTag(locale), {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: TZ,
    numberingSystem: "latn",
  }).format(new Date(iso));
}

export function fmtTime(iso: string, locale: Locale): string {
  return new Intl.DateTimeFormat(localeTag(locale), {
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
    timeZone: TZ,
    numberingSystem: "latn",
  }).format(new Date(iso));
}

export function fmtNum(n: number, locale: Locale, opts?: Intl.NumberFormatOptions): string {
  return new Intl.NumberFormat(localeTag(locale), {
    numberingSystem: "latn",
    ...opts,
  }).format(n);
}

export function fmtMoney(n: number, locale: Locale): string {
  return new Intl.NumberFormat(localeTag(locale), {
    style: "currency",
    currency: "USD",
    numberingSystem: "latn",
    maximumFractionDigits: 2,
  }).format(n);
}

export function fmtPct(n: number, locale: Locale, digits = 0): string {
  return new Intl.NumberFormat(localeTag(locale), {
    style: "percent",
    numberingSystem: "latn",
    maximumFractionDigits: digits,
  }).format(n);
}

/** Compact relative age, e.g. "4h", "3d". Kept short for table columns. */
export function age(iso: string): string {
  const mins = Math.max(0, Math.round((NOW.getTime() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins}m`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours}h`;
  return `${Math.round(hours / 24)}d`;
}

export function ageDays(iso: string): number {
  return Math.floor((NOW.getTime() - new Date(iso).getTime()) / 86_400_000);
}

export function relative(iso: string, t: (k: string, v?: Record<string, number | string>) => string): string {
  const mins = Math.max(0, Math.round((NOW.getTime() - new Date(iso).getTime()) / 60000));
  if (mins < 2) return t("time.justNow");
  if (mins < 60) return t("time.minutesAgo", { n: mins });
  const hours = Math.round(mins / 60);
  if (hours < 48) return t("time.hoursAgo", { n: hours });
  return t("time.daysAgo", { n: Math.round(hours / 24) });
}

/**
 * Wrap a string in Unicode isolate controls (U+2066 LRI … U+2069 PDI) so an
 * embedded Latin/numeric run keeps its own direction inside Arabic prose.
 *
 * Use this ONLY for plain-string props — `hint`, `title`, `aria-label` —
 * where the `<Num>` element is not an option. In rendered markup prefer
 * `<Num>`: it is visible in review, whereas these controls are invisible.
 *
 * The pairing matters: LRI opens, PDI closes. Emitting them out of order
 * terminates an isolate that was never opened and the run reorders anyway.
 */
export function lri(s: string): string {
  return `⁦${s}⁩`;
}

/** Shorten a hash for display while keeping enough to be checkable by eye. */
export function shortHash(sha: string): string {
  return `${sha.slice(0, 10)}…${sha.slice(-6)}`;
}

export function fmtBytes(n: number, locale: Locale): string {
  if (n < 1024) return `${fmtNum(n, locale)} B`;
  if (n < 1024 * 1024) return `${fmtNum(n / 1024, locale, { maximumFractionDigits: 0 })} KB`;
  return `${fmtNum(n / 1048576, locale, { maximumFractionDigits: 1 })} MB`;
}

export function fmtDuration(sec: number, locale: Locale): string {
  if (sec < 60) return `${fmtNum(sec, locale)}s`;
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  if (m < 60) return s ? `${m}m ${s}s` : `${m}m`;
  return `${Math.floor(m / 60)}h ${m % 60}m`;
}

/* ── Token maps ──────────────────────────────────────────────────────────
 * Severity and state each map to a Tailwind class triple. Keeping these in
 * one place is what stops colour drifting across twenty screens. */

/** Text colours. These are the darker `-ink` steps: the chart-fill values
 *  do not hold 4.5:1 at label sizes. See the severity block in globals.css. */
export const sevText: Record<Severity, string> = {
  critical: "text-crit-ink",
  high: "text-high-ink",
  medium: "text-med-ink",
  low: "text-low-ink",
  informational: "text-info-ink",
};

export const sevBg: Record<Severity, string> = {
  critical: "bg-crit-soft",
  high: "bg-high-soft",
  medium: "bg-med-soft",
  low: "bg-low-soft",
  informational: "bg-info-soft",
};

export const sevFill: Record<Severity, string> = {
  critical: "bg-crit",
  high: "bg-high",
  medium: "bg-med",
  low: "bg-low",
  informational: "bg-info",
};

/** Ring token name per severity, consumed as `var(--color-<name>)`.
 *  Every swatch and chart bar draws this 1px boundary: the medium step is a
 *  light amber (2.17:1) because separating it from `high` demands that
 *  lightness, so the mark's legibility rests on its ring, not its fill. */
export const sevRing: Record<Severity, string> = {
  critical: "crit-ring",
  high: "high-ring",
  medium: "med-ring",
  low: "low-ring",
  informational: "info-ring",
};

/** Fill hex values for inline SVG, where Tailwind classes do not reach.
 *  Validated ramp — ordered by lightness, adjacent pairs clear both the CVD
 *  floor and the normal-vision floor (worst 15.3 normal / 13.3 protan). */
export const sevHex: Record<Severity, string> = {
  critical: "#93211a",
  high: "#c45a18",
  medium: "#d9a520",
  low: "#2d6db0",
  informational: "#7e786a",
};

/** Matching ring hex for SVG marks. */
export const sevRingHex: Record<Severity, string> = {
  critical: "#731a14",
  high: "#9c4512",
  medium: "#8a6508",
  low: "#235789",
  informational: "#5f5a50",
};

/** Two-series chart palette for the detection/removal trend.
 *  Validated: ΔE 19.7 normal, 18.4 deutan. Both series are direct-labelled. */
export const TREND_HEX = { detected: "#2d6db0", removed: "#1f6b33" } as const;

export const INK_HEX = {
  ink: "#15140f",
  ink2: "#45433e",
  ink3: "#656158",
  muted: "#726e64",
  hairline: "#e0dcd3",
  line: "#d6d1c6",
  rule: "#bdb7a9",
  page: "#e8e5de",
  surface: "#fcfbf8",
  surface2: "#f3f1ea",
  surface3: "#e6e2d9",
  accent: "#1c5fa8",
} as const;

/** Resolved states read as settled, not as another severity. */
export function stateTone(state: CaseState): "open" | "waiting" | "good" | "bad" | "muted" {
  switch (state) {
    case "pending_approval":
    case "submitted":
    case "under_review":
      return "waiting";
    case "resolved_removed":
      return "good";
    case "resolved_rejected":
      return "bad";
    case "closed_false_positive":
    case "closed_no_action":
      return "muted";
    default:
      return "open";
  }
}
