"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import type { Locale } from "@/i18n";
import { cn } from "@/components/ui/primitives";
import {
  IconAssets,
  IconCases,
  IconClose,
  IconCollapse,
  IconCommand,
  IconDashboard,
  IconFindings,
  IconHealth,
  IconMenu,
  IconReports,
  IconReview,
  IconScoring,
  IconSearch,
  IconShield,
  IconTakedown,
  IconTenants,
} from "./icons";

/* ─────────────────────────────────────────────────────────────────────────
 * Navigation rail.
 *
 * Dark chrome, light content. The rail recedes so the data carries the
 * screen, which is the main reason this is easier on the eyes over a long
 * session than an all-light layout.
 *
 * Three states, one component:
 *   · desktop expanded  — 232px, labels visible
 *   · desktop collapsed — 60px, icons only, labels as tooltips
 *   · mobile            — off-canvas drawer over a scrim
 *
 * The collapsed state is NOT React state. It is a `data-rail` attribute on
 * <html>, set before first paint by the inline script in the locale layout
 * and toggled directly on the DOM here. See the rail block in globals.css.
 * That buys three things: no hydration mismatch (the server never guesses),
 * no cascading render from a setState-in-effect, and no width flash on load.
 * ───────────────────────────────────────────────────────────────────────── */

export const RAIL_STORAGE_KEY = "bp.rail.collapsed";

/** The inline script. Exported so the layout and this file cannot drift. */
export const RAIL_INIT_SCRIPT = `try{if(localStorage.getItem('${RAIL_STORAGE_KEY}')==='1')document.documentElement.setAttribute('data-rail','collapsed')}catch(e){}`;

/* Icons are resolved HERE from a string key, rather than being passed in as
 * components. A function cannot cross the server/client boundary, so a
 * server-rendered shell handing this client component an icon component
 * fails the build outright. A key is serialisable; the map is local. */
const ICONS = {
  dashboard: IconDashboard,
  review: IconReview,
  cases: IconCases,
  findings: IconFindings,
  takedowns: IconTakedown,
  reports: IconReports,
  tenants: IconTenants,
  scoring: IconScoring,
  health: IconHealth,
  assets: IconAssets,
} as const;

export type NavIcon = keyof typeof ICONS;

export interface NavEntry {
  href: string;
  label: string;
  icon: NavIcon;
  count?: number;
  countTone?: "crit" | "accent";
}

export interface NavSection {
  title: string;
  items: NavEntry[];
}

export function NavRail({
  locale,
  sections,
  brand,
  subtitle,
  footer,
  labels,
}: {
  locale: Locale;
  sections: NavSection[];
  brand: string;
  subtitle: string;
  footer?: ReactNode;
  labels: { toggleMenu: string; collapse: string; expand: string; close: string };
}) {
  const [drawer, setDrawer] = useState(false);
  const pathname = usePathname();
  const closeBtn = useRef<HTMLButtonElement | null>(null);

  const isActive = (href: string) => {
    const seg = href.split("/").filter(Boolean);
    const last = seg[seg.length - 1];
    // Index routes match exactly; sections match by prefix so a case detail
    // still highlights "Cases".
    const isIndex = last === "console" || last === "portal" || seg.length <= 2;
    return isIndex ? pathname === href : pathname.startsWith(href);
  };

  /** Toggles the attribute and the stored preference. No React state, so
   *  this triggers no re-render at all — the browser just recalculates the
   *  rail's width from CSS. */
  const toggleCollapsed = () => {
    const root = document.documentElement;
    const next = root.getAttribute("data-rail") !== "collapsed";
    if (next) root.setAttribute("data-rail", "collapsed");
    else root.removeAttribute("data-rail");
    try {
      localStorage.setItem(RAIL_STORAGE_KEY, next ? "1" : "0");
    } catch {
      /* private mode or blocked storage — the attribute still applied */
    }
  };

  // Escape closes the drawer, the body does not scroll behind it, and focus
  // moves into the panel so a keyboard user is not left behind the scrim.
  useEffect(() => {
    if (!drawer) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setDrawer(false);
    };
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeBtn.current?.focus();
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [drawer]);

  const railBody = (
    <>
      <div className="rail-head flex h-14 items-center gap-2.5 border-b border-nav-border px-3">
        <Link
          href={`/${locale}/console`}
          onClick={() => setDrawer(false)}
          className="flex min-w-0 items-center gap-2.5 text-nav-text"
          aria-label={brand}
        >
          <IconShield className="size-[22px] shrink-0 text-nav-accent" />
          <span className="rail-wide flex min-w-0 flex-col leading-none">
            <span className="display truncate text-[15px] text-nav-text">{brand}</span>
            <span className="mt-1 truncate text-[10px] font-medium uppercase tracking-[0.07em] text-nav-dim">
              {subtitle}
            </span>
          </span>
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 py-3" aria-label={subtitle}>
        {sections.map((section) => (
          <div key={section.title} className="mb-1">
            <p className="rail-wide px-2.5 pb-1.5 pt-3 text-[10px] font-semibold uppercase tracking-[0.07em] text-nav-dim/70">
              {section.title}
            </p>
            <div className="rail-narrow mx-2.5 my-2 h-px bg-nav-border" aria-hidden />
            <ul className="flex flex-col gap-0.5">
              {section.items.map((item) => {
                const active = isActive(item.href);
                const Icon = ICONS[item.icon];
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      // Closing on click rather than on a pathname effect:
                      // a setState inside an effect cascades renders.
                      onClick={() => setDrawer(false)}
                      aria-current={active ? "page" : undefined}
                      title={item.label}
                      className={cn(
                        "rail-item t-fast group relative flex items-center gap-2.5 rounded-[var(--radius-sm)] px-2.5 py-2 text-[13px]",
                        active
                          ? "bg-nav-hover font-medium text-nav-text"
                          : "text-nav-dim hover:bg-nav-hover/60 hover:text-nav-text",
                      )}
                    >
                      {/* Active marker: a bar on the inline edge. Scales on
                          Y only, so it is compositor-only. */}
                      <span
                        aria-hidden
                        className={cn(
                          "absolute inset-y-1.5 start-0 w-[2.5px] rounded-e-full bg-nav-accent transition-transform duration-150",
                          active ? "scale-y-100" : "scale-y-0",
                        )}
                      />
                      <Icon
                        className={cn(
                          "t-fast size-[17px] shrink-0",
                          active ? "text-nav-accent" : "text-nav-dim group-hover:text-nav-text",
                        )}
                      />
                      <span className="rail-wide min-w-0 flex-1 truncate">{item.label}</span>
                      {item.count ? (
                        <>
                          <span
                            className={cn(
                              "rail-wide num inline-flex min-w-[20px] items-center justify-center rounded-[var(--radius-pill)] px-1.5 text-[10.5px] font-semibold leading-[18px]",
                              item.countTone === "crit"
                                ? "bg-crit text-white"
                                : "bg-nav-accent/15 text-nav-accent",
                            )}
                          >
                            {item.count}
                          </span>
                          {/* Collapsed: a dot, so the rail never widens to
                              fit a number. */}
                          <span
                            aria-hidden
                            className={cn(
                              "rail-narrow absolute end-1.5 top-1.5 size-1.5 rounded-full",
                              item.countTone === "crit" ? "bg-crit" : "bg-nav-accent",
                            )}
                          />
                        </>
                      ) : null}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>

      {footer ? (
        <div className="rail-wide border-t border-nav-border px-3 py-3">{footer}</div>
      ) : null}

      <div className="hidden border-t border-nav-border px-2 py-2 lg:block">
        <button
          type="button"
          onClick={toggleCollapsed}
          aria-label={labels.collapse}
          title={labels.collapse}
          className="rail-item t-fast flex w-full items-center gap-2.5 rounded-[var(--radius-sm)] px-2.5 py-2 text-[12.5px] text-nav-dim hover:bg-nav-hover hover:text-nav-text"
        >
          <IconCollapse className="size-[17px] shrink-0" />
          <span className="rail-wide truncate">{labels.collapse}</span>
        </button>
      </div>
    </>
  );

  return (
    <>
      {/* Mobile trigger. */}
      <button
        type="button"
        onClick={() => setDrawer(true)}
        aria-label={labels.toggleMenu}
        aria-expanded={drawer}
        className="press t-fast fixed bottom-4 end-4 z-40 inline-flex size-11 items-center justify-center rounded-[var(--radius-pill)] border border-nav-border bg-nav text-nav-text shadow-lg lg:hidden"
      >
        <IconMenu className="size-5" />
      </button>

      {/* Desktop rail. Width comes from CSS via the `data-rail` attribute. */}
      <aside className="rail on-dark no-print sticky top-0 hidden h-screen shrink-0 flex-col bg-nav transition-[inline-size] duration-200 ease-[cubic-bezier(0.2,0.6,0.3,1)] lg:flex">
        {railBody}
      </aside>

      {/* Mobile drawer. */}
      {drawer ? (
        <div className="fixed inset-0 z-50 lg:hidden">
          <button
            type="button"
            aria-label={labels.close}
            onClick={() => setDrawer(false)}
            className="pop-in absolute inset-0 bg-ink/45 backdrop-blur-[1px]"
          />
          <aside
            className="pop-in on-dark absolute inset-y-0 start-0 flex w-[264px] max-w-[84vw] flex-col bg-nav shadow-lg"
            role="dialog"
            aria-modal="true"
            aria-label={subtitle}
          >
            <button
              ref={closeBtn}
              type="button"
              onClick={() => setDrawer(false)}
              aria-label={labels.close}
              className="t-fast absolute end-2 top-3.5 z-10 inline-flex size-8 items-center justify-center rounded-[var(--radius-sm)] text-nav-dim hover:bg-nav-hover hover:text-nav-text"
            >
              <IconClose className="size-[18px]" />
            </button>
            {railBody}
          </aside>
        </div>
      ) : null}
    </>
  );
}

/**
 * Quick access. A search field that doubles as the keyboard entry point —
 * `/` or Ctrl/Cmd-K focuses it from anywhere, which is the shortcut users of
 * this class of tool reach for first.
 */
export function QuickAccess({ placeholder, label }: { placeholder: string; label: string }) {
  const input = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = input.current;
      if (!el) return;
      const typing =
        document.activeElement instanceof HTMLInputElement ||
        document.activeElement instanceof HTMLTextAreaElement;
      if ((e.key === "k" && (e.metaKey || e.ctrlKey)) || (e.key === "/" && !typing)) {
        e.preventDefault();
        el.focus();
      }
      if (e.key === "Escape" && document.activeElement === el) el.blur();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  return (
    <label className="relative flex min-w-0 flex-1 items-center">
      <IconSearch className="pointer-events-none absolute start-2.5 size-[15px] text-muted" />
      <span className="sr-only">{label}</span>
      <input
        ref={input}
        type="search"
        placeholder={placeholder}
        className="t-fast h-8 w-full max-w-[440px] rounded-[var(--radius-sm)] border border-border bg-surface pe-14 ps-8 text-[13px] text-ink placeholder:text-muted hover:border-border-strong focus:border-accent"
      />
      {/* Shortcut hint. Hidden on small screens, where there is no keyboard. */}
      <kbd
        aria-hidden
        className="pointer-events-none absolute end-2 hidden items-center gap-0.5 rounded-[var(--radius-xs)] border border-border bg-sunken px-1.5 py-0.5 font-sans text-[10px] font-medium text-muted sm:inline-flex"
      >
        <IconCommand className="size-3" />K
      </kbd>
    </label>
  );
}

/** Skip link. First focusable element on the page; invisible until focused. */
export function SkipLink({ label, target = "#main" }: { label: string; target?: string }) {
  return (
    <a
      href={target}
      className="skip-link rounded-[var(--radius-sm)] border border-accent-border bg-surface px-3 py-2 text-[13px] font-medium text-accent-text shadow-md"
    >
      {label}
    </a>
  );
}
