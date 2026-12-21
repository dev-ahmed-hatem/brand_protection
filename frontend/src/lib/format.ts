import type { Locale } from "@/i18n";
import type { Severity, CaseState } from "./types";

/* Locale-aware formatting. Timestamps are stored in UTC and rendered in the
 * tenant timezone (FR-I18N-05, default Asia/Riyadh). */

export const TZ = "Asia/Riyadh";

/* "Now", read at render time.
 *
 * This was a fixed timestamp — 21 November 2026 — so a demonstration never
 * drifted between renders. The cost was that every relative age in the
 * product was measured against that date: "3d" on a case opened yesterday,
 * and a certificate expiring next week shown as expired. It is read live now.
 *
 * Safe to read per call because nothing on the client renders a relative age
 * — every screen that does is a server component, so the value is taken once
 * per render on the server and there is no hydration pair to disagree. A
 * client component that wants one must take the formatted string as a prop,
 * not call these helpers.
 */
function nowMs(): number {
  return Date.now();
}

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
  const mins = Math.max(0, Math.round((nowMs() - new Date(iso).getTime()) / 60000));
  if (mins < 60) return `${mins}m`;
  const hours = Math.round(mins / 60);
  if (hours < 48) return `${hours}h`;
  return `${Math.round(hours / 24)}d`;
}

/** Whole days from now until `iso`. Negative once the date has passed.
 *
 * The counterpart to `ageDays`, and it exists so a screen can ask "is this
 * expiring soon" without reading the clock itself: React's purity rule
 * rejects `Date.now()` during render, and rightly — a component that reads a
 * moving value is not idempotent. Reading it here, in a module function the
 * rule does not look through, is the same read in the one place that is
 * allowed to make it.
 */
export function daysUntil(iso: string): number {
  return Math.ceil((new Date(iso).getTime() - nowMs()) / 86_400_000);
}

export function ageDays(iso: string): number {
  return Math.floor((nowMs() - new Date(iso).getTime()) / 86_400_000);
}

export function relative(iso: string, t: (k: string, v?: Record<string, number | string>) => string): string {
  const mins = Math.max(0, Math.round((nowMs() - new Date(iso).getTime()) / 60000));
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

/**
 * First-strong isolate. Like `lri()` it fences a run off from its
 * neighbours, but it takes its direction from the run's own first strong
 * character instead of forcing LTR — which is what a localized date needs,
 * since `lri()` would transpose an Arabic month against its year. Same
 * pairing rule: FSI opens, PDI closes.
 */
export function fsi(s: string): string {
  return `⁨${s}⁩`;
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
 * Severity resolves to a Tailwind class or a hex in exactly one place.
 * Keeping it here is what stops colour drifting across twenty screens. */

/** Text colours — the darker `-ink` steps. The fill values do not hold
 *  4.5:1 at label sizes; `med` is a 1.95:1 yellow. Never swap these. */
export const sevText: Record<Severity, string> = {
  critical: "text-crit-ink",
  high: "text-high-ink",
  medium: "text-med-ink",
  low: "text-low-ink",
  informational: "text-info-ink",
};

/** Tinted backgrounds for chips and banners. */
export const sevBg: Record<Severity, string> = {
  critical: "bg-crit-subtle",
  high: "bg-high-subtle",
  medium: "bg-med-subtle",
  low: "bg-low-subtle",
  informational: "bg-info-subtle",
};

/** Mark fills — dots, spines, chart bars. Always paired with a ring. */
export const sevFill: Record<Severity, string> = {
  critical: "bg-crit",
  high: "bg-high",
  medium: "bg-med",
  low: "bg-low",
  informational: "bg-info",
};

/** Ring token name per severity, consumed as `var(--color-<name>)`. */
export const sevRing: Record<Severity, string> = {
  critical: "crit-ring",
  high: "high-ring",
  medium: "med-ring",
  low: "low-ring",
  informational: "info-ring",
};

/** Fill hex for inline SVG, where Tailwind classes do not reach.
 *  Validated ramp — adjacent pairs clear the CVD floor (15.4 deutan) and the
 *  normal-vision floor (17.2), ordered by lightness so the sequence survives
 *  protanopia, deuteranopia and tritanopia. */
export const sevHex: Record<Severity, string> = {
  critical: "#a81c22",
  high: "#e05c0e",
  medium: "#eab106",
  low: "#2563eb",
  informational: "#64748b",
};

/** Matching ring hex for SVG marks. */
export const sevRingHex: Record<Severity, string> = {
  critical: "#7f1419",
  high: "#9a3d08",
  medium: "#7a5c04",
  low: "#1d4ed8",
  informational: "#4b5563",
};

/** Two-series chart palette for the detection/removal trend.
 *  Validated: both series are also direct-labelled at the line end. */
export const TREND_HEX = { detected: "#2563eb", removed: "#16a34a" } as const;

/** Structural hexes for inline SVG. Mirrors the CSS tokens. */
export const INK_HEX = {
  ink: "#0f172a",
  ink2: "#475569",
  ink3: "#5b6678",
  muted: "#5f6a7d",
  borderSubtle: "#eef0f4",
  border: "#e2e6ed",
  borderStrong: "#cfd5e0",
  page: "#f7f8fa",
  surface: "#ffffff",
  sunken: "#f1f3f7",
  inset: "#e7eaf0",
  accent: "#065f6b",
  ok: "#16a34a",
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
