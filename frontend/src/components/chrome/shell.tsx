import Link from "next/link";
import type { ReactNode } from "react";
import type { Locale, T } from "@/i18n";
import { OPERATOR } from "@/lib/brand";
import {
  currentPrincipal,
  integrationHealth,
  listTenants,
  portalBrandAuthorisation,
  portalDashboard,
  portalAssets,
  reviewQueue,
} from "@/lib/data";
import { Chevron, TenantMark } from "@/components/ui/primitives";
import {
  AccountMenu,
  DrawerAccount,
  DrawerLink,
  LocaleToggle,
  NavLink,
  NotificationBell,
  TenantSwitcher,
} from "./interactive";
import { MenuButton, NavDrawer, NavDrawerProvider } from "./drawer";
import { NavRail, QuickAccess, SkipLink, type NavSection } from "./nav";
import { IconExternal, IconSearch, IconShieldCheck } from "./icons";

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
        <span className="display text-subhead leading-none">
          {locale === "ar" ? OPERATOR.nameAr : OPERATOR.name}
        </span>
        {subtitle ? (
          <span className="mt-1 text-micro font-medium uppercase tracking-[0.07em] text-ink-3">
            {subtitle}
          </span>
        ) : null}
      </span>
    </Link>
  );
}

export async function ConsoleShell({
  locale,
  t,
  children,
}: {
  locale: Locale;
  t: T;
  children: ReactNode;
}) {
  const base = `/${locale}/console`;
  const principal = await currentPrincipal();
  const queue = await reviewQueue();
  const health = await integrationHealth();
  const faults = health.degraded + health.unavailable;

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
        { href: `${base}/admin`, label: t("nav.tenants"), icon: "tenants", need: "tenant.manage" },
        { href: `${base}/admin/users`, label: t("nav.users"), icon: "users", need: "users.manage" },
        {
          href: `${base}/admin/templates`,
          label: t("nav.templates"),
          icon: "templates",
          need: "report_template.edit",
        },
        {
          href: `${base}/admin/playbooks`,
          label: t("nav.playbooks"),
          icon: "playbooks",
          need: "playbook.manage",
        },
        {
          href: `${base}/admin/scoring`,
          label: t("nav.scoring"),
          icon: "scoring",
          need: "scoring_rule.manage",
        },
      ],
    },
    {
      /* Platform, not Configure. Everything above is per tenant and is an
         operator_admin's work; everything here is cross-tenant and is how
         you find out the platform itself has stopped doing its job. */
      title: t("nav.sections.platform"),
      items: [
        {
          href: `${base}/operations`,
          label: t("nav.operations"),
          icon: "operations",
          need: "operations.view",
        },
        {
          href: `${base}/integrations`,
          label: t("nav.integrations"),
          icon: "integrations",
          need: "integration.manage",
          /* A connector that is down is the one nav count that is not a
             workload — it is a fault, so it reads crit rather than accent. */
          count: faults || undefined,
          countTone: "crit",
        },
        {
          href: `${base}/admin/health`,
          label: t("nav.health"),
          icon: "health",
          need: "operations.view",
        },
        { href: `${base}/audit`, label: t("nav.audit"), icon: "audit", need: "audit.view" },
      ],
    },
  ];

  /* A destination this principal's role cannot use is not shown.
     FR-RBAC-02 is explicit that hiding a control is never the control — the
     server refuses the call regardless — but a rail full of links that lead
     to refusals is a rail that teaches nothing about the product, and the
     capability list is the same one the server decides with. */
  const permitted = sections
    .map((section) => ({
      ...section,
      items: section.items.filter(
        (item) => !item.need || principal.capabilities.includes(item.need),
      ),
    }))
    .filter((section) => section.items.length > 0);

  return (
    <NavDrawerProvider>
      <div className="flex min-h-screen">
        <SkipLink label={t("common.skipToContent")} />

        <NavRail
          locale={locale}
          sections={permitted}
          brand={locale === "ar" ? OPERATOR.nameAr : OPERATOR.name}
          subtitle={t("app.operator")}
          labels={{
            collapse: t("common.collapseMenu"),
            expand: t("common.expandMenu"),
            close: t("common.close"),
          }}
          /* Only somebody who actually has a portal is offered one. An
             operator belongs to no tenant, so the link would lead to a
             screen that has nothing to show them. */
          footer={
            principal.tenant ? (
              <Link
                href={`/${locale}/portal`}
                className="t-fast flex items-center gap-2 text-body text-nav-dim hover:text-nav-text"
              >
                <IconExternal className="size-[15px] shrink-0" />
                <span className="min-w-0 truncate">{t("common.switchToPortal")}</span>
              </Link>
            ) : null
          }
        />

        <div className="flex min-w-0 flex-1 flex-col">
          <ConsoleTopbar locale={locale} t={t} />
          <main id="main" className="min-w-0 flex-1 px-4 py-6 sm:px-6">
            <div className="mx-auto flex max-w-[1500px] flex-col gap-6">{children}</div>
          </main>
          <Footer
            locale={locale}
            t={t}
            switchHref={principal.tenant ? `/${locale}/portal` : null}
          />
        </div>
      </div>
    </NavDrawerProvider>
  );
}

async function ConsoleTopbar({ locale, t }: { locale: Locale; t: T }) {
  /* Three reads, resolved together. The tenant switcher, the bell and the
     account menu are all on one row, so a sequential fetch would show the
     bar assembling itself a piece at a time. */
  const [principal, tenants] = await Promise.all([
    currentPrincipal(),
    listTenants(),
  ]);
  const user = principal.user;

  return (
    <header className="no-print sticky top-0 z-30 flex flex-wrap items-center gap-x-2 gap-y-2 border-b border-border bg-page/90 px-3 py-2 backdrop-blur-md sm:gap-x-3 sm:px-6 sm:py-2.5">
      {/* Below `lg` the rail is gone, so the bar carries the menu and the
          product mark — the two things that were missing when navigation
          lived in a floating circle at the bottom of the screen. */}
      <MenuButton label={t("common.toggleMenu")} />
      <Link
        href={`/${locale}/console`}
        className="t-fast -ms-0.5 me-0.5 inline-flex shrink-0 items-center text-accent lg:hidden"
        aria-label={locale === "ar" ? OPERATOR.nameAr : OPERATOR.name}
      >
        <IconShieldCheck className="size-[21px]" />
      </Link>

      <TenantSwitcher
        locale={locale}
        allLabel={t("common.all")}
        tenantLabel={t("cases.tenant")}
        tenants={tenants.map((x) => ({
          id: x.id,
          name: locale === "ar" ? x.nameAr : x.name,
          mark: x.mark,
          accent: x.accent,
          openCases: x.openCases,
        }))}
      />

      {/* Full width on its own row below `sm`, inline from `sm` up. Search
          is the console's primary entry point, so it keeps the row rather
          than collapsing to an icon that costs a tap to reach. */}
      <div className="order-last w-full min-w-0 sm:order-none sm:w-auto sm:flex-1">
        <QuickAccess placeholder={t("common.searchPlaceholder")} label={t("common.quickAccess")} />
      </div>

      <div className="ms-auto flex shrink-0 items-center gap-1.5 sm:ms-0 sm:gap-2.5">
        {/* The bell is an anchor to the notification centre, not a popover.
            An escalation needs the full row — tenant, hold timer, what is
            proposed — and a 320px panel cannot carry that without becoming
            a worse version of the page it links to. */}
        <NotificationBell
          href={`/${locale}/console/notifications`}
          count={principal.unreadNotifications}
          label={t("nav.notifications")}
        />
        <LocaleToggle locale={locale} label={t("common.language")} />
        <AccountMenu
          name={locale === "ar" && user.nameAr ? user.nameAr : user.name}
          role={t(`roles.${user.role}`)}
          initials={user.initials}
          labels={{ account: t("common.account"), signOut: t("common.signOut") }}
          links={[
            { href: `/${locale}/console/profile`, label: t("nav.profile"), icon: "user" },
            { href: `/${locale}/console/settings`, label: t("nav.settings"), icon: "settings" },
          ]}
          switchHref={principal.tenant ? `/${locale}/portal` : null}
          switchLabel={t("common.switchToPortal")}
        />
      </div>
    </header>
  );
}

/* -------------------------------------------------------------------------
 * Client portal shell.
 *
 * The portal is deliberately a different shape from the console: a wide
 * branded app bar, no operator rail. A tenant user should never feel they
 * are looking at the operator's tool.
 *
 * What changed from the first version, and why:
 *
 *   - `portal-scope` raises the whole type scale one step and lightens the
 *     ground (see globals.css). The console is read for eight hours by a
 *     specialist who wants density; the portal is read for five minutes a
 *     month by someone who is not one. Same components, same step names --
 *     nothing was forked to make this legible.
 *
 *   - The navigation is pills with icons, not four underlined words. The
 *     underlined version gave a thumb an unbounded 30px target and read as
 *     a row of links; this reads as a navigation and clears 44px.
 *
 *   - There is an account menu. Before, the signed-in name and role were
 *     `hidden sm:flex`, so on a phone the user was two initials in a circle
 *     with no way to sign out.
 *
 *   - The tenant's own colour appears exactly twice: the mark, and a 3px
 *     rule across the top of the bar. Enough that four tenants are
 *     distinguishable at a glance; not enough to become a second palette.
 * ------------------------------------------------------------------------- */

export async function PortalShell({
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

  /* No tenant id is passed. The portal endpoints read the tenant from the
     session and never from the request, which is what makes pointing the
     portal at another client impossible rather than merely checked
     (FR-POR-02). */
  const [principal, dash, assets, authorisation] = await Promise.all([
    currentPrincipal(),
    portalDashboard(),
    portalAssets(),
    portalBrandAuthorisation(),
  ]);
  const userScope = principal.user.scope;
  const counts = dash.counts;
  const unclassified = assets.discovered.filter(
    (a) => a.classification === "owned_unconfirmed",
  ).length;

  /* What is still outstanding from the first-run checklist (FR-TEN-07).
     The entry appears only while there is something to finish, and then
     disappears: a permanent "Finish setting up" link on an account that is
     set up is a link that stops being read. A client who arrived through the
     operator-led flow usually has both of these already, so for them it never
     appears at all. */
  const setupOutstanding =
    (assets.monitored.some((asset) => asset.isActive) ? 0 : 1) +
    (authorisation.maySubmitTakedowns ? 0 : 1);

  const initials = userName
    .split(" ")
    .map((w) => w[0])
    .slice(0, 2)
    .join("");

  const nav = [
    { href: base, label: t("nav.dashboard"), icon: "dashboard" as const },
    {
      href: `${base}/cases`,
      label: t("portal.yourCases"),
      icon: "cases" as const,
      count: counts.open,
    },
    { href: `${base}/assets`, label: t("nav.assets"), icon: "assets" as const, count: unclassified },
    { href: `${base}/reports`, label: t("nav.reports"), icon: "reports" as const },
    { href: `${base}/settings`, label: t("portal.settingsTitle"), icon: "settings" as const },
  ];

  if (setupOutstanding > 0) {
    nav.unshift({
      href: `${base}/onboarding`,
      label: t("onboarding.title"),
      icon: "assets" as const,
      count: setupOutstanding,
    });
  }

  return (
    <NavDrawerProvider>
      <div className="portal-scope flex min-h-screen flex-col">
        <SkipLink label={t("common.skipToContent")} />

        <header className="no-print sticky top-0 z-30 border-b border-border bg-surface/95 backdrop-blur-md">
          {/* The tenant's colour as a rule rather than a fill: a tinted bar
              would have forced a second set of text contrast checks for
              every tenant accent. */}
          <div aria-hidden className="h-[3px] w-full" style={{ backgroundColor: tenantAccent }} />

          <div className="mx-auto flex max-w-[1240px] items-center gap-2 px-3 py-2.5 sm:gap-3 sm:px-6">
            <MenuButton label={t("common.toggleMenu")} at="md" />

            <Link href={base} className="flex min-w-0 items-center gap-2.5">
              <TenantMark mark={tenantMark} accent={tenantAccent} size="lg" />
              <span className="flex min-w-0 flex-col leading-tight">
                <span className="display truncate text-subhead">{tenantName}</span>
                <span className="truncate text-micro font-medium uppercase tracking-[0.07em] text-ink-3">
                  {t("portal.title")}
                </span>
              </span>
            </Link>

            <div className="ms-auto flex shrink-0 items-center gap-1.5 sm:gap-2.5">
              <PortalSearch placeholder={t("portal.searchPlaceholder")} label={t("common.search")} />
              <LocaleToggle locale={locale} label={t("common.language")} />
              <AccountMenu
                name={userName}
                role={userRole}
                initials={initials}
                tone="tinted"
                labels={{ account: t("common.account"), signOut: t("common.signOut") }}
                links={[
                  { href: `${base}/profile`, label: t("portal.profileTitle"), icon: "user" },
                  { href: `${base}/users`, label: t("portal.usersTitle"), icon: "users" },
                  { href: `${base}/settings`, label: t("portal.settingsTitle"), icon: "settings" },
                ]}
                /* A tenant user has no console. The link is here for an
                   operator looking at a tenant's portal, which is the only
                   direction that leads anywhere. */
                switchHref={userScope === "operator" ? `/${locale}/console` : null}
                switchLabel={t("common.switchToConsole")}
              />
            </div>
          </div>

          {/* Desktop navigation. Hidden below `lg`, where the same four
              destinations live in the drawer. */}
          <nav
            className="mx-auto hidden max-w-[1240px] gap-1 px-4 pb-2 sm:px-5 md:flex"
            aria-label={t("portal.title")}
          >
            {nav.map((item) => (
              <NavLink
                key={item.href}
                href={item.href}
                variant="pill"
                icon={item.icon}
                count={item.count}
              >
                {item.label}
              </NavLink>
            ))}
          </nav>
        </header>

        <NavDrawer label={t("portal.title")} closeLabel={t("common.close")} tone="light" at="md">
          <div className="flex items-center gap-2.5 border-b border-border px-3 py-3.5 pe-12">
            <TenantMark mark={tenantMark} accent={tenantAccent} size="lg" />
            <span className="flex min-w-0 flex-col leading-tight">
              <span className="display truncate text-subhead">{tenantName}</span>
              <span className="truncate text-micro font-medium uppercase tracking-[0.07em] text-ink-3">
                {t("portal.title")}
              </span>
            </span>
          </div>

          <nav
            className="flex flex-1 flex-col gap-0.5 overflow-y-auto p-2"
            aria-label={t("portal.title")}
          >
            {nav.map((item) => (
              <DrawerLink key={item.href} href={item.href} icon={item.icon} count={item.count}>
                {item.label}
              </DrawerLink>
            ))}

            <div className="mt-2 flex items-center justify-between gap-2 border-t border-border px-3 pt-3">
              <span className="text-body text-ink-3">{t("common.language")}</span>
              <LocaleToggle locale={locale} label={t("common.language")} />
            </div>
          </nav>

          <DrawerAccount
            name={userName}
            role={userRole}
            initials={initials}
            labels={{ signOut: t("common.signOut") }}
          />
        </NavDrawer>

        <main
          id="main"
          className="mx-auto flex w-full max-w-[1240px] flex-1 flex-col gap-5 px-4 py-5 sm:gap-6 sm:px-6 sm:py-7"
        >
          {children}
        </main>

        <div className="mx-auto w-full max-w-[1240px] px-4 sm:px-6">
          <Footer
            locale={locale}
            t={t}
            console={false}
            switchHref={userScope === "operator" ? `/${locale}/console` : null}
          />
        </div>
      </div>
    </NavDrawerProvider>
  );
}

/** Portal search. Hidden below `md`, where the bar has no room for a field
 *  and every destination is one tap away in the drawer anyway. */
function PortalSearch({ placeholder, label }: { placeholder: string; label: string }) {
  return (
    <label className="relative hidden min-w-0 items-center md:flex md:w-[180px] lg:w-[240px]">
      <IconSearch className="pointer-events-none absolute start-2.5 size-[15px] text-muted" />
      <span className="sr-only">{label}</span>
      <input
        type="search"
        placeholder={placeholder}
        className="t-fast h-9 w-full rounded-sm border border-border bg-page px-2.5 ps-8 text-ui text-ink placeholder:text-muted hover:border-border-strong focus:border-accent focus:bg-surface"
      />
    </label>
  );
}

function Footer({
  locale,
  t,
  console = true,
  switchHref = null,
}: {
  locale: Locale;
  t: T;
  console?: boolean;
  /** Null when this user has no other surface to switch to. */
  switchHref?: string | null;
}) {
  return (
    <footer className="no-print mt-6 flex flex-wrap items-center justify-between gap-x-6 gap-y-2 border-t border-border px-4 py-4 text-meta text-ink-3 sm:px-6">
      <span>
        {locale === "ar" ? OPERATOR.legalAr : OPERATOR.legal} ·{" "}
        <span className="ident">Asia/Riyadh</span>
      </span>
      {/* The "Demo data" pill that stood here is gone. It was a blanket
          disclaimer on every screen of both gateways, which is the thing this
          codebase decided against: a claim about the whole product tells a
          reader nothing about the screen in front of them, and stops being
          read at all. What is synthetic is said where it is synthetic — the
          connector registry names the adapter class, agent output carries its
          provider, evidence says whether it was captured or generated, and a
          report that could not be rendered says so in its content type. */}
      <span className="flex items-center gap-3">
        {switchHref ? (
          <Link
            href={switchHref}
            className="t-fast flex items-center gap-1 text-accent-text hover:underline"
          >
            {console ? t("common.switchToPortal") : t("common.switchToConsole")}
            <Chevron size={10} />
          </Link>
        ) : null}
      </span>
    </footer>
  );
}
