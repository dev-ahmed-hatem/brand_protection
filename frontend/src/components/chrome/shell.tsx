import Link from "next/link";
import type { ReactNode } from "react";
import type { Locale, T } from "@/i18n";
import { OPERATOR, CURRENT_USER, TENANTS } from "@/lib/mock/tenants";
import { reviewQueue } from "@/lib/data";
import { TenantMark, cn } from "@/components/ui/primitives";
import { LocaleToggle, NavLink, TenantSwitcher } from "./interactive";

/* ─────────────────────────────────────────────────────────────────────────
 * Application chrome.
 *
 * The sidebar is grouped by what an analyst is doing — Operate, Deliver,
 * Configure — rather than by data model, because the queue-driven day
 * ("what needs me now?") is the actual workflow. The review queue carries
 * a live count because it is the one place where work stalls if nobody
 * looks at it.
 * ───────────────────────────────────────────────────────────────────────── */

export function Wordmark({ locale, subtitle }: { locale: Locale; subtitle?: string }) {
  return (
    <Link href={`/${locale}/console`} className="group flex items-center gap-2.5">
      {/* Mark: a shield cut from a hairline hexagon. Drawn rather than an
          emoji or a generic lucide icon, so it reads as an identity. */}
      <svg viewBox="0 0 28 28" aria-hidden className="size-[26px] shrink-0">
        <path
          d="M14 2.2l9.4 4.1v8.2c0 5.6-3.8 9.6-9.4 11.3-5.6-1.7-9.4-5.7-9.4-11.3V6.3L14 2.2z"
          fill="none"
          stroke="var(--color-ink)"
          strokeWidth="1.4"
        />
        <path d="M14 7.6l5.1 2.2v4.6c0 3.1-2.1 5.3-5.1 6.2-3-0.9-5.1-3.1-5.1-6.2V9.8L14 7.6z" fill="var(--color-accent)" />
      </svg>
      <span className="flex min-w-0 flex-col leading-none">
        <span className="display text-[16px] leading-none">
          {locale === "ar" ? OPERATOR.nameAr : OPERATOR.name}
        </span>
        {subtitle ? (
          <span className="mt-1 text-[10.5px] font-medium uppercase tracking-[0.1em] text-ink-3">
            {subtitle}
          </span>
        ) : null}
      </span>
    </Link>
  );
}

interface NavItem {
  href: string;
  label: string;
  count?: number;
  countTone?: "crit" | "accent";
}

function NavGroup({ title, items }: { title: string; items: NavItem[] }) {
  return (
    <div className="flex flex-col gap-0.5">
      <p className="label px-3 pb-1.5 pt-4">{title}</p>
      {items.map((item) => (
        <NavLink key={item.href} href={item.href} count={item.count} countTone={item.countTone}>
          {item.label}
        </NavLink>
      ))}
    </div>
  );
}

export function ConsoleShell({
  locale,
  t,
  children,
}: {
  locale: Locale;
  t: T;
  children: ReactNode;
}) {
  const base = `/${locale}/console`;
  const queue = reviewQueue();

  return (
    <div className="flex min-h-screen flex-col lg:flex-row">
      {/* Sidebar. Collapses to a horizontal scroller on small screens
          rather than hiding behind a hamburger, so the demo stays usable
          on a phone without a drawer interaction. */}
      <aside className="no-print shrink-0 border-b border-line bg-surface-2 lg:w-[228px] lg:border-b-0 lg:border-e lg:border-e-line">
        <div className="flex items-center justify-between gap-3 px-4 py-3.5 lg:block">
          <Wordmark locale={locale} subtitle={t("app.operator")} />
          <div className="lg:hidden">
            <LocaleToggle locale={locale} label={t("common.language")} />
          </div>
        </div>

        <nav className="flex gap-1 overflow-x-auto px-2 pb-2 lg:flex-col lg:gap-0 lg:overflow-visible lg:pb-6">
          <div className="flex gap-1 lg:hidden">
            <NavLink href={base}>{t("nav.dashboard")}</NavLink>
            <NavLink href={`${base}/review`} count={queue.total} countTone="crit">
              {t("nav.review")}
            </NavLink>
            <NavLink href={`${base}/cases`}>{t("nav.cases")}</NavLink>
            <NavLink href={`${base}/findings`}>{t("nav.findings")}</NavLink>
            <NavLink href={`${base}/takedowns`}>{t("nav.takedowns")}</NavLink>
            <NavLink href={`${base}/reports`}>{t("nav.reports")}</NavLink>
            <NavLink href={`${base}/admin`}>{t("nav.admin")}</NavLink>
            <NavLink href={`${base}/admin/health`}>{t("nav.health")}</NavLink>
          </div>

          <div className="hidden lg:block">
            <NavGroup
              title={t("nav.sections.operate")}
              items={[
                { href: base, label: t("nav.dashboard") },
                { href: `${base}/review`, label: t("nav.review"), count: queue.total, countTone: "crit" },
                { href: `${base}/cases`, label: t("nav.cases") },
                { href: `${base}/findings`, label: t("nav.findings") },
              ]}
            />
            <NavGroup
              title={t("nav.sections.deliver")}
              items={[
                { href: `${base}/takedowns`, label: t("nav.takedowns"), count: queue.approvals.length, countTone: "accent" },
                { href: `${base}/reports`, label: t("nav.reports") },
              ]}
            />
            <NavGroup
              title={t("nav.sections.configure")}
              items={[
                { href: `${base}/admin`, label: t("nav.tenants") },
                { href: `${base}/admin/scoring`, label: t("nav.scoring") },
                { href: `${base}/admin/health`, label: t("nav.health") },
              ]}
            />

            <div className="mt-6 border-t border-line px-3 pt-4">
              <Link
                href={`/${locale}/portal`}
                className="flex items-center gap-1.5 text-[12.5px] text-accent hover:text-accent-ink hover:underline"
              >
                {t("common.switchToPortal")}
                <svg viewBox="0 0 16 16" aria-hidden className="size-3 shrink-0 rtl:-scale-x-100">
                  <path d="M6 3l5 5-5 5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </Link>
            </div>
          </div>
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <ConsoleTopbar locale={locale} t={t} />
        <main className="min-w-0 flex-1 px-4 py-5 sm:px-6 sm:py-7">{children}</main>
        <Footer locale={locale} t={t} />
      </div>
    </div>
  );
}

function ConsoleTopbar({ locale, t }: { locale: Locale; t: T }) {
  return (
    <header className="no-print sticky top-0 z-20 flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line bg-page/92 px-4 py-2.5 backdrop-blur-sm sm:px-6">
      <TenantSwitcher
        locale={locale}
        allLabel={t("common.all")}
        tenantLabel={t("cases.tenant")}
        tenants={TENANTS.map((x) => ({
          id: x.id,
          name: locale === "ar" ? x.nameAr : x.name,
          mark: x.mark,
          accent: x.accent,
          openCases: x.openCases,
        }))}
      />

      <div className="order-last w-full min-w-0 sm:order-none sm:w-auto sm:flex-1">
        <label className="relative flex items-center">
          <svg
            viewBox="0 0 16 16"
            aria-hidden
            className="pointer-events-none absolute start-2.5 size-3.5 text-muted"
            fill="none"
          >
            <circle cx="7" cy="7" r="4.5" stroke="currentColor" strokeWidth="1.6" />
            <path d="M10.5 10.5L14 14" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" />
          </svg>
          <span className="sr-only">{t("common.search")}</span>
          <input
            type="search"
            placeholder={t("common.searchPlaceholder")}
            className="w-full max-w-[420px] rounded-[var(--radius-ctl)] border border-line bg-surface py-1.5 pe-3 ps-8 text-[13px] placeholder:text-muted"
          />
        </label>
      </div>

      <div className="hidden lg:block">
        <LocaleToggle locale={locale} label={t("common.language")} />
      </div>

      <div className="flex items-center gap-2.5 border-s border-line ps-3">
        <span className="hidden flex-col items-end leading-tight sm:flex">
          <span className="text-[12.5px] font-medium text-ink">
            {locale === "ar" ? CURRENT_USER.nameAr : CURRENT_USER.name}
          </span>
          <span className="text-[11px] text-ink-3">{t(`roles.${CURRENT_USER.role}`)}</span>
        </span>
        <span
          aria-hidden
          className="inline-flex size-7 shrink-0 items-center justify-center rounded-full border border-rule bg-surface font-mono text-[11px] font-semibold text-ink-2"
        >
          {CURRENT_USER.initials}
        </span>
      </div>
    </header>
  );
}

export function PortalShell({
  locale,
  t,
  tenantName,
  tenantMark,
  tenantAccent,
  userName,
  userRole,
  children,
}: {
  locale: Locale;
  t: T;
  tenantName: string;
  tenantMark: string;
  tenantAccent: string;
  userName: string;
  userRole: string;
  children: ReactNode;
}) {
  const base = `/${locale}/portal`;
  return (
    <div className="flex min-h-screen flex-col">
      {/* The portal is deliberately a different shape from the console: a
          wide top bar and no operator sidebar. A tenant user should never
          feel they are looking at the operator's tool. */}
      <header className="no-print border-b border-line bg-surface">
        <div className="mx-auto flex max-w-[1180px] flex-wrap items-center gap-x-5 gap-y-3 px-4 py-3.5 sm:px-6">
          <Link href={base} className="flex min-w-0 items-center gap-3">
            <TenantMark mark={tenantMark} accent={tenantAccent} size="lg" />
            <span className="flex min-w-0 flex-col leading-tight">
              <span className="display truncate text-[17px]">{tenantName}</span>
              <span className="text-[11px] font-medium uppercase tracking-[0.09em] text-ink-3">
                {t("portal.title")}
              </span>
            </span>
          </Link>

          <div className="ms-auto flex items-center gap-3">
            <LocaleToggle locale={locale} label={t("common.language")} />
            <span className="hidden flex-col items-end leading-tight sm:flex">
              <span className="text-[12.5px] font-medium text-ink">{userName}</span>
              <span className="text-[11px] text-ink-3">{userRole}</span>
            </span>
          </div>
        </div>

        <nav className="mx-auto flex max-w-[1180px] gap-1 overflow-x-auto px-3 sm:px-5">
          <PortalTab href={base}>{t("nav.dashboard")}</PortalTab>
          <PortalTab href={`${base}/cases`}>{t("portal.yourCases")}</PortalTab>
          <PortalTab href={`${base}/assets`}>{t("nav.assets")}</PortalTab>
          <PortalTab href={`${base}/reports`}>{t("nav.reports")}</PortalTab>
        </nav>
      </header>

      <main className="mx-auto w-full max-w-[1180px] flex-1 px-4 py-6 sm:px-6 sm:py-8">
        {children}
      </main>

      <div className="mx-auto w-full max-w-[1180px] px-4 sm:px-6">
        <Footer locale={locale} t={t} console={false} />
      </div>
    </div>
  );
}

function PortalTab({ href, children }: { href: string; children: ReactNode }) {
  return (
    <NavLink href={href} variant="tab">
      {children}
    </NavLink>
  );
}

function Footer({ locale, t, console = true }: { locale: Locale; t: T; console?: boolean }) {
  return (
    <footer className="no-print mt-8 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-line px-4 py-4 text-[11.5px] text-ink-3 sm:px-6">
      <span>
        {locale === "ar" ? OPERATOR.legalAr : OPERATOR.legal} ·{" "}
        <span className="ident">Asia/Riyadh</span>
      </span>
      <span className="flex items-center gap-2">
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-[2px] border border-med/40 bg-med-soft px-1.5 py-px font-medium text-med-ink",
          )}
        >
          <span aria-hidden className="inline-block size-1.5 rounded-full bg-med" />
          {t("common.demoData")}
        </span>
        {console ? (
          <Link href={`/${locale}/portal`} className="text-accent hover:underline">
            {t("common.switchToPortal")}
          </Link>
        ) : (
          <Link href={`/${locale}/console`} className="text-accent hover:underline">
            {t("common.switchToConsole")}
          </Link>
        )}
      </span>
    </footer>
  );
}
