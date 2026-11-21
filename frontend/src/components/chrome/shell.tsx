import Link from "next/link";
import type { ReactNode } from "react";
import type { Locale, T } from "@/i18n";
import { OPERATOR, CURRENT_USER, TENANTS } from "@/lib/mock/tenants";
import { reviewQueue } from "@/lib/data";
import { Chevron, TenantMark } from "@/components/ui/primitives";
import { LocaleToggle, NavLink, TenantSwitcher } from "./interactive";
import { NavRail, QuickAccess, SkipLink, type NavSection } from "./nav";
import { IconExternal } from "./icons";

/* ─────────────────────────────────────────────────────────────────────────
 * Application chrome.
 *
 * Dark navigation rail, light content. The rail is grouped by what an
 * analyst is doing — Operate, Deliver, Configure — rather than by data
 * model, because the queue-driven day ("what needs me now?") is the actual
 * workflow. The review queue carries a live count because it is the one
 * place where work stalls if nobody looks at it.
 *
 * Every screen starts with a skip link, so keyboard and screen-reader users
 * reach the data without walking the whole rail.
 * ───────────────────────────────────────────────────────────────────────── */

export function Wordmark({ locale, subtitle }: { locale: Locale; subtitle?: string }) {
  return (
    <Link href={`/${locale}/console`} className="group flex items-center gap-2.5">
      <svg viewBox="0 0 20 20" aria-hidden className="size-6 shrink-0 text-accent">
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
      <span className="flex min-w-0 flex-col leading-none">
        <span className="display text-[16px] leading-none">
          {locale === "ar" ? OPERATOR.nameAr : OPERATOR.name}
        </span>
        {subtitle ? (
          <span className="mt-1 text-[10px] font-medium uppercase tracking-[0.07em] text-ink-3">
            {subtitle}
          </span>
        ) : null}
      </span>
    </Link>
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

  const sections: NavSection[] = [
    {
      title: t("nav.sections.operate"),
      items: [
        { href: base, label: t("nav.dashboard"), icon: "dashboard" },
        {
          href: `${base}/review`,
          label: t("nav.review"),
          icon: "review",
          count: queue.total,
          countTone: "crit",
        },
        { href: `${base}/cases`, label: t("nav.cases"), icon: "cases" },
        { href: `${base}/findings`, label: t("nav.findings"), icon: "findings" },
      ],
    },
    {
      title: t("nav.sections.deliver"),
      items: [
        {
          href: `${base}/takedowns`,
          label: t("nav.takedowns"),
          icon: "takedowns",
          count: queue.approvals.length,
          countTone: "accent",
        },
        { href: `${base}/reports`, label: t("nav.reports"), icon: "reports" },
      ],
    },
    {
      title: t("nav.sections.configure"),
      items: [
        { href: `${base}/admin`, label: t("nav.tenants"), icon: "tenants" },
        { href: `${base}/admin/scoring`, label: t("nav.scoring"), icon: "scoring" },
        { href: `${base}/admin/health`, label: t("nav.health"), icon: "health" },
      ],
    },
  ];

  return (
    <div className="flex min-h-screen">
      <SkipLink label={t("common.skipToContent")} />

      <NavRail
        locale={locale}
        sections={sections}
        brand={locale === "ar" ? OPERATOR.nameAr : OPERATOR.name}
        subtitle={t("app.operator")}
        labels={{
          toggleMenu: t("common.toggleMenu"),
          collapse: t("common.collapseMenu"),
          expand: t("common.expandMenu"),
          close: t("common.close"),
        }}
        footer={
          <Link
            href={`/${locale}/portal`}
            className="t-fast flex items-center gap-2 text-[12.5px] text-nav-dim hover:text-nav-text"
          >
            <IconExternal className="size-[15px] shrink-0" />
            <span className="min-w-0 truncate">{t("common.switchToPortal")}</span>
          </Link>
        }
      />

      <div className="flex min-w-0 flex-1 flex-col">
        <ConsoleTopbar locale={locale} t={t} />
        <main id="main" className="min-w-0 flex-1 px-4 py-6 pb-24 sm:px-6 lg:pb-6">
          <div className="mx-auto flex max-w-[1500px] flex-col gap-6">{children}</div>
        </main>
        <Footer locale={locale} t={t} />
      </div>
    </div>
  );
}

function ConsoleTopbar({ locale, t }: { locale: Locale; t: T }) {
  return (
    <header className="no-print sticky top-0 z-30 flex flex-wrap items-center gap-x-3 gap-y-2 border-b border-border bg-page/85 px-4 py-2.5 backdrop-blur-md sm:px-6">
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
        <QuickAccess placeholder={t("common.searchPlaceholder")} label={t("common.quickAccess")} />
      </div>

      <LocaleToggle locale={locale} label={t("common.language")} />

      <div className="flex items-center gap-2.5 border-s border-border ps-3">
        <span className="hidden flex-col items-end leading-tight sm:flex">
          <span className="text-[12.5px] font-medium text-ink">
            {locale === "ar" ? CURRENT_USER.nameAr : CURRENT_USER.name}
          </span>
          <span className="text-[11px] text-ink-3">{t(`roles.${CURRENT_USER.role}`)}</span>
        </span>
        <span
          aria-hidden
          className="inline-flex size-8 shrink-0 items-center justify-center rounded-[var(--radius-pill)] bg-accent-subtle font-mono text-[11px] font-semibold text-accent-text"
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
      <SkipLink label={t("common.skipToContent")} />

      {/* The portal is deliberately a different shape from the console: a
          wide top bar, no operator rail. A tenant user should never feel
          they are looking at the operator's tool. */}
      <header className="no-print sticky top-0 z-30 border-b border-border bg-surface/90 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1240px] flex-wrap items-center gap-x-5 gap-y-3 px-4 py-3 sm:px-6">
          <Link href={base} className="flex min-w-0 items-center gap-3">
            <TenantMark mark={tenantMark} accent={tenantAccent} size="lg" />
            <span className="flex min-w-0 flex-col leading-tight">
              <span className="display truncate text-[16px]">{tenantName}</span>
              <span className="text-[10.5px] font-medium uppercase tracking-[0.07em] text-ink-3">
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
            <span
              aria-hidden
              className="inline-flex size-8 shrink-0 items-center justify-center rounded-[var(--radius-pill)] bg-sunken font-mono text-[11px] font-semibold text-ink-2"
            >
              {userName
                .split(" ")
                .map((w) => w[0])
                .slice(0, 2)
                .join("")}
            </span>
          </div>
        </div>

        <nav
          className="mx-auto flex max-w-[1240px] gap-1 overflow-x-auto px-3 sm:px-5"
          aria-label={t("portal.title")}
        >
          <NavLink href={base} variant="tab">
            {t("nav.dashboard")}
          </NavLink>
          <NavLink href={`${base}/cases`} variant="tab">
            {t("portal.yourCases")}
          </NavLink>
          <NavLink href={`${base}/assets`} variant="tab">
            {t("nav.assets")}
          </NavLink>
          <NavLink href={`${base}/reports`} variant="tab">
            {t("nav.reports")}
          </NavLink>
        </nav>
      </header>

      <main
        id="main"
        className="mx-auto flex w-full max-w-[1240px] flex-1 flex-col gap-6 px-4 py-7 sm:px-6"
      >
        {children}
      </main>

      <div className="mx-auto w-full max-w-[1240px] px-4 sm:px-6">
        <Footer locale={locale} t={t} console={false} />
      </div>
    </div>
  );
}

function Footer({ locale, t, console = true }: { locale: Locale; t: T; console?: boolean }) {
  return (
    <footer className="no-print mt-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-border px-4 py-4 text-[11.5px] text-ink-3 sm:px-6">
      <span>
        {locale === "ar" ? OPERATOR.legalAr : OPERATOR.legal} ·{" "}
        <span className="ident">Asia/Riyadh</span>
      </span>
      <span className="flex items-center gap-3">
        <span className="inline-flex items-center gap-1.5 rounded-[var(--radius-pill)] border border-med-ring/30 bg-med-subtle px-2 py-0.5 font-medium text-med-ink">
          <span aria-hidden className="inline-block size-1.5 rounded-full bg-med" />
          {t("common.demoData")}
        </span>
        <Link
          href={console ? `/${locale}/portal` : `/${locale}/console`}
          className="t-fast flex items-center gap-1 text-accent-text hover:underline"
        >
          {console ? t("common.switchToPortal") : t("common.switchToConsole")}
          <Chevron size={10} />
        </Link>
      </span>
    </footer>
  );
}
