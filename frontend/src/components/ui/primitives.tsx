import type { ReactNode } from "react";
import type { CaseState, Milestone, Severity } from "@/lib/types";
import { sevBg, sevFill, sevText, shortHash, stateTone } from "@/lib/format";

/** Minimal class joiner. Avoids a dependency for something this small. */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/* ── Surfaces ────────────────────────────────────────────────────────────
 * A card is a hairline box on warm paper. No shadow, no gradient. */

export function Card({
  children,
  className,
  as: Tag = "section",
}: {
  children: ReactNode;
  className?: string;
  as?: "section" | "div" | "article" | "aside";
}) {
  return (
    <Tag
      className={cn(
        "rounded-[var(--radius-card)] border border-line bg-surface print-break",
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

/** Page-level section heading, used between cards. */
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
    <div className="mb-3 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
      <div className="min-w-0">
        <h2 className="display text-[17px]">{title}</h2>
        {caption ? <p className="mt-1 max-w-[62ch] text-[13px] text-ink-3">{caption}</p> : null}
      </div>
      {trailing ? <div className="shrink-0">{trailing}</div> : null}
    </div>
  );
}

/* ── Severity and state ──────────────────────────────────────────────────
 * Severity always carries its text label — colour is never the sole
 * channel (WCAG 1.4.1). The chip is a small square plus a word, not a
 * filled pill, which keeps a dense table calm. */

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
      <span
        aria-hidden
        className={cn("inline-block shrink-0 rounded-[1px]", sevFill[severity], size === "sm" ? "size-2" : "size-2.5")}
      />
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
      <span aria-hidden className={cn("inline-block size-2.5 rounded-[1px]", sevFill[severity])} />
      <span className={cn("label !tracking-[0.1em]", sevText[severity])}>{label}</span>
    </span>
  );
}

export function StateChip({ state, label }: { state: CaseState; label: string }) {
  const tone = stateTone(state);
  const toneClass = {
    open: "border-line bg-surface-2 text-ink-2",
    waiting: "border-accent-line bg-accent-soft text-accent-ink",
    good: "border-ok/25 bg-ok-soft text-ok",
    bad: "border-crit/25 bg-crit-soft text-crit",
    muted: "border-line bg-surface-2 text-muted",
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
      ? "border-ok/30 text-ok"
      : milestone === "M2"
        ? "border-accent-line text-accent"
        : "border-rule text-ink-3";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-[2px] border px-1 py-px font-mono text-[10px] font-semibold tracking-wide",
        tone,
      )}
      title={`Delivered at milestone ${milestone}`}
    >
      {milestone}
    </span>
  );
}

/* ── Tables ──────────────────────────────────────────────────────────────
 * Hairline rows, no zebra striping, no outer box. Header is small-caps.
 * Every table sits in its own horizontal scroll container so the page
 * itself never scrolls sideways at phone width. */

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
        "label border-b border-rule px-3 pb-2 pt-0 align-bottom font-semibold",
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
        "border-b border-line px-3 py-2.5 align-top",
        align === "end" ? "text-end" : align === "center" ? "text-center" : "text-start",
        className,
      )}
    >
      {children}
    </td>
  );
}

/* ── Metrics ─────────────────────────────────────────────────────────────
 * One number, large and quiet, with a small-caps caption above it. The
 * number uses tabular mono so a row of tiles aligns on the baseline. */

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
    crit: "text-crit",
    accent: "text-accent",
    ok: "text-ok",
  }[tone];
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <span className="label">{caption}</span>
      <span className={cn("num text-[30px] font-medium leading-none tracking-tight", toneClass)}>
        {value}
      </span>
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
  return (
    <div
      className={cn("h-1.5 w-full overflow-hidden rounded-full bg-surface-3", className)}
      role="meter"
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={max}
      aria-label={label}
    >
      <div className={cn("h-full rounded-full", fill)} style={{ inlineSize: `${pct}%` }} />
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
    "inline-flex items-center justify-center gap-1.5 rounded-[var(--radius-ctl)] border font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45";
  const variantClass = {
    default: "border-rule bg-surface text-ink hover:bg-surface-2",
    primary: "border-accent bg-accent text-white hover:bg-accent-ink",
    quiet: "border-transparent bg-transparent text-ink-2 hover:bg-surface-2 hover:text-ink",
    danger: "border-crit/35 bg-crit-soft text-crit hover:bg-crit/12",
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
      {hint ? <span className="text-[12px] font-normal normal-case tracking-normal text-ink-3">{hint}</span> : null}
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
        "w-full rounded-[var(--radius-ctl)] border border-rule bg-surface px-2.5 py-1.5 text-[13px] text-ink placeholder:text-muted",
        mono && "font-mono text-[12.5px]",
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
        "w-full appearance-none rounded-[var(--radius-ctl)] border border-rule bg-surface bg-[length:14px] bg-[right_0.5rem_center] bg-no-repeat px-2.5 py-1.5 pe-7 text-[13px] text-ink rtl:bg-[left_0.5rem_center]",
        className,
      )}
      style={{
        backgroundImage:
          "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='%236b6862'%3E%3Cpath d='M4 6l4 4 4-4z'/%3E%3C/svg%3E\")",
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
          on ? "border-accent bg-accent" : "border-rule bg-surface-3",
        )}
      >
        <span
          className={cn(
            "absolute top-[2px] size-[12px] rounded-full bg-white transition-all",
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
    warn: "border-s-med text-ink-2",
    good: "border-s-ok text-ink-2",
  }[tone];
  return (
    <p
      className={cn(
        "flex gap-2 border-s-2 ps-3 text-[12.5px] leading-relaxed",
        toneClass,
      )}
    >
      {icon ? <span className="mt-px shrink-0">{icon}</span> : null}
      <span>{children}</span>
    </p>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="px-5 py-12 text-center">
      <p className="display text-[15px] text-ink-2">{title}</p>
      {hint ? <p className="mx-auto mt-1.5 max-w-[48ch] text-[13px] text-ink-3">{hint}</p> : null}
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
    <span className={cn("inline-flex flex-col gap-0.5", className)}>
      <span className="ident flex items-center gap-1.5 font-medium text-ink">
        {value}
        {confusable ? (
          <span
            className="rounded-[2px] border border-med/40 bg-med-soft px-1 py-px font-sans text-[9.5px] font-bold uppercase tracking-wider text-med"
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
          <path d="M3 8.5l3.2 3.2L13 5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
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
  const dim = { sm: "size-5 text-[9.5px]", md: "size-7 text-[11px]", lg: "size-10 text-[14px]" }[size];
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-[3px] font-mono font-semibold tracking-tight text-white",
        dim,
      )}
      style={{ backgroundColor: accent }}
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
    <div className="grid grid-cols-1 gap-x-4 gap-y-0.5 border-b border-line py-2 last:border-0 sm:grid-cols-[minmax(130px,34%)_1fr]">
      <dt className="label pt-0.5">{label}</dt>
      <dd className={cn("min-w-0 text-[13px] text-ink", mono && "ident")}>{children}</dd>
    </div>
  );
}
