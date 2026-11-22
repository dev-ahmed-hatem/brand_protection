import Link from "next/link";
import type { ReactNode } from "react";
import type { Locale, T } from "@/i18n";
import { OPERATOR } from "@/lib/mock/tenants";
import { Card, CardBody, cn } from "@/components/ui/primitives";
import { LocaleToggle } from "./interactive";
import { Wordmark } from "./shell";

/* ─────────────────────────────────────────────────────────────────────────
 * Authentication shell.
 *
 * Five screens share this: sign-in, the MFA challenge, MFA enrolment,
 * password reset and the expired-session notice. They were one page's worth
 * of markup copied five times before this existed, and the copies had
 * already drifted — two of them centred the card differently.
 *
 * Deliberately NOT the console shell. There is no rail, no tenant switcher
 * and no search, because none of those are reachable yet: showing chrome
 * that does not work is how an unauthenticated screen ends up looking like
 * a broken authenticated one.
 *
 * The width step is the only knob. `narrow` is for a single column of
 * fields; `wide` is for enrolment, which puts the setup key beside the
 * recovery codes rather than stacking a nine-step page.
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
  /** Notes and secondary links, outside the card. */
  below?: ReactNode;
  width?: "narrow" | "wide";
}) {
  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex items-center justify-between gap-4 px-5 py-4 sm:px-8">
        <Wordmark locale={locale} />
        <LocaleToggle locale={locale} label={t("common.language")} />
      </header>

      <main
        id="main"
        className="flex flex-1 items-center justify-center px-4 py-8 sm:py-10"
      >
        <div
          className={cn(
            "w-full",
            width === "narrow" ? "max-w-[400px]" : "max-w-[640px]",
          )}
        >
          <div className="mb-6 text-center">
            <h1 className="display text-display leading-tight">{title}</h1>
            {subtitle ? (
              <p className="mx-auto mt-2 max-w-[46ch] text-ui leading-relaxed text-ink-3">
                {subtitle}
              </p>
            ) : null}
          </div>

          <Card>
            <CardBody className="flex flex-col gap-4 px-5 py-5">{children}</CardBody>
          </Card>

          {below ? <div className="mt-4 flex flex-col gap-3">{below}</div> : null}
        </div>
      </main>

      <footer className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 px-4 py-5 text-meta text-ink-3">
        <span>{locale === "ar" ? OPERATOR.legalAr : OPERATOR.legal}</span>
        <span aria-hidden className="text-border-strong">
          ·
        </span>
        <span className="inline-flex items-center gap-1.5 rounded-pill border border-med-ring/30 bg-med-subtle px-2 py-0.5 font-medium text-med-ink">
          <span aria-hidden className="inline-block size-1.5 rounded-full bg-med" />
          {t("common.demoData")}
        </span>
      </footer>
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
    <div
      className="grid grid-cols-[1fr_auto_1fr] items-center gap-3"
      aria-hidden
    >
      <span className="h-px bg-border" />
      <span className="text-meta uppercase tracking-[0.08em] text-muted">{label}</span>
      <span className="h-px bg-border" />
    </div>
  );
}

/** Secondary navigation at the foot of an auth card. */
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
      className="t-fast self-center text-body font-medium text-accent-text hover:underline"
    >
      {children}
    </Link>
  );
}
