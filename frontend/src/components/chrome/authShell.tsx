import Link from "next/link";
import type { ReactNode } from "react";
import type { Locale, T } from "@/i18n";
import { OPERATOR } from "@/lib/brand";
import { cn } from "@/components/ui/primitives";
import { LocaleToggle } from "./interactive";

/* ─────────────────────────────────────────────────────────────────────────
 * Authentication shell.
 *
 * Six screens share this: sign-in, the MFA challenge, MFA enrolment, the
 * recovery codes, password reset and the expired-session notice. They were
 * one page's worth of markup copied six times before this existed, and the
 * copies had already drifted — two of them centred the card differently.
 *
 * ── The split ────────────────────────────────────────────────────────────
 * Two panels: the form on dark chrome, and an editorial half on light.
 *
 * The dark half is not a theme change. An unauthenticated screen has no
 * rail, no tenant switcher and no search, because none of those are
 * reachable yet — showing chrome that does not work is how a signed-out
 * screen ends up looking like a broken signed-in one. Dark chrome gives the
 * panel the weight the missing rail used to carry, and it draws on the
 * palette the rail already owns rather than inventing a second one.
 *
 * It costs no component changes. `.auth-dark` in globals.css redefines the
 * semantic surface tokens, so Input, Button, Note and FieldLabel render
 * correctly inside it without knowing they are on dark.
 *
 * The light half earns its place by saying what the product does. A
 * signed-out screen is the one place in this application where the reader
 * might not already know, and the alternative is 700px of empty page.
 *
 * ── Direction ────────────────────────────────────────────────────────────
 * The two panels are grid children in source order, so under dir="rtl" the
 * form lands on the right and the aside on the left with no RTL-only rule
 * anywhere. Everything inside uses logical properties for the same reason.
 * The one exception is the one-time code, which is pinned LTR — see the
 * .otp-input block in globals.css for why.
 *
 * The width step is the only knob. `narrow` is a single column of fields;
 * `wide` is enrolment and the recovery codes, which put the setup key
 * beside the code grid rather than stacking a nine-step page.
 * ───────────────────────────────────────────────────────────────────────── */

export function AuthShell({
  locale,
  t,
  title,
  subtitle,
  children,
  below,
  width = "narrow",
}: {
  locale: Locale;
  t: T;
  title: string;
  subtitle?: string;
  children: ReactNode;
  /** Notes and secondary links, below the form. */
  below?: ReactNode;
  width?: "narrow" | "wide";
}) {
  const wide = width === "wide";

  return (
    /* `dvh`, not `vh`: on a phone 100vh is the viewport WITHOUT the
       browser's retracting toolbar, so a min-height in vh leaves the footer
       under the address bar on first paint. */
    <div
      className={cn(
        "grid min-h-dvh",
        wide ? "lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]" : "lg:grid-cols-2",
      )}
    >
      <div className="auth-dark on-dark flex flex-col px-5 py-5 sm:px-10 sm:py-7">
        <header className="flex items-center justify-between gap-4">
          <AuthLockup locale={locale} />
          <LocaleToggle locale={locale} label={t("common.language")} />
        </header>

        <main
          id="main"
          className="flex flex-1 items-center justify-center py-8 sm:py-12"
        >
          <div className={cn("w-full", wide ? "max-w-[620px]" : "max-w-[384px]")}>
            <h1 className="display text-head leading-tight sm:text-display">{title}</h1>
            {subtitle ? (
              <p className="mt-2 max-w-[46ch] text-ui leading-relaxed text-ink-3">
                {subtitle}
              </p>
            ) : null}

            <div className="mt-7 flex flex-col gap-4">{children}</div>

            {below ? <div className="mt-6 flex flex-col gap-3">{below}</div> : null}
          </div>
        </main>

        <footer className="flex flex-wrap items-center gap-x-3 gap-y-2 text-meta text-ink-3">
          <span>{locale === "ar" ? OPERATOR.legalAr : OPERATOR.legal}</span>
          <span aria-hidden className="text-border-strong">
            ·
          </span>
          <span className="inline-flex items-center gap-1.5 rounded-pill border border-med-ring/40 bg-med-subtle px-2 py-0.5 font-medium text-med-ink">
            <span aria-hidden className="inline-block size-1.5 rounded-full bg-med" />
            {t("common.demoData")}
          </span>
        </footer>
      </div>

      <AuthAside locale={locale} t={t} />
    </div>
  );
}

/* ── The lockup ──────────────────────────────────────────────────────────
 * Deliberately not the console Wordmark. That one is a link to /console,
 * which on a signed-out screen is a link to a redirect back to the screen
 * the reader is already standing on. Here it is plain text. */
function AuthLockup({
  locale,
  tone = "dark",
}: {
  locale: Locale;
  tone?: "dark" | "light";
}) {
  return (
    <span className="flex items-center gap-2.5">
      <span
        aria-hidden
        className={cn(
          "inline-flex size-7 shrink-0 items-center justify-center rounded-sm",
          tone === "dark" ? "bg-surface text-accent-text" : "bg-ink text-page",
        )}
      >
        <svg viewBox="0 0 20 20" className="size-[15px]">
          <path
            d="M10 1.9l6.6 2.7v5.7c0 3.9-2.6 6.7-6.6 7.9-4-1.2-6.6-4-6.6-7.9V4.6L10 1.9z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
            fill="none"
          />
          <path
            d="M10 5.4l3.4 1.4v3.3c0 2.2-1.4 3.8-3.4 4.5-2-.7-3.4-2.3-3.4-4.5V6.8L10 5.4z"
            fill="currentColor"
          />
        </svg>
      </span>
      <span className="display text-subhead leading-none">
        {locale === "ar" ? OPERATOR.nameAr : OPERATOR.name}
      </span>
    </span>
  );
}

/* ── The editorial half ──────────────────────────────────────────────────
 * Hidden below lg, where there is no room for it and the form is the whole
 * screen. It carries no controls, so nothing is lost by hiding it — which
 * is the test for whether a decorative panel is allowed to exist at all. */
function AuthAside({ locale, t }: { locale: Locale; t: T }) {
  return (
    /* Sticky and exactly one viewport tall. The form column decides the
       grid's height, and enrolment is taller than a laptop screen — without
       this the aside stretches with it and its own text ends up below the
       fold, which is the one thing a panel whose entire job is to be read
       must not do. */
    <aside className="auth-aside relative hidden overflow-hidden lg:sticky lg:top-0 lg:flex lg:h-dvh lg:flex-col lg:justify-between lg:px-10 lg:py-7">
      <div className="relative z-10">
        <AuthLockup locale={locale} tone="light" />
      </div>

      <RadarPlot />

      <div className="relative z-10 max-w-[30ch]">
        <p className="display text-balance text-head leading-snug">
          {t("auth.asideLead")}
        </p>
        <p className="mt-3 text-body text-ink-3">{t("auth.asideChannels")}</p>
      </div>
    </aside>
  );
}

/* ── Radar ───────────────────────────────────────────────────────────────
 * Hairline rings, a slow sweep, and five plotted detections.
 *
 * Drawn from the design system rather than decorated with it: the rings are
 * border tokens, the marks are severity fills, and every mark carries the
 * 1px darker ring that the severity rule in globals.css requires of any
 * light fill. So it reads as the same instrument as the rest of the product
 * rather than as stock art bolted onto the side of it.
 *
 * It bleeds off the inline-end edge on purpose. A diagram fully contained
 * in its panel reads as an illustration; one that runs off the edge reads
 * as a surface the panel is a window onto.
 *
 * Decorative, so aria-hidden — and the panel holding it is already hidden
 * from every screen narrow enough to be read on a phone. */
function RadarPlot() {
  /* radius, bearing in degrees clockwise from twelve o'clock, fill, ring. */
  const marks: Array<[number, number, string, string]> = [
    [168, 38, "var(--color-crit)", "var(--color-crit-ring)"],
    [96, 122, "var(--color-high)", "var(--color-high-ring)"],
    [142, 205, "var(--color-med)", "var(--color-med-ring)"],
    [58, 295, "var(--color-low)", "var(--color-low-ring)"],
    [196, 338, "var(--color-info)", "var(--color-info-ring)"],
  ];

  return (
    <svg
      viewBox="0 0 400 400"
      aria-hidden
      preserveAspectRatio="xMidYMid meet"
      className="pointer-events-none absolute top-1/2 start-[20%] aspect-square w-[min(760px,92%)] -translate-y-[54%]"
    >
      <defs>
        <linearGradient id="radar-sweep-fill" x1="0" y1="0" x2="1" y2="0">
          <stop offset="0%" stopColor="var(--color-ink)" stopOpacity="0.085" />
          <stop offset="100%" stopColor="var(--color-ink)" stopOpacity="0" />
        </linearGradient>
      </defs>

      <g stroke="var(--color-border-strong)" strokeWidth="1" fill="none" opacity="0.55">
        <circle cx="200" cy="200" r="62" />
        <circle cx="200" cy="200" r="114" />
        <circle cx="200" cy="200" r="166" />
        <circle cx="200" cy="200" r="198" />
        <path d="M200 2V398M2 200H398" />
      </g>

      {/* The sweep: a 52-degree wedge from the centre out to the last ring. */}
      <path
        className="radar-sweep"
        d="M200 200 L200 2 A198 198 0 0 1 356 97 Z"
        fill="url(#radar-sweep-fill)"
      />

      {marks.map(([r, deg, fill, ring], i) => {
        const rad = ((deg - 90) * Math.PI) / 180;
        return (
          <circle
            key={i}
            cx={200 + r * Math.cos(rad)}
            cy={200 + r * Math.sin(rad)}
            r="4.5"
            fill={fill}
            stroke={ring}
            strokeWidth="1"
          />
        );
      })}
    </svg>
  );
}

/* ── One-time code ───────────────────────────────────────────────────────
 * Six boxes, one input named `code`. The boxes are painted behind it and
 * the digits are spaced to land in them; the whole mechanism is CSS, so the
 * second factor needs no JavaScript and no client component. The .otp block
 * in globals.css carries the arithmetic and the case against six inputs.
 *
 * maxLength is exactly 6. The server strips spaces from the code and must
 * keep doing so for anything typed by hand, but a password manager pasting
 * "123 456" would be truncated here. Managers filling an
 * autocomplete="one-time-code" field insert bare digits, and six is what
 * keeps the run inside its six boxes. */
export function OtpField({
  label,
  hint,
  id = "otp",
  autoFocus = true,
}: {
  label: string;
  hint?: string;
  id?: string;
  autoFocus?: boolean;
}) {
  const hintId = hint ? `${id}-hint` : undefined;

  return (
    <div className="flex flex-col gap-2">
      <label htmlFor={id} className="label">
        {label}
      </label>

      <div className="otp">
        <span aria-hidden className="otp-boxes">
          <i />
          <i />
          <i />
          <i />
          <i />
          <i />
        </span>
        <input
          id={id}
          name="code"
          className="otp-input"
          /* `one-time-code` is what lets a phone offer the code straight
             from the authenticator's notification; `numeric` is what gives
             a phone the digit keypad instead of the full keyboard. */
          autoComplete="one-time-code"
          inputMode="numeric"
          pattern="[0-9]*"
          maxLength={6}
          required
          autoFocus={autoFocus}
          /* No placeholder. Six ghost zeros sitting in six boxes read as a
             code that is already there, and the boxes themselves already
             say how many digits are wanted. */
          aria-describedby={hintId}
        />
      </div>

      {hint ? (
        <p id={hintId} className="text-body text-ink-3">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

/** A labelled step marker for the enrolment screen, which is the only auth
 *  screen with more than one thing to do in order. */
export function AuthStep({
  n,
  title,
  hint,
  children,
}: {
  n: number;
  title: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <section className="flex gap-3 border-b border-border-subtle pb-4 last:border-0 last:pb-0">
      <span
        aria-hidden
        className="num mt-0.5 inline-flex size-6 shrink-0 items-center justify-center rounded-pill bg-accent-subtle text-meta font-semibold text-accent-text"
      >
        {n}
      </span>
      <div className="flex min-w-0 flex-1 flex-col gap-2.5">
        <div className="min-w-0">
          {/* The number is decorative; the heading carries the step, so a
              screen reader hears "Scan this with your authenticator"
              rather than "1". */}
          <h2 className="text-title font-medium leading-snug text-ink">
            <span className="sr-only">{`${n}. `}</span>
            {title}
          </h2>
          {hint ? <p className="mt-1 text-body leading-relaxed text-ink-3">{hint}</p> : null}
        </div>
        {children}
      </div>
    </section>
  );
}

/** The "or" rule between a password form and an SSO button. A bare <hr>
 *  with text over it needs a background colour to punch through the line;
 *  a grid avoids that and stays correct on any surface. */
export function AuthDivider({ label }: { label: string }) {
  return (
    <div className="grid grid-cols-[1fr_auto_1fr] items-center gap-3" aria-hidden>
      <span className="h-px bg-border" />
      <span className="text-meta uppercase tracking-[0.08em] text-muted">{label}</span>
      <span className="h-px bg-border" />
    </div>
  );
}

/** Secondary navigation at the foot of an auth form. */
export function AuthFootLink({
  href,
  children,
}: {
  href: string;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      className="t-fast self-start text-body font-medium text-accent-text hover:underline"
    >
      {children}
    </Link>
  );
}
