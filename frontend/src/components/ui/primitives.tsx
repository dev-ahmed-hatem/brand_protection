import type { ReactNode } from "react";
import type { CaseState, Milestone, Severity } from "@/lib/types";
import { sevBg, sevFill, sevRing, sevText, shortHash, stateTone } from "@/lib/format";

/** Minimal class joiner. Avoids a dependency for something this small. */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/* ── Bidirectional text helpers ─────────────────────────────────────────
 * These two exist because RTL correctness cannot be left to per-screen
 * vigilance. Use them and the Arabic locale is right by construction. */

/**
 * Wraps any run containing digits. ALWAYS use this for a composite numeric
 * expression — `115 / 130`, `38 / 50`, `6/6`, `RPO 6h · RTO 4h`, a date
 * range, an IP, a version.
 *
 * Why it matters: in an Arabic paragraph the bidi algorithm treats `/`,
 * `-`, `·` and `—` as neutral and resolves them to the paragraph's RTL
 * direction, so `115 / 130` renders as `130 / 115`. Isolating the run
 * fixes it. Two numbers written as separate JSX children with a literal
 * separator between them are two runs and WILL reorder — so put the whole
 * expression inside one `<Num>`, not one per number.
 */
export function Num({
  children,
  className,
  block,
}: {
  children: ReactNode;
  className?: string;
  /** Set when the value sits in a stretched flex/grid cell. Keeps the box
   *  shrink-to-fit so the parent's direction places it, instead of the
   *  span's own LTR direction pinning it to the left in Arabic. */
  block?: boolean;
  }) {
  return <span className={cn("num", block && "self-start", className)}>{children}</span>;
}

/**
 * Direction-aware chevron. Points inline-end (right in English, left in
 * Arabic) and, when `open`, rotates to point down in BOTH directions.
 *
 * Hand-rolling the rotation is deliberate: the obvious Tailwind spelling,
 * `rtl:-scale-x-100 rtl:group-open:rotate-90`, composes to
 * `scaleX(-1) rotate(90deg)` and makes the open arrow point UP in Arabic.
 */
export function Chevron({
  open,
  className,
  size = 12,
}: {
  open?: boolean;
  className?: string;
  size?: number;
}) {
  return (
    <svg
      viewBox="0 0 16 16"
      aria-hidden
      style={{ width: size, height: size }}
      className={cn(
        "shrink-0 transition-transform duration-150",
        // Mirror the glyph for RTL, then rotate toward the reader's "down".
        open ? "rotate-90 rtl:rotate-90" : "rtl:-scale-x-100",
        className,
      )}
      fill="none"
    >
      <path
        d="M6 3l5 5-5 5"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/* ── Surfaces ────────────────────────────────────────────────────────────
 * Depth comes from the surface stack (page → card → inset), not shadow.
 * Shadows are reserved for things that genuinely float. */

export function Card({
  children,
  className,
  as: Tag = "section",
  tone = "raised",
}: {
  children: ReactNode;
  className?: string;
  as?: "section" | "div" | "article" | "aside";
  /** `raised` lifts off the page; `flush` sits level with it. */
  tone?: "raised" | "flush";
}) {
  return (
    <Tag
      className={cn(
        "rounded-[var(--radius-card)] border print-break",
        tone === "raised"
          ? "border-line bg-surface shadow-[0_1px_0_0_rgba(21,20,15,0.03)]"
          : "border-hairline bg-surface-2",
        className,
      )}
    >
      {children}
    </Tag>
  );
}

/** Card header: serif title, optional caption and trailing slot. */
export function CardHead({
  title,
  caption,
  trailing,
  dense,
}: {
  title: ReactNode;
  caption?: ReactNode;
  trailing?: ReactNode;
  dense?: boolean;
}) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-line",
        dense ? "px-4 py-2.5" : "px-5 py-3.5",
      )}
    >
      <div className="min-w-0">
        <h2 className="display text-[15px] leading-snug">{title}</h2>
        {caption ? (
          <p className="mt-0.5 text-[12.5px] leading-snug text-ink-3">{caption}</p>
        ) : null}
      </div>
      {trailing ? <div className="shrink-0">{trailing}</div> : null}
    </div>
  );
}

export function CardBody({
  children,
  className,
  pad = true,
}: {
  children: ReactNode;
  className?: string;
  pad?: boolean;
}) {
  return <div className={cn(pad && "px-5 py-4", className)}>{children}</div>;
}

/** Page-level section heading, used between cards.
 *  The hairline beneath it is what gives a long page its editorial rhythm. */
export function SectionHead({
  title,
  caption,
  trailing,
}: {
  title: ReactNode;
  caption?: ReactNode;
  trailing?: ReactNode;
}) {
  return (
    <div className="mb-1 flex flex-wrap items-end justify-between gap-x-6 gap-y-2 border-b border-rule pb-3">
      <div className="min-w-0">
        <h2 className="display text-[19px] leading-tight">{title}</h2>
        {caption ? (
          <p className="mt-1.5 max-w-[66ch] text-[13px] leading-relaxed text-ink-3">{caption}</p>
        ) : null}
      </div>
      {trailing ? <div className="shrink-0 pb-0.5">{trailing}</div> : null}
    </div>
  );
}

/* ── Severity and state ──────────────────────────────────────────────────
 * Severity always carries its text label — colour is never the sole
 * channel (WCAG 1.4.1) — and every swatch carries a ring in a darker shade
 * of its own hue, so the medium step's light amber fill is still a defined
 * mark on any surface. */

function swatch(severity: Severity, size: string) {
  return (
    <span
      aria-hidden
      className={cn("marked inline-block shrink-0 rounded-[1px]", sevFill[severity], size)}
      style={{ ["--ring" as string]: `var(--color-${sevRing[severity]})` }}
    />
  );
}

export function SeverityChip({
  severity,
  label,
  size = "md",
}: {
  severity: Severity;
  label: string;
  size?: "sm" | "md";
}) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      {swatch(severity, size === "sm" ? "size-2" : "size-2.5")}
      <span
        className={cn(
          "font-semibold",
          sevText[severity],
          size === "sm" ? "text-[11.5px]" : "text-[12.5px]",
        )}
      >
        {label}
      </span>
    </span>
  );
}

/** Larger severity treatment for a case header. */
export function SeverityBanner({ severity, label }: { severity: Severity; label: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-2 rounded-[var(--radius-ctl)] px-2.5 py-1",
        sevBg[severity],
      )}
    >
      {swatch(severity, "size-2.5")}
      <span className={cn("label !tracking-[0.1em]", sevText[severity])}>{label}</span>
    </span>
  );
}

export function StateChip({ state, label }: { state: CaseState; label: string }) {
  const tone = stateTone(state);
  const toneClass = {
    open: "border-line bg-surface-2 text-ink-2",
    waiting: "border-accent-line bg-accent-soft text-accent-ink",
    good: "border-ok/30 bg-ok-soft text-ok-ink",
    bad: "border-crit/30 bg-crit-soft text-crit-ink",
    muted: "border-hairline bg-surface-2 text-muted",
  }[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center whitespace-nowrap rounded-[var(--radius-ctl)] border px-1.5 py-0.5 text-[11.5px] font-medium",
        toneClass,
      )}
    >
      {label}
    </span>
  );
}

/** Milestone tag. Present so a demo never implies an M3 capability ships
 *  with the M1 MVP. */
export function MilestoneTag({ milestone }: { milestone: Milestone }) {
  const tone =
    milestone === "M1"
      ? "border-ok/35 text-ok-ink"
      : milestone === "M2"
        ? "border-accent-line text-accent"
        : "border-rule text-ink-3";
  return (
    <span
      className={cn(
        "num inline-flex items-center rounded-[2px] border px-1 py-px text-[10px] font-semibold tracking-wide",
        tone,
      )}
      title={`Delivered at milestone ${milestone}`}
    >
      {milestone}
    </span>
  );
}

/* ── Tables ──────────────────────────────────────────────────────────────
 * Hairline rows, no zebra striping, no outer box. Header is small-caps
 * over the strongest rule. Every table sits in its own horizontal scroll
 * container so the page itself never scrolls sideways at phone width. */

export function TableWrap({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <div className={cn("-mx-px overflow-x-auto", className)}>
      <table className="w-full min-w-[640px] border-collapse text-[13px]">{children}</table>
    </div>
  );
}

export function TH({
  children,
  align = "start",
  width,
  className,
}: {
  children?: ReactNode;
  align?: "start" | "end" | "center";
  width?: string;
  className?: string;
}) {
  return (
    <th
      scope="col"
      style={width ? { width } : undefined}
      className={cn(
        "label border-b border-rule px-3 pb-2 pt-0 align-bottom",
        align === "end" ? "text-end" : align === "center" ? "text-center" : "text-start",
        className,
      )}
    >
      {children}
    </th>
  );
}

export function TD({
  children,
  align = "start",
  className,
  colSpan,
}: {
  children?: ReactNode;
  align?: "start" | "end" | "center";
  className?: string;
  colSpan?: number;
}) {
  return (
    <td
      colSpan={colSpan}
      className={cn(
        "border-b border-hairline px-3 py-2.5 align-top",
        align === "end" ? "text-end" : align === "center" ? "text-center" : "text-start",
        className,
      )}
    >
      {children}
    </td>
  );
}

/** Table row with the warmed hover tint. */
export function TR({ children, className }: { children: ReactNode; className?: string }) {
  return <tr className={cn("row-hover", className)}>{children}</tr>;
}

/* ── Metrics ─────────────────────────────────────────────────────────────
 * One number, large and quiet, with a small-caps caption above it. The
 * value is `self-start` so it shrinks to content: in a stretched flex
 * column an LTR-isolated number would otherwise pin to the left edge while
 * its Arabic caption sat right. */

export function StatTile({
  caption,
  value,
  hint,
  tone = "ink",
  trailing,
}: {
  caption: string;
  value: ReactNode;
  hint?: string;
  tone?: "ink" | "crit" | "accent" | "ok";
  trailing?: ReactNode;
}) {
  const toneClass = {
    ink: "text-ink",
    crit: "text-crit-ink",
    accent: "text-accent",
    ok: "text-ok-ink",
  }[tone];
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className="label">{caption}</span>
      <Num block className={cn("text-[30px] font-medium leading-none tracking-tight", toneClass)}>
        {value}
      </Num>
      {hint ? <span className="text-[12px] leading-snug text-ink-3">{hint}</span> : null}
      {trailing}
    </div>
  );
}

/** Horizontal proportion bar — quota usage, score, confidence. */
export function Meter({
  value,
  max = 1,
  tone = "accent",
  label,
  className,
}: {
  value: number;
  max?: number;
  tone?: "accent" | "crit" | "high" | "med" | "ok" | "ink";
  label?: string;
  className?: string;
}) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  const fill = {
    accent: "bg-accent",
    crit: "bg-crit",
    high: "bg-high",
    med: "bg-med",
    ok: "bg-ok",
    ink: "bg-ink-2",
  }[tone];
  const ring = {
    accent: "var(--color-accent-ink)",
    crit: "var(--color-crit-ring)",
    high: "var(--color-high-ring)",
    med: "var(--color-med-ring)",
    ok: "var(--color-ok-ink)",
    ink: "var(--color-ink)",
  }[tone];
  return (
    <div
      className={cn(
        "h-1.5 w-full overflow-hidden rounded-full bg-surface-3 shadow-[inset_0_0_0_1px_rgba(21,20,15,0.05)]",
        className,
      )}
      role="meter"
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-label={label}
    >
      <div
        className={cn("marked h-full rounded-full", fill)}
        style={{ inlineSize: `${pct}%`, ["--ring" as string]: ring }}
      />
    </div>
  );
}

/* ── Controls ────────────────────────────────────────────────────────────
 * This is a non-functional demonstration build: controls are styled and
 * focusable but inert. Keeping them in one place means wiring them up later
 * touches these components, not forty call sites. */

export function Button({
  children,
  variant = "default",
  size = "md",
  disabled,
  title,
  className,
}: {
  children: ReactNode;
  variant?: "default" | "primary" | "quiet" | "danger";
  size?: "sm" | "md";
  disabled?: boolean;
  title?: string;
  className?: string;
}) {
  const base =
    "inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-ctl)] border font-medium transition-colors duration-100 disabled:cursor-not-allowed disabled:opacity-45";
  const variantClass = {
    default:
      "border-line bg-surface text-ink shadow-[0_1px_0_0_rgba(21,20,15,0.04)] hover:border-rule hover:bg-surface-2",
    primary:
      "border-accent-ink bg-accent text-white shadow-[0_1px_0_0_rgba(16,58,105,0.25)] hover:bg-accent-ink",
    quiet: "border-transparent bg-transparent text-ink-2 hover:bg-surface-2 hover:text-ink",
    danger: "border-crit/35 bg-crit-soft text-crit-ink hover:border-crit/55",
  }[variant];
  const sizeClass = size === "sm" ? "px-2 py-1 text-[12px]" : "px-3 py-1.5 text-[13px]";
  return (
    <button
      type="button"
      disabled={disabled}
      title={title}
      className={cn(base, variantClass, sizeClass, className)}
    >
      {children}
    </button>
  );
}

export function FieldLabel({ children, hint }: { children: ReactNode; hint?: string }) {
  return (
    <span className="flex flex-col gap-0.5">
      <span className="label">{children}</span>
      {hint ? (
        <span className="text-[12px] font-normal normal-case tracking-normal text-ink-3">
          {hint}
        </span>
      ) : null}
    </span>
  );
}

export function Input({
  value,
  placeholder,
  mono,
  className,
}: {
  value?: string;
  placeholder?: string;
  mono?: boolean;
  className?: string;
}) {
  return (
    <input
      type="text"
      defaultValue={value}
      placeholder={placeholder}
      className={cn(
        "focus-inset w-full rounded-[var(--radius-ctl)] border border-line bg-surface px-2.5 py-1.5 text-[13px] text-ink shadow-[inset_0_1px_2px_rgba(21,20,15,0.04)] placeholder:text-muted",
        mono && "num",
        className,
      )}
    />
  );
}

export function Select({
  value,
  options,
  className,
}: {
  value?: string;
  options: Array<{ value: string; label: string }>;
  className?: string;
}) {
  return (
    <select
      defaultValue={value}
      className={cn(
        "focus-inset w-full appearance-none rounded-[var(--radius-ctl)] border border-line bg-surface bg-[length:14px] bg-[right_0.5rem_center] bg-no-repeat px-2.5 py-1.5 pe-7 text-[13px] text-ink shadow-[inset_0_1px_2px_rgba(21,20,15,0.04)] rtl:bg-[left_0.5rem_center] rtl:pe-2.5 rtl:ps-7",
        className,
      )}
      style={{
        backgroundImage:
          "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='%23656158'%3E%3Cpath d='M4 6l4 4 4-4z'/%3E%3C/svg%3E\")",
      }}
    >
      {options.map((o) => (
        <option key={o.value} value={o.value}>
          {o.label}
        </option>
      ))}
    </select>
  );
}

export function Toggle({ on, label }: { on: boolean; label: string }) {
  return (
    <span className="inline-flex items-center gap-2">
      <span
        role="switch"
        aria-checked={on}
        aria-label={label}
        tabIndex={0}
        className={cn(
          "relative inline-block h-[18px] w-8 shrink-0 rounded-full border transition-colors",
          on
            ? "border-accent-ink bg-accent"
            : "border-line bg-surface-3 shadow-[inset_0_1px_2px_rgba(21,20,15,0.07)]",
        )}
      >
        <span
          className={cn(
            "absolute top-[2px] size-[12px] rounded-full bg-white shadow-[0_1px_1px_rgba(21,20,15,0.2)] transition-all",
            on ? "start-[16px]" : "start-[2px]",
          )}
        />
      </span>
    </span>
  );
}

/* ── Notes and empty states ─────────────────────────────────────────────
 * The "note" is load-bearing in this product: it is where the platform
 * states its own guarantees (no auto-approval, hash verification, tenant
 * isolation). Styled as a marginal annotation, not a coloured alert box. */

export function Note({
  children,
  tone = "neutral",
  icon,
}: {
  children: ReactNode;
  tone?: "neutral" | "accent" | "warn" | "good";
  icon?: ReactNode;
}) {
  const toneClass = {
    neutral: "border-s-rule text-ink-2",
    accent: "border-s-accent text-accent-ink",
    warn: "border-s-med-ring text-ink-2",
    good: "border-s-ok text-ink-2",
  }[tone];
  return (
    <p className={cn("flex gap-2 border-s-2 ps-3 text-[12.5px] leading-relaxed", toneClass)}>
      {icon ? <span className="mt-px shrink-0">{icon}</span> : null}
      <span>{children}</span>
    </p>
  );
}

/** Empty state. The rule above the text is what stops it reading as a
 *  broken region — it looks like the end of a section, not a failure. */
export function EmptyState({
  title,
  hint,
  action,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center px-5 py-14 text-center">
      <span aria-hidden className="mb-4 h-px w-10 bg-rule" />
      <p className="display text-[15px] text-ink-2">{title}</p>
      {hint ? <p className="mx-auto mt-1.5 max-w-[48ch] text-[13px] text-ink-3">{hint}</p> : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

/** Loading placeholder. Sized in text lines so it occupies the same space
 *  the real content will, which prevents layout shift on the real API. */
export function Skeleton({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div className={cn("flex flex-col gap-2", className)} aria-hidden>
      {Array.from({ length: lines }).map((_, i) => (
        <span
          key={i}
          className="block h-3 rounded-[2px] bg-surface-3"
          style={{ inlineSize: `${100 - (i % 3) * 14}%` }}
        />
      ))}
    </div>
  );
}

/* ── Identifiers ─────────────────────────────────────────────────────────
 * Domains are rendered in mono because that is what makes an inserted
 * hyphen or a swapped character visible. A confusable identifier carries
 * an explicit warning plus its punycode form (FR-DOM-02). */

export function Identifier({
  value,
  punycode,
  confusable,
  className,
}: {
  value: string;
  punycode?: string;
  confusable?: boolean;
  className?: string;
}) {
  return (
    <span className={cn("inline-flex flex-col items-start gap-0.5", className)}>
      <span className="flex items-center gap-1.5">
        <span className="ident font-medium text-ink">{value}</span>
        {confusable ? (
          <span
            className="shrink-0 rounded-[2px] border border-med-ring/45 bg-med-soft px-1 py-px font-sans text-[9.5px] font-bold uppercase tracking-wider text-med-ink"
            title="Contains confusable characters"
          >
            confusable
          </span>
        ) : null}
      </span>
      {punycode ? <span className="ident text-[11px] text-ink-3">{punycode}</span> : null}
    </span>
  );
}

/** A hash, shortened, with its verification state. */
export function Hash({ sha, verified, label }: { sha: string; verified?: boolean; label?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5" title={sha}>
      {label ? <span className="label">{label}</span> : null}
      <span className="ident text-[11.5px] text-ink-2">{shortHash(sha)}</span>
      {verified ? (
        <svg viewBox="0 0 16 16" aria-hidden className="size-3 shrink-0 text-ok" fill="none">
          <path
            d="M3 8.5l3.2 3.2L13 5"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      ) : null}
    </span>
  );
}

/** Tenant mark used in place of a logo file. */
export function TenantMark({
  mark,
  accent,
  size = "md",
}: {
  mark: string;
  accent: string;
  size?: "sm" | "md" | "lg";
}) {
  const dim = { sm: "size-5 text-[9.5px]", md: "size-7 text-[11px]", lg: "size-10 text-[14px]" }[
    size
  ];
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-[3px] font-mono font-semibold tracking-tight text-white shadow-[inset_0_0_0_1px_rgba(21,20,15,0.12)]",
        dim,
      )}
      style={{ backgroundColor: accent, direction: "ltr" }}
    >
      {mark}
    </span>
  );
}

/** Key/value row used throughout case detail and admin panels. */
export function DataRow({
  label,
  children,
  mono,
}: {
  label: string;
  children: ReactNode;
  mono?: boolean;
}) {
  return (
    <div className="grid grid-cols-1 gap-x-4 gap-y-0.5 border-b border-hairline py-2 last:border-0 sm:grid-cols-[minmax(130px,34%)_1fr]">
      <dt className="label pt-0.5">{label}</dt>
      <dd className={cn("min-w-0 text-[13px] text-ink", mono && "ident")}>{children}</dd>
    </div>
  );
}
