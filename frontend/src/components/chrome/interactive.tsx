"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import type { Locale } from "@/i18n";
import { LOCALES } from "@/i18n";
import { signOutAction } from "@/lib/auth";
import { Chevron, TenantMark, cn } from "@/components/ui/primitives";
import {
  IconAssets,
  IconBell,
  IconCases,
  IconChevronDown,
  IconDashboard,
  IconExternal,
  IconReports,
  IconSettings,
  IconSignOut,
  IconUser,
  IconUsers,
} from "./icons";

/* The portal's nav icons, resolved from a string key for the same reason
 * the rail's are (see nav.tsx): a server component cannot hand a client
 * component a function, but it can hand it a key. */
const NAV_LINK_ICONS = {
  dashboard: IconDashboard,
  cases: IconCases,
  assets: IconAssets,
  reports: IconReports,
  settings: IconSettings,
  profile: IconUser,
  users: IconUsers,
} as const;

export type NavLinkIcon = keyof typeof NAV_LINK_ICONS;

/**
 * Sign out.
 *
 * A form rather than an onClick: ending a session is a state change on the
 * server, and the server action is what clears the session cookie — which a
 * click handler could not do. It also means sign-out works with scripting
 * off, which matters more here than anywhere else on the page.
 *
 * The locale comes from the path because both call sites sit inside client
 * components that are not given one, and the redirect afterwards has to land
 * on the sign-in screen in the language the user was reading.
 */
function SignOutForm({
  label,
  className,
  iconClassName,
}: {
  label: string;
  className: string;
  iconClassName: string;
}) {
  const pathname = usePathname();
  const locale = pathname.split("/")[1] || "en";

  return (
    <form action={signOutAction} className="contents">
      <input type="hidden" name="locale" value={locale} />
      <button type="submit" role="menuitem" className={className}>
        <IconSignOut className={iconClassName} />
        <span className="min-w-0 truncate">{label}</span>
      </button>
    </form>
  );
}

/** Icons for the account menu's own entries. Separate from the nav set
 *  because these are account destinations, not navigation. */
const MENU_ICONS = {
  user: IconUser,
  users: IconUsers,
  settings: IconSettings,
  bell: IconBell,
} as const;

export type MenuIcon = keyof typeof MENU_ICONS;

export interface AccountLink {
  href: string;
  label: string;
  icon: MenuIcon;
}

/** Nav link for a horizontal bar.
 *
 *  Two treatments. `tab` is the console's understated underline. `pill` is
 *  the portal's: a filled, rounded destination with its own icon, which is
 *  what an occasional visitor can actually aim at — the 13px underlined
 *  text the portal used before gave a thumb a 30px-tall target with no
 *  visible boundary, and read as a row of links rather than a navigation.
 *
 *  The underline and the fill both scale on X only, so the active marker is
 *  compositor-only and cannot reflow the bar. */
export function NavLink({
  href,
  children,
  variant = "tab",
  icon,
  count,
}: {
  href: string;
  children: ReactNode;
  variant?: "tab" | "pill";
  /** Resolved from a key: a function cannot cross the server boundary. */
  icon?: NavLinkIcon;
  count?: number;
}) {
  const pathname = usePathname();
  const seg = href.split("/").filter(Boolean);
  const last = seg[seg.length - 1];
  const isIndex = last === "console" || last === "portal" || seg.length <= 2;
  const active = isIndex ? pathname === href : pathname.startsWith(href);
  const Icon = icon ? NAV_LINK_ICONS[icon] : null;

  if (variant === "pill") {
    return (
      <Link
        href={href}
        aria-current={active ? "page" : undefined}
        className={cn(
          "tap t-fast relative inline-flex shrink-0 items-center gap-2 rounded-sm px-3 py-2 text-ui font-medium",
          active
            ? "bg-accent-subtle text-accent-text"
            : "text-ink-2 hover:bg-sunken hover:text-ink",
        )}
      >
        {Icon ? (
          <Icon
            className={cn("size-[17px] shrink-0", active ? "text-accent" : "text-ink-3")}
          />
        ) : null}
        <span className="whitespace-nowrap">{children}</span>
        {count ? (
          <span
            className={cn(
              "num inline-flex min-w-[20px] items-center justify-center rounded-pill px-1.5 text-micro font-semibold leading-[18px]",
              active ? "bg-accent text-accent-on" : "bg-inset text-ink-2",
            )}
          >
            {count}
          </span>
        ) : null}
      </Link>
    );
  }

  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "tap t-fast relative whitespace-nowrap px-3 py-3 text-ui font-medium",
        active ? "text-ink" : "text-ink-3 hover:text-ink",
      )}
    >
      {children}
      <span
        aria-hidden
        className={cn(
          "absolute inset-x-2 bottom-0 h-[2px] rounded-t-full bg-accent transition-transform duration-150",
          active ? "scale-x-100" : "scale-x-0",
        )}
      />
    </Link>
  );
}

/** Language switch. Rewrites the current path's locale segment so the user
 *  stays on the screen they were reading — switching language mid-case
 *  must not send them back to a dashboard. */
export function LocaleToggle({ locale, label }: { locale: Locale; label: string }) {
  const pathname = usePathname();

  const swap = (next: Locale) => {
    const parts = pathname.split("/");
    parts[1] = next;
    return parts.join("/") || `/${next}`;
  };

  return (
    <div
      className="inline-flex shrink-0 overflow-hidden rounded-sm border border-border bg-surface"
      role="group"
      aria-label={label}
    >
      {LOCALES.map((l) => (
        <Link
          key={l}
          href={swap(l)}
          aria-current={l === locale ? "true" : undefined}
          className={cn(
            /* min-h/min-w carry the 24px target minimum. The glyphs are
               one and two characters wide, so padding alone left the
               Arabic one well under it. */
            "inline-flex min-h-6 min-w-6 items-center justify-center px-2 py-1 text-meta font-semibold uppercase tracking-wider transition-colors",
            l === locale ? "bg-ink text-surface" : "text-ink-3 hover:bg-sunken hover:text-ink",
          )}
          lang={l}
        >
          {l === "ar" ? "ع" : "EN"}
        </Link>
      ))}
    </div>
  );
}

/** Tenant scope selector. Narrows every operator view to one tenant.
 *  In production this only shapes the request; isolation itself is enforced
 *  by row-level security server-side (FR-TEN-03). */
export function TenantSwitcher({
  locale,
  tenants,
  allLabel,
  tenantLabel,
}: {
  locale: Locale;
  tenants: Array<{ id: string; name: string; mark: string; accent: string; openCases: number }>;
  allLabel: string;
  tenantLabel: string;
}) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const router = useRouter();
  const current = tenants.find((x) => x.id === selected);

  return (
    <div className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="listbox"
        className="flex items-center gap-2 rounded-sm border border-border bg-surface px-2 py-1.5 text-ui hover:bg-sunken"
      >
        {current ? (
          <TenantMark mark={current.mark} accent={current.accent} size="sm" />
        ) : (
          <span aria-hidden className="inline-flex size-5 shrink-0 items-center justify-center rounded-xs border border-border-strong text-micro font-semibold text-ink-3">
            ∗
          </span>
        )}
        <span className="max-w-[150px] truncate font-medium text-ink">
          {current ? current.name : `${tenantLabel}: ${allLabel}`}
        </span>
        <svg viewBox="0 0 16 16" aria-hidden className="size-3 shrink-0 text-ink-3" fill="currentColor">
          <path d="M4 6l4 4 4-4z" />
        </svg>
      </button>

      {open ? (
        <>
          {/* Click-away layer. */}
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} aria-hidden />
          <ul
            role="listbox"
            className="absolute start-0 top-[calc(100%+4px)] z-40 w-[260px] overflow-hidden rounded-md border border-border-strong bg-surface shadow-lg"
          >
            <li>
              <button
                type="button"
                onClick={() => {
                  setSelected(null);
                  setOpen(false);
                  router.refresh();
                }}
                className="flex w-full items-center gap-2 border-b border-border px-3 py-2 text-start text-ui hover:bg-sunken"
              >
                <span aria-hidden className="inline-flex size-5 shrink-0 items-center justify-center rounded-xs border border-border-strong text-micro text-ink-3">
                  ∗
                </span>
                <span className="font-medium">{`${tenantLabel}: ${allLabel}`}</span>
              </button>
            </li>
            {tenants.map((x) => (
              <li key={x.id}>
                <button
                  type="button"
                  onClick={() => {
                    setSelected(x.id);
                    setOpen(false);
                  }}
                  className="flex w-full items-center gap-2 border-b border-border px-3 py-2 text-start text-ui last:border-0 hover:bg-sunken"
                  lang={locale}
                >
                  <TenantMark mark={x.mark} accent={x.accent} size="sm" />
                  <span className="min-w-0 flex-1 truncate">{x.name}</span>
                  <span className="num shrink-0 text-meta text-ink-3">{x.openCases}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </div>
  );
}

/** Tab strip used inside case detail and admin pages.
 *
 *  Panels arrive as already-rendered nodes rather than a render callback: a
 *  server component cannot hand a function to a client component, and
 *  rendering every panel up front means all of them land in the static HTML
 *  — so switching tabs in the demo is instant and needs no request.
 *  Inactive panels are hidden rather than unmounted, which also preserves
 *  scroll position when moving between them. */
export function Tabs({
  panels,
  initial,
}: {
  panels: Array<{ id: string; label: string; count?: number; content: ReactNode }>;
  /** Which tab to open on first render, when something in the URL says so.
   *
   *  Tab state is client state deliberately — switching panels is not a
   *  decision and should not cost a request. But an action panel *is* URL
   *  state, and a panel that lives on a tab other than the first would be
   *  invisible when its link was opened cold or returned to after a
   *  refusal. The server knows which tab the open panel belongs to, so it
   *  seeds the initial value rather than this component guessing. */
  initial?: string;
}) {
  const [active, setActive] = useState(
    initial && panels.some((p) => p.id === initial) ? initial : panels[0]?.id,
  );
  const baseId = useId();

  return (
    <div className="flex flex-col">
      <div role="tablist" className="scroll-strip flex gap-0.5 border-b border-border-strong">
        {panels.map((tab) => {
          const isActive = tab.id === active;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              id={`${baseId}-tab-${tab.id}`}
              aria-selected={isActive}
              aria-controls={`${baseId}-panel-${tab.id}`}
              onClick={() => setActive(tab.id)}
              className={cn(
                "relative flex shrink-0 items-center gap-1.5 whitespace-nowrap px-3 py-2 text-ui transition-colors",
                isActive ? "font-medium text-ink" : "text-ink-3 hover:text-ink",
              )}
            >
              {tab.label}
              {tab.count != null ? (
                <span className="num text-meta text-ink-3">{tab.count}</span>
              ) : null}
              <span
                aria-hidden
                className={cn(
                  "absolute inset-x-1.5 -bottom-px h-[2px]",
                  isActive ? "bg-ink" : "bg-transparent",
                )}
              />
            </button>
          );
        })}
      </div>

      {panels.map((tab) => (
        <div
          key={tab.id}
          role="tabpanel"
          id={`${baseId}-panel-${tab.id}`}
          aria-labelledby={`${baseId}-tab-${tab.id}`}
          hidden={tab.id !== active}
          className="pt-4"
        >
          {tab.content}
        </div>
      ))}
    </div>
  );
}

/** Disclosure used for long evidence payloads and change histories. */
export function Disclosure({
  summary,
  children,
  defaultOpen = false,
}: {
  summary: ReactNode;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  return (
    <details open={defaultOpen} className="group">
      <summary className="flex cursor-pointer list-none items-center gap-1.5 text-body font-medium text-accent hover:underline">
        {/* Two chevrons rather than one CSS-rotated glyph: `details[open]`
            cannot be read from a child's class list, and composing a mirror
            with a rotation is what previously made the Arabic arrow point
            up. Each state is drawn explicitly instead. */}
        <span className="group-open:hidden"><Chevron size={11} /></span>
        <span className="hidden group-open:inline"><Chevron size={11} open /></span>
        {summary}
      </summary>
      <div className="pt-3">{children}</div>
    </details>
  );
}

/* ─────────────────────────────────────────────────────────────────────────
 * Account menu.
 *
 * The portal previously showed a name, a role and an avatar as three inert
 * spans — and the name and role were `hidden sm:flex`, so on a phone the
 * only thing identifying the signed-in user was two initials in a circle,
 * with no way to sign out at all. This turns that corner into a real menu.
 *
 * Deliberately a plain button + list rather than a `<select>` or a
 * roving-tabindex menubar: the contents are links and one action, so native
 * Tab order through them is the behaviour a user already expects, and Tab
 * also closes the menu by leaving it.
 * ───────────────────────────────────────────────────────────────────────── */

export function AccountMenu({
  name,
  role,
  initials,
  tone = "light",
  labels,
  links = [],
  switchHref,
  switchLabel,
}: {
  name: string;
  role: string;
  initials: string;
  /** `tinted` sits on the portal's tenant-coloured bar. */
  tone?: "light" | "tinted";
  labels: { account: string; signOut: string };
  /** Account destinations — profile, settings, the tenant's own user list.
   *  Icons arrive as string keys because a function cannot cross the
   *  server/client boundary. */
  links?: AccountLink[];
  /** Null for a user who has only one of the two faces of the product: an
   *  operator has no portal of their own, and a tenant user has no console.
   *  Offering the other one leads to a screen with nothing on it. */
  switchHref?: string | null;
  switchLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement | null>(null);

  // Escape closes; so does focus leaving the subtree, which is what makes
  // Tab feel right without trapping it. `focusout` fires before the next
  // element receives focus, so `relatedTarget` is the one to test.
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setOpen(false);
        root.current?.querySelector("button")?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <div
      ref={root}
      className="relative shrink-0"
      // React's onBlur IS focusout — it bubbles, unlike the DOM's blur —
      // so one handler on the wrapper closes the menu as soon as focus
      // leaves the subtree. `relatedTarget` is where focus is going.
      onBlur={(e) => {
        if (!root.current?.contains(e.relatedTarget)) setOpen(false);
      }}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        aria-haspopup="menu"
        aria-label={`${labels.account}: ${name}`}
        className={cn(
          "tap t-fast flex items-center gap-2 rounded-pill py-1 ps-1 pe-1 sm:pe-2",
          tone === "tinted" ? "hover:bg-sunken" : "hover:bg-sunken",
        )}
      >
        <span
          aria-hidden
          className="inline-flex size-8 shrink-0 items-center justify-center rounded-pill bg-accent-subtle font-mono text-meta font-semibold text-accent-text"
        >
          {initials}
        </span>
        {/* The name is the thing worth the horizontal space; the role is
            detail that the open menu repeats, so it drops out first. */}
        <span className="hidden min-w-0 flex-col items-start leading-tight md:flex">
          <span className="max-w-[16ch] truncate text-body font-medium text-ink">{name}</span>
          <span className="max-w-[16ch] truncate text-meta text-ink-3">{role}</span>
        </span>
        <IconChevronDown className="hidden size-3.5 shrink-0 text-ink-3 sm:block" />
      </button>

      {open ? (
        <>
          <div className="fixed inset-0 z-30" onClick={() => setOpen(false)} aria-hidden />
          <div
            role="menu"
            aria-label={labels.account}
            className="pop-in absolute end-0 top-[calc(100%+6px)] z-40 w-[248px] overflow-hidden rounded-md border border-border-strong bg-surface shadow-lg"
          >
            <div className="flex items-center gap-2.5 border-b border-border px-3 py-3">
              <span
                aria-hidden
                className="inline-flex size-9 shrink-0 items-center justify-center rounded-pill bg-accent-subtle font-mono text-body font-semibold text-accent-text"
              >
                {initials}
              </span>
              <span className="flex min-w-0 flex-col leading-tight">
                <span className="truncate text-ui font-medium text-ink">{name}</span>
                <span className="truncate text-meta text-ink-3">{role}</span>
              </span>
            </div>

            {links.map((item) => {
              const Icon = MENU_ICONS[item.icon];
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  role="menuitem"
                  onClick={() => setOpen(false)}
                  className="tap t-fast flex items-center gap-2.5 px-3 py-2.5 text-ui text-ink-2 hover:bg-sunken hover:text-ink"
                >
                  <Icon className="size-[16px] shrink-0 text-ink-3" />
                  <span className="min-w-0 truncate">{item.label}</span>
                </Link>
              );
            })}

            {/* Switching surface is a different kind of action from the
                account links above it, so it gets the rule. */}
            {switchHref ? (
              <Link
                href={switchHref}
                role="menuitem"
                onClick={() => setOpen(false)}
                className={cn(
                  "tap t-fast flex items-center gap-2.5 px-3 py-2.5 text-ui text-ink-2 hover:bg-sunken hover:text-ink",
                  links.length > 0 && "border-t border-border",
                )}
              >
                <IconExternal className="size-[16px] shrink-0 text-ink-3" />
                <span className="min-w-0 truncate">{switchLabel}</span>
              </Link>
            ) : null}

            <SignOutForm
              label={labels.signOut}
              className="tap t-fast flex w-full items-center gap-2.5 border-t border-border px-3 py-2.5 text-start text-ui text-ink-2 hover:bg-sunken hover:text-ink"
              iconClassName="size-[16px] shrink-0 text-ink-3"
            />
          </div>
        </>
      ) : null}
    </div>
  );
}

/**
 * Notification bell with an unread count.
 *
 * An anchor to the notification centre rather than a popover panel. The
 * rows that matter here — an escalation with a hold timer, a takedown
 * awaiting approval — need the tenant, the timer and the proposed action to
 * be useful, and a 320px dropdown cannot carry that without turning into a
 * cramped copy of the page it would link to anyway.
 *
 * The count is capped at 9+ so the pill cannot widen the bar, and the
 * accessible name carries the real number — a screen reader should hear
 * "Notifications, 12 unread", not "9 plus".
 */
export function NotificationBell({
  href,
  count,
  label,
}: {
  href: string;
  count: number;
  label: string;
}) {
  const pathname = usePathname();
  const active = pathname === href;

  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      aria-label={count ? `${label} (${count})` : label}
      title={label}
      className={cn(
        "tap t-fast relative inline-flex size-8 items-center justify-center rounded-sm",
        active ? "bg-sunken text-ink" : "text-ink-2 hover:bg-sunken hover:text-ink",
      )}
    >
      <IconBell className="size-[18px]" />
      {count ? (
        <span
          aria-hidden
          className="num absolute -end-0.5 -top-0.5 inline-flex min-w-[15px] items-center justify-center rounded-pill bg-crit px-1 text-[9px] font-bold leading-[15px] text-white"
        >
          {count > 9 ? "9+" : count}
        </span>
      ) : null}
    </Link>
  );
}

/**
 * The account block as it appears at the foot of the mobile drawer, where
 * there is room to show it open rather than behind a second tap.
 */
export function DrawerAccount({
  name,
  role,
  initials,
  labels,
  links = [],
}: {
  name: string;
  role: string;
  initials: string;
  labels: { signOut: string };
  links?: AccountLink[];
}) {
  return (
    <div className="flex flex-col gap-1 border-t border-border px-3 py-3">
      <div className="flex items-center gap-2.5 px-1 py-1.5">
        <span
          aria-hidden
          className="inline-flex size-9 shrink-0 items-center justify-center rounded-pill bg-accent-subtle font-mono text-body font-semibold text-accent-text"
        >
          {initials}
        </span>
        <span className="flex min-w-0 flex-col leading-tight">
          <span className="truncate text-ui font-medium text-ink">{name}</span>
          <span className="truncate text-meta text-ink-3">{role}</span>
        </span>
      </div>
      {links.map((item) => {
        const Icon = MENU_ICONS[item.icon];
        return (
          <Link
            key={item.href}
            href={item.href}
            className="tap t-fast flex items-center gap-2.5 rounded-sm px-1 py-2 text-ui text-ink-2 hover:bg-sunken hover:text-ink"
          >
            <Icon className="size-[17px] shrink-0 text-ink-3" />
            <span className="min-w-0 truncate">{item.label}</span>
          </Link>
        );
      })}

      <SignOutForm
        label={labels.signOut}
        className="tap t-fast flex w-full items-center gap-2.5 rounded-sm px-1 py-2 text-start text-ui text-ink-2 hover:bg-sunken hover:text-ink"
        iconClassName="size-[17px] shrink-0 text-ink-3"
      />
    </div>
  );
}

/** A nav entry inside the portal's drawer. Full-width, 44px, icon-led. */
export function DrawerLink({
  href,
  children,
  icon,
  count,
}: {
  href: string;
  children: ReactNode;
  icon?: NavLinkIcon;
  count?: number;
}) {
  const pathname = usePathname();
  const seg = href.split("/").filter(Boolean);
  const last = seg[seg.length - 1];
  const isIndex = last === "portal" || seg.length <= 2;
  const active = isIndex ? pathname === href : pathname.startsWith(href);
  const Icon = icon ? NAV_LINK_ICONS[icon] : null;

  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "tap t-fast flex items-center gap-3 rounded-sm px-3 py-2.5 text-ui",
        active ? "bg-accent-subtle font-medium text-accent-text" : "text-ink-2 hover:bg-sunken",
      )}
    >
      {Icon ? (
        <Icon className={cn("size-[18px] shrink-0", active ? "text-accent" : "text-ink-3")} />
      ) : null}
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {count ? (
        <span className="num shrink-0 rounded-pill bg-inset px-1.5 text-micro font-semibold leading-[18px] text-ink-2">
          {count}
        </span>
      ) : null}
    </Link>
  );
}
