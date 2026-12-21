import Link from "next/link";
import type { ReactNode } from "react";
import type { CaseState, Milestone, Severity } from "@/lib/types";
import { sevBg, sevFill, sevRing, sevText, shortHash, stateTone } from "@/lib/format";

/** Minimal class joiner. Avoids a dependency for something this small. */
export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

/* ── Bidirectional text helpers ─────────────────────────────────────────
 * RTL correctness cannot be left to per-screen vigilance. Use these two and
 * the Arabic locale is right by construction. */

/**
 * Wraps any run containing digits. ALWAYS use this for a composite numeric
 * expression — `115 / 130`, `38 / 50`, `RPO 6h · RTO 4h`, a date range, an
 * IP, a version.
 *
 * In an Arabic paragraph the bidi algorithm treats `/`, `-`, `·` and `—` as
 * neutral and resolves them to the paragraph's RTL direction, so
 * `115 / 130` renders as `130 / 115`. Isolating the run fixes it. Two
 * numbers written as separate JSX children with a literal separator between
 * them are two runs and WILL reorder — put the whole expression in one
 * `<Num>`, not one per number.
 */
export function Num({
  children,
  className,
  block,
}: {
  children: ReactNode;
  className?: string;
  /** Set when the value sits in a stretched flex/grid cell, so the box stays
   *  shrink-to-fit and the parent's direction places it. */
  block?: boolean;
}) {
  return <span className={cn("num", block && "self-start", className)}>{children}</span>;
}

/**
 * A localized date or timestamp. Deliberately not `<Num>`: in Arabic these
 * strings contain a month name, and `.num`'s `direction: ltr` reorders the
 * day, month and year. See `.date` in globals.css.
 */
export function DateText({
  children,
  className,
  block,
}: {
  children: ReactNode;
  className?: string;
  /** As on `<Num>`: keeps the box shrink-to-fit in a stretched flex cell. */
  block?: boolean;
}) {
  return <span className={cn("date", block && "self-start", className)}>{children}</span>;
}

/**
 * Direction-aware chevron: points inline-end, and when `open` points down in
 * both directions. Hand-rolled because the obvious Tailwind spelling,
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
        open ? "rotate-90 rtl:rotate-90" : "rtl:-scale-x-100",
        className,
      )}
      fill="none"
    >
      <path
        d="M6 3l5 5-5 5"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

/* ── Surfaces ────────────────────────────────────────────────────────────
 * Depth is elevation: a white card on a cool page, lifted by a two-layer
 * low-alpha shadow. No bevels, no inset highlights, no texture. */

export function Card({
  children,
  className,
  as: Tag = "section",
  tone = "raised",
  interactive,
  still,
}: {
  children: ReactNode;
  className?: string;
  as?: "section" | "div" | "article" | "aside";
  /** `raised` lifts off the page; `flush` sits level with it. */
  tone?: "raised" | "flush";
  /** Adds the hover lift. Only for cards that are themselves a link. */
  interactive?: boolean;
  /** Opt out of the arrival animation. For a card inside a container that
   *  is already staggering its children, which would otherwise animate the
   *  same element twice and land it late. */
  still?: boolean;
}) {
  return (
    <Tag
      className={cn(
        "rounded-md border print-break",
        tone === "raised"
          ? "border-border bg-surface shadow-xs"
          : "border-border-subtle bg-sunken",
        interactive && "lift t-base",
        !still && "enter",
        className,
      )}
    >
      {children}
    </Tag>
  );
}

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
        "flex flex-wrap items-center justify-between gap-x-4 gap-y-2 border-b border-border-subtle",
        dense ? "px-4 py-3" : "px-5 py-4",
      )}
    >
      <div className="min-w-0">
        <h2 className="display text-title leading-snug">{title}</h2>
        {caption ? <p className="mt-1 text-body leading-snug text-ink-3">{caption}</p> : null}
      </div>
      {/* NOT `shrink-0`. The trailing slot is where the filter toolbars go,
          and a non-shrinking row of chips is wider than a phone — which is
          what made the cases and assets screens scroll the PAGE sideways
          rather than scrolling a table. The head already wraps, so the
          toolbar drops to its own line instead. */}
      {trailing ? <div className="min-w-0 max-w-full">{trailing}</div> : null}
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

/** Page-level heading. No rule beneath it — spacing and weight carry the
 *  hierarchy now, which is part of what separates this from a document. */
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
    <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <h1 className="display text-head leading-tight">{title}</h1>
        {caption ? (
          <p className="mt-1.5 max-w-[68ch] text-ui leading-relaxed text-ink-3">{caption}</p>
        ) : null}
      </div>
      {trailing ? <div className="min-w-0 max-w-full shrink-0">{trailing}</div> : null}
    </div>
  );
}

/* ── Severity and state ──────────────────────────────────────────────────
 * Severity always carries its text label — colour is never the sole channel
 * (WCAG 1.4.1) — and every dot carries a ring in a darker shade of its own
 * hue, so the bright-yellow medium step is still a defined mark. */

function dot(severity: Severity, size: string) {
  return (
    <span
      aria-hidden
      className={cn("marked inline-block shrink-0 rounded-full", sevFill[severity], size)}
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
      {dot(severity, size === "sm" ? "size-2" : "size-2.5")}
      {/* `size` changes the dot, not the word: the two variants sat half a
          pixel apart before the type scale existed, which was never a real
          distinction. The label is body text in both. */}
      <span className={cn("text-body font-medium", sevText[severity])}>{label}</span>
    </span>
  );
}

/** Larger severity treatment for a case header. */
export function SeverityBanner({ severity, label }: { severity: Severity; label: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-2 rounded-pill px-2.5 py-1",
        sevBg[severity],
      )}
    >
      {dot(severity, "size-2")}
      <span className={cn("text-body font-semibold tracking-wide", sevText[severity])}>
        {label}
      </span>
    </span>
  );
}

export function StateChip({ state, label }: { state: CaseState; label: string }) {
  const tone = stateTone(state);
  const toneClass = {
    open: "border-border bg-sunken text-ink-2",
    waiting: "border-accent-border bg-accent-subtle text-accent-text",
    good: "border-ok/25 bg-ok-subtle text-ok-ink",
    bad: "border-crit/25 bg-crit-subtle text-crit-ink",
    muted: "border-border-subtle bg-sunken text-muted",
  }[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center whitespace-nowrap rounded-pill border px-2 py-0.5 text-meta font-medium",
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
      ? "border-ok/30 bg-ok-subtle text-ok-ink"
      : milestone === "M2"
        ? "border-accent-border bg-accent-subtle text-accent-text"
        : "border-border bg-sunken text-ink-3";
  return (
    <span
      className={cn(
        "num inline-flex items-center rounded-xs border px-1 py-px text-micro font-semibold",
        tone,
      )}
      title={`Delivered at milestone ${milestone}`}
    >
      {milestone}
    </span>
  );
}

/** Generic count pill, used in nav and tab strips. */
export function CountPill({
  value,
  tone = "neutral",
}: {
  value: number | string;
  tone?: "neutral" | "accent" | "crit" | "nav";
}) {
  const toneClass = {
    neutral: "bg-sunken text-ink-2",
    accent: "bg-accent-subtle text-accent-text",
    crit: "bg-crit text-white",
    nav: "bg-nav-hover text-nav-text",
  }[tone];
  return (
    <span
      className={cn(
        "num inline-flex min-w-[20px] items-center justify-center rounded-pill px-1.5 text-micro font-semibold leading-[18px]",
        toneClass,
      )}
    >
      {value}
    </span>
  );
}

/* ── Tables ──────────────────────────────────────────────────────────────
 * Hairline rows, no zebra striping. The header sits on a tinted strip so it
 * reads as chrome rather than data. Every table lives in its own horizontal
 * scroll container, so the page itself never scrolls sideways. */

export function TableWrap({
  children,
  className,
  minWidth = "640px",
}: {
  children: ReactNode;
  className?: string;
  /** Below this the wrapper scrolls rather than squeezing columns. */
  minWidth?: string;
}) {
  /* `.scroll-x` rather than a bare `overflow-x-auto`: it adds the
     pure-CSS scroll shadow (see globals.css) so a column cut off at the
     edge is visible rather than something you have to discover by
     swiping, and it contains the overscroll so running off the end of a
     table does not trigger the browser's back gesture. */
  return (
    <div className={cn("scroll-x", className)}>
      <table className="w-full border-collapse text-ui" style={{ minWidth }}>
        {children}
      </table>
    </div>
  );
}

export function TH({
  children,
  align = "start",
  width,
  className,
  srLabel,
  ariaSort,
}: {
  children?: ReactNode;
  align?: "start" | "end" | "center";
  width?: string;
  className?: string;
  /** For a head that is deliberately blank - an actions column, a select
   *  box. Rendered for screen readers only, so the column still has a name
   *  and the header is not empty. */
  srLabel?: string;
  /** Belongs on the th, which carries the columnheader role - not on a link
   *  inside it, where `aria-sort` is not an allowed attribute. */
  ariaSort?: "ascending" | "descending" | "none";
}) {
  return (
    <th
      scope="col"
      aria-sort={ariaSort}
      style={width ? { width } : undefined}
      className={cn(
        "label border-b border-border bg-sunken/70 px-3 py-2.5 align-middle",
        align === "end" ? "text-end" : align === "center" ? "text-center" : "text-start",
        className,
      )}
    >
      {children ?? (srLabel ? <span className="sr-only">{srLabel}</span> : null)}
    </th>
  );
}

/**
 * Sortable column head. Sorting is a link, not client state, so a sorted
 * view is shareable and the table needs no JavaScript — the same reasoning
 * as the URL-driven filters.
 */
export function SortableTH({
  children,
  sortKey,
  activeKey,
  activeDir,
  hrefFor,
  align = "start",
  width,
  className,
}: {
  children: ReactNode;
  sortKey: string;
  activeKey?: string;
  activeDir?: "asc" | "desc";
  /** Builds the href for a click on this column. */
  hrefFor: (key: string, dir: "asc" | "desc") => string;
  align?: "start" | "end" | "center";
  width?: string;
  className?: string;
}) {
  const active = activeKey === sortKey;
  // Clicking the active column flips direction; a new column starts desc.
  const nextDir: "asc" | "desc" = active && activeDir === "desc" ? "asc" : "desc";

  return (
    <TH
      align={align}
      width={width}
      className={cn("p-0", className)}
      ariaSort={active ? (activeDir === "asc" ? "ascending" : "descending") : "none"}
    >
      <Link
        href={hrefFor(sortKey, nextDir)}
        className={cn(
          "t-fast group/sort flex w-full items-center gap-1 px-3 py-2.5 hover:text-ink",
          active ? "text-ink" : "text-ink-3",
          align === "end" && "justify-end",
          align === "center" && "justify-center",
        )}
      >
        <span>{children}</span>
        <svg
          viewBox="0 0 12 12"
          aria-hidden
          className={cn(
            "t-fast size-2.5 shrink-0",
            active ? "opacity-100" : "opacity-0 group-hover/sort:opacity-45",
          )}
        >
          <path
            d="M6 1.5l3 3.5H3z"
            fill="currentColor"
            opacity={active && activeDir === "asc" ? 1 : 0.3}
          />
          <path
            d="M6 10.5l-3-3.5h6z"
            fill="currentColor"
            opacity={active && activeDir === "desc" ? 1 : 0.3}
          />
        </svg>
      </Link>
    </TH>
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
        "border-b border-border-subtle px-3 py-2.5 align-middle",
        align === "end" ? "text-end" : align === "center" ? "text-center" : "text-start",
        className,
      )}
    >
      {children}
    </td>
  );
}

export function TR({ children, className }: { children: ReactNode; className?: string }) {
  return <tr className={cn("row-hover group", className)}>{children}</tr>;
}

/**
 * Pagination: a windowed page list with ellipses, a range readout and a
 * page-size control. Entirely link-based, for the same reason as sorting —
 * shareable, and no JavaScript needed to page through a table.
 */
export function Pagination({
  page,
  pageSize,
  total,
  hrefFor,
  labels,
}: {
  page: number;
  pageSize: number;
  total: number;
  hrefFor: (patch: { page?: number; size?: number }) => string;
  labels: {
    showing: string;
    of: string;
    results: string;
    perPage: string;
    prev: string;
    next: string;
    page: string;
  };
}) {
  const pageCount = Math.max(1, Math.ceil(total / pageSize));
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);

  /** At most 7 slots: first, last, current ±1, and ellipses between. */
  const pages: Array<number | "gap"> = [];
  const push = (n: number) => {
    if (!pages.includes(n)) pages.push(n);
  };
  if (pageCount <= 7) {
    for (let i = 1; i <= pageCount; i++) push(i);
  } else {
    push(1);
    if (page > 3) pages.push("gap");
    for (let i = Math.max(2, page - 1); i <= Math.min(pageCount - 1, page + 1); i++) push(i);
    if (page < pageCount - 2) pages.push("gap");
    push(pageCount);
  }

  const navBtn =
    "t-fast inline-flex size-7 items-center justify-center rounded-sm border border-border bg-surface text-ink-2 hover:border-border-strong hover:text-ink";

  return (
    <nav
      className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3 border-t border-border-subtle px-4 py-3"
      aria-label={labels.page}
    >
      <p className="text-body text-ink-3">
        {labels.showing}{" "}
        <Num className="font-medium text-ink-2">
          {from}–{to}
        </Num>{" "}
        {labels.of} <Num className="font-medium text-ink-2">{total}</Num> {labels.results}
      </p>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <span className="flex items-center gap-1.5 text-body text-ink-3">
          <span>{labels.perPage}</span>
          {/* A link group rather than a <select>, so it works without JS. */}
          <span className="inline-flex overflow-hidden rounded-sm border border-border">
            {[10, 25, 50].map((n) => (
              <Link
                key={n}
                href={hrefFor({ size: n, page: 1 })}
                aria-current={n === pageSize}
                className={cn(
                  "num t-fast px-2 py-0.5 text-meta",
                  n === pageSize
                    ? "bg-ink font-semibold text-white"
                    : "bg-surface text-ink-2 hover:bg-sunken hover:text-ink",
                )}
              >
                {n}
              </Link>
            ))}
          </span>
        </span>

        {pageCount > 1 ? (
          <div className="flex items-center gap-1">
            {page > 1 ? (
              <Link href={hrefFor({ page: page - 1 })} className={navBtn} aria-label={labels.prev}>
                <Chevron size={11} className="-scale-x-100 rtl:scale-x-100" />
              </Link>
            ) : (
              <span className={cn(navBtn, "cursor-not-allowed opacity-40")} aria-hidden>
                <Chevron size={11} className="-scale-x-100 rtl:scale-x-100" />
              </span>
            )}

            {pages.map((p, i) =>
              p === "gap" ? (
                <span key={`g${i}`} className="px-1 text-body text-muted" aria-hidden>
                  …
                </span>
              ) : (
                <Link
                  key={p}
                  href={hrefFor({ page: p })}
                  aria-current={p === page ? "page" : undefined}
                  className={cn(
                    "num t-fast inline-flex h-7 min-w-7 items-center justify-center rounded-sm border px-1.5 text-body",
                    p === page
                      ? "border-ink bg-ink font-semibold text-white"
                      : "border-border bg-surface text-ink-2 hover:border-border-strong hover:text-ink",
                  )}
                >
                  {p}
                </Link>
              ),
            )}

            {page < pageCount ? (
              <Link href={hrefFor({ page: page + 1 })} className={navBtn} aria-label={labels.next}>
                <Chevron size={11} />
              </Link>
            ) : (
              <span className={cn(navBtn, "cursor-not-allowed opacity-40")} aria-hidden>
                <Chevron size={11} />
              </span>
            )}
          </div>
        ) : null}
      </div>
    </nav>
  );
}

/* ── Metrics ─────────────────────────────────────────────────────────────── */

export function StatTile({
  caption,
  value,
  hint,
  tone = "ink",
  trailing,
  kind = "num",
}: {
  caption: string;
  value: ReactNode;
  hint?: string;
  tone?: "ink" | "crit" | "accent" | "ok";
  trailing?: ReactNode;
  /**
   * Which isolation the figure gets. `num` is right for counts, ratios,
   * money, percentages and times. Pass `date` when the value is a LOCALIZED
   * DATE — in Arabic those carry a month *name*, and `.num`'s
   * `direction: ltr` lays the parts out left to right, so `21 نوفمبر 2026`
   * renders as 21 · 2026 · نوفمبر with the year wedged into the middle.
   * `.date` keeps the tabular figures and the isolation and drops the
   * direction override. Same rule as `<Num>` vs `<DateText>` everywhere
   * else; it is a prop here only because the tile owns the wrapper.
   */
  kind?: "num" | "date";
}) {
  const toneClass = {
    ink: "text-ink",
    crit: "text-crit-ink",
    accent: "text-accent-text",
    ok: "text-ok-ink",
  }[tone];
  const Figure = kind === "date" ? DateText : Num;
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <span className="label">{caption}</span>
      <Figure
        block
        className={cn("text-display font-semibold leading-none tracking-tight", toneClass)}
      >
        {value}
      </Figure>
      {hint ? <span className="text-body leading-snug text-ink-3">{hint}</span> : null}
      {trailing}
    </div>
  );
}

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
    accent: "var(--color-accent-hover)",
    crit: "var(--color-crit-ring)",
    high: "var(--color-high-ring)",
    med: "var(--color-med-ring)",
    ok: "var(--color-ok-ring)",
    ink: "var(--color-ink)",
  }[tone];
  return (
    <div
      className={cn("h-1.5 w-full overflow-hidden rounded-pill bg-inset", className)}
      /* A meter has to have a name, and most of these bars sit directly
         beside the figure they draw — announcing them again adds a second,
         worse reading of the same number. So: named, it is a meter; unnamed,
         it is decoration and is hidden rather than left nameless. Pass a
         label wherever the bar carries something the text does not. */
      {...(label
        ? { role: "meter", "aria-valuenow": value, "aria-valuemin": 0, "aria-valuemax": max, "aria-label": label }
        : { "aria-hidden": true })}
    >
      <div
        className={cn("marked h-full rounded-pill", fill)}
        style={{ inlineSize: `${pct}%`, ["--ring" as string]: ring }}
      />
    </div>
  );
}

/* ── Controls ────────────────────────────────────────────────────────────
 * These carry the props a form needs and nothing more. A button is
 * `type="button"` and a field has no `name` until a call site asks for one,
 * so a control sitting in a card cannot submit the form it happens to be
 * inside — which is most of them, since the lifecycle screens wrap only the
 * controls that act in a <form>. Everything that does act posts to a server
 * action: see `lib/caseActions.ts`. */

const BTN_BASE =
  "tap press t-fast inline-flex items-center justify-center gap-1.5 whitespace-nowrap rounded-sm border font-medium disabled:cursor-not-allowed disabled:opacity-45 disabled:shadow-none";

const BTN_VARIANT = {
  default: "border-border bg-surface text-ink shadow-xs hover:border-border-strong hover:bg-sunken",
  primary: "border-transparent bg-accent text-accent-on shadow-sm hover:bg-accent-hover",
  quiet: "border-transparent bg-transparent text-ink-2 hover:bg-sunken hover:text-ink",
  subtle: "border-accent-border bg-accent-subtle text-accent-text hover:border-accent",
  danger: "border-crit/30 bg-crit-subtle text-crit-ink hover:border-crit/60",
} as const;

const BTN_SIZE = {
  sm: "h-7 px-2.5 text-body",
  md: "h-8 px-3 text-ui",
  lg: "h-10 px-4 text-ui",
} as const;

export function Button({
  children,
  variant = "default",
  size = "md",
  disabled,
  title,
  className,
  /* Defaults to `button`. A button inside a form submits it unless told
     otherwise, and most of these sit inside cards rather than forms, so the
     inert default is the safe one and submitting is opted into. */
  type = "button",
  name,
  value,
  formAction,
  ariaLabel,
}: {
  children: ReactNode;
  variant?: keyof typeof BTN_VARIANT;
  size?: keyof typeof BTN_SIZE;
  disabled?: boolean;
  title?: string;
  className?: string;
  type?: "button" | "submit" | "reset";
  name?: string;
  value?: string;
  formAction?: (formData: FormData) => void | Promise<void>;
  ariaLabel?: string;
}) {
  return (
    <button
      type={type}
      disabled={disabled}
      title={title}
      name={name}
      value={value}
      formAction={formAction}
      aria-label={ariaLabel}
      className={cn(BTN_BASE, BTN_VARIANT[variant], BTN_SIZE[size], className)}
    >
      {children}
    </button>
  );
}

/**
 * A link that looks like a button.
 *
 * This exists because six call sites were writing `<Link><Button/></Link>`.
 * An interactive element inside an anchor is invalid HTML -- the parser is
 * entitled to reparent it -- and assistive technology announces the pair as
 * a nested control with the inner one swallowing the link's destination.
 * Something that navigates should BE the anchor, so this shares the button
 * styling and nothing else.
 */
export function LinkButton({
  children,
  href,
  variant = "default",
  size = "md",
  className,
}: {
  children: ReactNode;
  href: string;
  variant?: keyof typeof BTN_VARIANT;
  size?: keyof typeof BTN_SIZE;
  className?: string;
}) {
  return (
    <Link
      href={href}
      className={cn("tap", BTN_BASE, BTN_VARIANT[variant], BTN_SIZE[size], className)}
    >
      {children}
    </Link>
  );
}

/** Square icon-only button. Always needs a label for screen readers. */
export function IconButton({
  children,
  label,
  variant = "default",
  size = "md",
  className,
}: {
  children: ReactNode;
  label: string;
  variant?: keyof typeof BTN_VARIANT;
  size?: "sm" | "md";
  className?: string;
}) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      className={cn(
        BTN_BASE,
        BTN_VARIANT[variant],
        size === "sm" ? "size-7" : "size-8",
        "px-0",
        className,
      )}
    >
      {children}
    </button>
  );
}

/**
 * A field's label.
 *
 * Pass `htmlFor` and this is a real `<label>`, which is what gives the
 * control an accessible name and makes clicking the words focus the field.
 * Without it the text is still shown but is only visually a label — the
 * control beside it is nameless to a screen reader unless something else
 * names it. `Input`, `Textarea` and `Select` derive their `id` from their
 * `name`, so `htmlFor` is usually just the name.
 */
export function FieldLabel({
  children,
  hint,
  htmlFor,
}: {
  children: ReactNode;
  hint?: string;
  htmlFor?: string;
}) {
  const Tag = htmlFor ? "label" : "span";
  return (
    <Tag className="flex flex-col gap-1" htmlFor={htmlFor}>
      <span className="label">{children}</span>
      {hint ? (
        <span className="text-body font-normal normal-case tracking-normal text-ink-3">
          {hint}
        </span>
      ) : null}
    </Tag>
  );
}

/** A control's id, derived from its name so a label can point at it without
 *  every call site inventing one. */
function fieldId(name?: string, id?: string): string | undefined {
  return id ?? (name ? `f-${name}` : undefined);
}

export function Input({
  value,
  placeholder,
  mono,
  className,
  /* A field with no `name` submits nothing. The props below are the ones a
     form actually needs — type for password masking, autoComplete so a
     password manager can fill it, inputMode so a phone offers the right
     keyboard for a six-digit code. */
  name,
  type = "text",
  required,
  autoComplete,
  inputMode,
  maxLength,
  pattern,
  readOnly,
  id,
  ariaDescribedBy,
  /* The id of a <datalist> of suggestions. Plain HTML, no script: the
     field stays free text and the list is a shortcut, which is what a
     report name needs — reusing an existing one supersedes that report,
     and typing a new one starts a series. */
  list,
}: {
  value?: string;
  placeholder?: string;
  mono?: boolean;
  className?: string;
  name?: string;
  type?: "text" | "password" | "email" | "tel" | "url" | "search" | "date";
  required?: boolean;
  autoComplete?: string;
  inputMode?: "text" | "numeric" | "email" | "tel" | "url" | "search";
  maxLength?: number;
  pattern?: string;
  readOnly?: boolean;
  id?: string;
  ariaDescribedBy?: string;
  list?: string;
}) {
  return (
    <input
      type={type}
      name={name}
      id={fieldId(name, id)}
      list={list}
      required={required}
      autoComplete={autoComplete}
      inputMode={inputMode}
      maxLength={maxLength}
      pattern={pattern}
      readOnly={readOnly}
      aria-describedby={ariaDescribedBy}
      defaultValue={value}
      placeholder={placeholder}
      className={cn(
        "t-fast h-8 w-full rounded-sm border border-border bg-surface px-2.5 text-ui text-ink placeholder:text-muted hover:border-border-strong focus:border-accent",
        mono && "num",
        className,
      )}
    />
  );
}

/**
 * Multi-line text.
 *
 * Every decision in this product that changes a case carries words with it —
 * the reason a severity was overridden, why a draft was returned, what a
 * responder modified about a proposed action. Those are sentences, not
 * values, and they are read back in a client report and an audit trail, so
 * the field they are typed into is sized for prose and grows rather than
 * scrolling a single line.
 */
export function Textarea({
  value,
  placeholder,
  name,
  rows = 3,
  required,
  maxLength,
  id,
  ariaDescribedBy,
  className,
}: {
  value?: string;
  placeholder?: string;
  name?: string;
  rows?: number;
  required?: boolean;
  maxLength?: number;
  id?: string;
  ariaDescribedBy?: string;
  className?: string;
}) {
  return (
    <textarea
      name={name}
      id={fieldId(name, id)}
      rows={rows}
      required={required}
      maxLength={maxLength}
      aria-describedby={ariaDescribedBy}
      defaultValue={value}
      placeholder={placeholder}
      className={cn(
        "t-fast w-full resize-y rounded-sm border border-border bg-surface px-2.5 py-2 text-ui leading-relaxed text-ink placeholder:text-muted hover:border-border-strong focus:border-accent",
        className,
      )}
    />
  );
}

export function Select({
  value,
  options,
  className,
  /* Same reasoning as `Input`: a control with no `name` submits nothing, so
     the form props are opt-in rather than assumed. */
  name,
  required,
  id,
  ariaDescribedBy,
}: {
  value?: string;
  options: Array<{ value: string; label: string }>;
  className?: string;
  name?: string;
  required?: boolean;
  id?: string;
  ariaDescribedBy?: string;
}) {
  return (
    <select
      name={name}
      id={fieldId(name, id)}
      required={required}
      aria-describedby={ariaDescribedBy}
      defaultValue={value}
      className={cn(
        "t-fast h-8 w-full appearance-none rounded-sm border border-border bg-surface bg-[length:14px] bg-[right_0.5rem_center] bg-no-repeat px-2.5 pe-7 text-ui text-ink hover:border-border-strong focus:border-accent rtl:bg-[left_0.5rem_center] rtl:pe-2.5 rtl:ps-7",
        className,
      )}
      style={{
        backgroundImage:
          "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16' fill='none' stroke='%235b6678' stroke-width='1.75' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M4 6.5l4 4 4-4'/%3E%3C/svg%3E\")",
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

export function Toggle({
  on,
  label,
  submit,
  disabled,
  title,
}: {
  on: boolean;
  label: string;
  /** Render as the submit control of the form around it, which is how a
   *  switch changes something without any JavaScript. Left off where the
   *  value is genuinely read-only — a deployment setting the screen is
   *  reporting rather than offering — because a <span> cannot be pressed
   *  and so cannot promise anything. */
  submit?: boolean;
  disabled?: boolean;
  title?: string;
}) {
  const shape = cn(
    "t-fast relative inline-block h-5 w-9 shrink-0 rounded-pill border",
    on ? "border-transparent bg-accent" : "border-border bg-inset",
    disabled ? "cursor-not-allowed opacity-55" : "cursor-pointer",
  );
  const knob = (
    <span
      className={cn(
        "absolute top-[2px] start-[2px] size-[14px] rounded-full bg-white shadow-xs transition-transform duration-150",
        on && "translate-x-[16px] rtl:-translate-x-[16px]",
      )}
    />
  );

  if (submit) {
    return (
      <button
        type="submit"
        role="switch"
        aria-checked={on}
        aria-label={label}
        disabled={disabled}
        title={title}
        className={cn(shape, "tap")}
      >
        {knob}
      </button>
    );
  }

  return (
    <span
      role="switch"
      aria-checked={on}
      aria-label={label}
      aria-disabled={disabled || undefined}
      title={title}
      tabIndex={0}
      className={shape}
    >
      {knob}
    </span>
  );
}

/** Link-based filter chip, for the URL-driven filter toolbars. */
export function FilterChip({
  children,
  href,
  active,
  count,
}: {
  children: ReactNode;
  href: string;
  active?: boolean;
  count?: number;
}) {
  return (
    <Link
      href={href}
      /* Not `aria-pressed`: this navigates to a filtered URL, so it is a
         link, and `aria-pressed` is not an allowed attribute on one. The
         state a reader needs is "this is the filter you are looking at",
         which is exactly what `aria-current` says. */
      aria-current={active ? "true" : undefined}
      className={cn(
        "tap press t-fast inline-flex items-center gap-1.5 rounded-pill border px-2.5 py-1 text-body font-medium",
        active
          ? "border-ink bg-ink text-white"
          : "border-border bg-surface text-ink-2 hover:border-border-strong hover:text-ink",
      )}
    >
      {children}
      {count != null ? (
        <span className={cn("num text-micro", active ? "text-white/70" : "text-muted")}>
          {count}
        </span>
      ) : null}
    </Link>
  );
}

/* ── Notes and empty states ─────────────────────────────────────────────
 * The note is load-bearing in this product: it is where the platform states
 * its own guarantees (no auto-approval, hash verification, tenant
 * isolation). A tinted panel with a leading rule, not a shouty alert. */

export function Note({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "accent" | "warn" | "good" | "bad";
}) {
  const toneClass = {
    neutral: "border-s-border-strong bg-sunken/60 text-ink-2",
    accent: "border-s-accent bg-accent-subtle/60 text-accent-text",
    warn: "border-s-med bg-med-subtle/60 text-ink-2",
    good: "border-s-ok bg-ok-subtle/60 text-ink-2",
    /* Something went wrong, as opposed to something to be careful about.
       Keeps the rule and the ground from the shared critical palette so it
       reads as the same severity the rest of the product uses. */
    bad: "border-s-crit bg-crit-subtle/60 text-ink-2",
  }[tone];
  return (
    <p
      className={cn(
        "enter rounded-e-sm border-s-2 px-3 py-2 text-body leading-relaxed",
        toneClass,
      )}
    >
      {children}
    </p>
  );
}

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
    <div className="flex flex-col items-center px-5 py-16 text-center">
      <span
        aria-hidden
        className="mb-4 inline-flex size-10 items-center justify-center rounded-md border border-border bg-sunken"
      >
        <svg viewBox="0 0 20 20" className="size-4 text-muted" fill="none">
          <circle cx="9" cy="9" r="6" stroke="currentColor" strokeWidth="1.6" />
          <path d="M13.5 13.5L17 17" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
        </svg>
      </span>
      <p className="display text-title text-ink-2">{title}</p>
      {hint ? <p className="mx-auto mt-1.5 max-w-[48ch] text-ui text-ink-3">{hint}</p> : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

/** Loading placeholder, sized in text lines so it holds the same space the
 *  real content will and nothing shifts when data arrives. The shimmer
 *  animates `transform` on a pseudo-element, never `background-position`,
 *  which would repaint every frame. */
export function Skeleton({ lines = 3, className }: { lines?: number; className?: string }) {
  return (
    <div className={cn("flex flex-col gap-2", className)} aria-hidden>
      {Array.from({ length: lines }).map((_, i) => (
        <span
          key={i}
          className="skeleton block h-3 rounded-xs"
          style={{ inlineSize: `${100 - (i % 3) * 14}%` }}
        />
      ))}
    </div>
  );
}

/* ── Identifiers ─────────────────────────────────────────────────────────── */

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
            className="shrink-0 rounded-xs border border-med-ring/40 bg-med-subtle px-1 py-px font-sans text-micro font-bold uppercase tracking-wider text-med-ink"
            title="Contains confusable characters"
          >
            confusable
          </span>
        ) : null}
      </span>
      {punycode ? <span className="ident text-meta text-ink-3">{punycode}</span> : null}
    </span>
  );
}

export function Hash({ sha, verified, label }: { sha: string; verified?: boolean; label?: string }) {
  return (
    <span className="inline-flex items-center gap-1.5" title={sha}>
      {label ? <span className="label">{label}</span> : null}
      <span className="ident text-meta text-ink-2">{shortHash(sha)}</span>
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

export function TenantMark({
  mark,
  accent,
  size = "md",
}: {
  mark: string;
  accent: string;
  size?: "sm" | "md" | "lg";
}) {
  const dim = { sm: "size-5 text-micro", md: "size-7 text-meta", lg: "size-9 text-ui" }[
    size
  ];
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex shrink-0 items-center justify-center rounded-sm font-mono font-semibold tracking-tight text-white",
        dim,
      )}
      style={{ backgroundColor: accent, direction: "ltr" }}
    >
      {mark}
    </span>
  );
}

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
    <div className="grid grid-cols-1 gap-x-4 gap-y-0.5 border-b border-border-subtle py-2.5 last:border-0 sm:grid-cols-[minmax(130px,34%)_1fr]">
      <dt className="label pt-0.5">{label}</dt>
      <dd className={cn("min-w-0 text-ui text-ink", mono && "ident")}>{children}</dd>
    </div>
  );
}

/* ── Status, settings and tags ───────────────────────────────────────────
 * These three were each written inline on one screen first and then wanted
 * by four more. The status pill in particular had drifted: the health
 * screen's version had three tones and no way to say "not configured",
 * which an integrations list needs to distinguish from "down". */

export type StatusTone = "ok" | "warn" | "bad" | "idle" | "info";

const STATUS_TONE: Record<StatusTone, { dot: string; text: string }> = {
  ok: { dot: "bg-ok", text: "text-ok-ink" },
  warn: { dot: "bg-med", text: "text-med-ink" },
  bad: { dot: "bg-crit", text: "text-crit-ink" },
  /* `idle` is the one that matters: an M3 connector nobody has set up is
     not an outage, and painting it red would make a configuration task look
     like an incident. A hollow dot reads as "absent", not "broken". */
  idle: { dot: "bg-transparent ring-1 ring-inset ring-border-strong", text: "text-muted" },
  info: { dot: "bg-accent", text: "text-accent-text" },
};

/**
 * A dot plus a word. Status never relies on colour alone, so the label is
 * required rather than optional (WCAG 1.4.1) — the same rule the severity
 * chips follow.
 */
export function StatusPill({
  tone,
  label,
  className,
}: {
  tone: StatusTone;
  label: string;
  className?: string;
}) {
  const s = STATUS_TONE[tone];
  return (
    <span
      className={cn(
        "flex shrink-0 items-center gap-1.5 whitespace-nowrap text-meta font-semibold uppercase tracking-wide",
        s.text,
        className,
      )}
    >
      <span aria-hidden className={cn("inline-block size-1.5 rounded-full", s.dot)} />
      {label}
    </span>
  );
}

/**
 * One line of configuration: what it is, what it means, and the control.
 *
 * The description is not optional decoration on a settings screen for this
 * product. "Invalidate sessions on role change" is not self-explanatory,
 * and a settings page that lists switches without saying what they do is
 * how a hold-timer policy gets changed by someone who did not realise what
 * it governed.
 */
export function SettingRow({
  label,
  hint,
  children,
  /** Renders the control beneath the text rather than beside it — for a
   *  field or a group of chips, which never fit in the inline slot. */
  stacked,
}: {
  label: ReactNode;
  hint?: ReactNode;
  children?: ReactNode;
  stacked?: boolean;
}) {
  return (
    <div
      className={cn(
        "flex gap-x-4 gap-y-2 border-b border-border-subtle py-3 last:border-0",
        stacked ? "flex-col" : "flex-wrap items-start justify-between",
      )}
    >
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-ui font-medium leading-snug text-ink">{label}</span>
        {hint ? (
          <span className="max-w-[72ch] text-body leading-relaxed text-ink-3">{hint}</span>
        ) : null}
      </div>
      {children ? (
        <div
          className={cn(
            "flex min-w-0 items-center gap-2",
            stacked ? "w-full" : "shrink-0 pt-0.5",
          )}
        >
          {children}
        </div>
      ) : null}
    </div>
  );
}

/**
 * A small outline tag for a scope, an event name, a language or a format.
 *
 * `mono` is the common case here — these are mostly machine identifiers
 * (`cases:write`, `takedown.resolved`), and rendering those in the UI face
 * makes a dotted event name read as prose.
 */
export function Tag({
  children,
  tone = "neutral",
  mono,
}: {
  children: ReactNode;
  tone?: "neutral" | "accent" | "ok" | "warn" | "bad";
  mono?: boolean;
}) {
  const toneClass = {
    neutral: "border-border bg-sunken text-ink-2",
    accent: "border-accent-border bg-accent-subtle text-accent-text",
    ok: "border-ok/25 bg-ok-subtle text-ok-ink",
    warn: "border-med-ring/30 bg-med-subtle text-med-ink",
    bad: "border-crit/25 bg-crit-subtle text-crit-ink",
  }[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center whitespace-nowrap rounded-xs border px-1.5 py-px text-micro font-medium",
        mono ? "ident" : "uppercase tracking-wider",
        toneClass,
      )}
    >
      {children}
    </span>
  );
}

/**
 * Inert monospace block for a payload, a DMARC record or a CEF line.
 *
 * Same rule as captured evidence: this renders as escaped text in a `<pre>`
 * and is never injected as HTML. It is `tabIndex={0}` because it scrolls —
 * a scrollable region that cannot be reached or scrolled by keyboard fails
 * 2.1.1.
 */
export function CodeBlock({
  children,
  label,
  className,
}: {
  children: string;
  label?: string;
  className?: string;
}) {
  return (
    /* `min-w-0` is required, not defensive: a <pre> has an intrinsic width
       of its longest line, and inside a flex or grid child that defaults to
       `min-width: auto` the track refuses to shrink below it — so
       `max-w-full` on the <pre> resolves against a parent that has already
       grown, and the page scrolls sideways instead of the block. */
    <div className={cn("flex min-w-0 flex-col gap-1", className)}>
      {label ? <span className="label">{label}</span> : null}
      <pre
        tabIndex={0}
        dir="ltr"
        className="scroll-x ident max-w-full rounded-xs border border-border bg-inset px-2.5 py-2 text-meta leading-relaxed text-ink-2"
        style={{ ["--scroll-bg" as string]: "var(--color-inset)" }}
      >
        {children}
      </pre>
    </div>
  );
}
