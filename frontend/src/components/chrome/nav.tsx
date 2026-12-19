"use client";

import Link from "next/link";
import { useEffect, useRef, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import type { Locale } from "@/i18n";
import { cn } from "@/components/ui/primitives";
import { NavDrawer, useNavDrawer } from "./drawer";
import {
  IconAssets,
  IconAudit,
  IconCases,
  IconCollapse,
  IconCommand,
  IconDashboard,
  IconFindings,
  IconHealth,
  IconOperations,
  IconPlaybook,
  IconPlug,
  IconReports,
  IconReview,
  IconScoring,
  IconSearch,
  IconSettings,
  IconTakedown,
  IconTemplate,
  IconTenants,
  IconUsers,
} from "./icons";
import { BrandMark, BrandWordmark } from "./wordmark";
import { OPERATOR } from "@/lib/brand";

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
 *   · mobile            — the same item list inside the shared drawer
 *                         (see drawer.tsx), opened from the top bar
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
  users: IconUsers,
  templates: IconTemplate,
  playbooks: IconPlaybook,
  scoring: IconScoring,
  operations: IconOperations,
  integrations: IconPlug,
  health: IconHealth,
  audit: IconAudit,
  settings: IconSettings,
  assets: IconAssets,
} as const;

export type NavIcon = keyof typeof ICONS;

export interface NavEntry {
  href: string;
  label: string;
  icon: NavIcon;
  count?: number;
  countTone?: "crit" | "accent";
  /** Capability the destination needs, if it needs one. The shell drops
   *  entries the signed-in principal does not hold — for the look of the
   *  thing, not as the control: the server refuses the call either way. */
  need?: string;
}

export interface NavSection {
  title: string;
  items: NavEntry[];
}

export function NavRail({
  locale,
  sections,
  subtitle,
  footer,
  labels,
}: {
  locale: Locale;
  sections: NavSection[];
  subtitle: string;
  footer?: ReactNode;
  labels: { collapse: string; expand: string; close: string };
}) {
  const { setOpen } = useNavDrawer();
  const pathname = usePathname();

  /* Active item = LONGEST matching href, not every matching prefix.
   *
   * The previous version returned `pathname.startsWith(href)` for any
   * non-index entry, which meant /console/admin/scoring lit up both
   * "Scoring rules" and "Tenants" — two items marked `aria-current="page"`
   * in one rail, which is both wrong to read and invalid. Adding
   * /console/admin/users, /templates and /playbooks would have made it
   * four.
   *
   * So: an exact match always wins, otherwise a prefix match counts only if
   * no other entry in the rail is a more specific prefix of the same path.
   * A case detail still highlights "Cases" because no entry is deeper than
   * /console/cases. */
  const allHrefs = sections.flatMap((s) => s.items.map((i) => i.href));

  /** The section root (…/console, …/portal) is a prefix of every other
   *  entry, so it only ever matches exactly — otherwise "Dashboard" would
   *  light up on every screen in the product. */
  const isSectionRoot = (href: string) => {
    const last = href.split("/").filter(Boolean).pop();
    return last === "console" || last === "portal";
  };

  const isActive = (href: string) => {
    if (pathname === href) return true;
    if (isSectionRoot(href)) return false;
    if (!pathname.startsWith(`${href}/`)) return false;
    return !allHrefs.some(
      (other) =>
        other !== href &&
        other.length > href.length &&
        (pathname === other || pathname.startsWith(`${other}/`)),
    );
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

  const railBody = (
    <>
      <div className="rail-head flex h-14 items-center gap-2.5 border-b border-nav-border px-3">
        <Link
          href={`/${locale}/console`}
          onClick={() => setOpen(false)}
          className="flex min-w-0 items-center gap-2.5 text-nav-text"
          /* The link labels itself rather than leaning on its contents:
             collapsed, the wordmark is hidden and the mark is all that is
             left to click. The wordmark inside is decorative for the same
             reason — otherwise it announces the name a second time. */
          aria-label={locale === "ar" ? OPERATOR.nameAr : OPERATOR.name}
        >
          <BrandMark className="size-[22px] text-nav-accent" />
          {/* No `truncate` on the wordmark. In Arabic it is an SVG whose box
              carries the kasra's descent, and `overflow: hidden` on a
              one-em line box is exactly what clips the mark off. */}
          <span className="rail-wide flex min-w-0 flex-col leading-none">
            <BrandWordmark locale={locale} decorative />
            <span className="mt-1 truncate text-micro font-medium uppercase tracking-[0.07em] text-nav-dim rtl:normal-case rtl:tracking-normal">
              {subtitle}
            </span>
          </span>
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-2 py-3" aria-label={subtitle}>
        {sections.map((section) => (
          <div key={section.title} className="mb-1">
            <p className="rail-wide px-2.5 pb-1.5 pt-3 text-micro font-semibold uppercase tracking-[0.07em] text-nav-dim/70 rtl:normal-case rtl:tracking-normal">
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
                      // Closed here as well as on the drawer's own route
                      // effect, so re-tapping the page you are already on
                      // still dismisses the panel.
                      onClick={() => setOpen(false)}
                      aria-current={active ? "page" : undefined}
                      title={item.label}
                      className={cn(
                        "rail-item tap t-fast group relative flex items-center gap-2.5 rounded-sm px-2.5 py-2 text-ui",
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
                              "rail-wide num inline-flex min-w-[20px] items-center justify-center rounded-pill px-1.5 text-micro font-semibold leading-[18px]",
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
          className="rail-item t-fast flex w-full items-center gap-2.5 rounded-sm px-2.5 py-2 text-body text-nav-dim hover:bg-nav-hover hover:text-nav-text"
        >
          <IconCollapse className="size-[17px] shrink-0" />
          {/* Both labels are rendered and CSS shows one, which is also what
              gives the button the right ACCESSIBLE NAME in each state:
              `display: none` content is excluded from the name computation,
              so the collapsed rail announces "Expand" without this component
              ever reading the attribute it toggles. The previous version
              hard-coded "Collapse" and kept saying it while collapsed. */}
          <span className="rail-wide truncate">{labels.collapse}</span>
          <span className="rail-narrow sr-only">{labels.expand}</span>
        </button>
      </div>
    </>
  );

  return (
    <>
      {/* Desktop rail. Width comes from CSS via the `data-rail` attribute. */}
      <aside className="rail on-dark no-print sticky top-0 hidden h-screen shrink-0 flex-col bg-nav transition-[inline-size] duration-200 ease-[cubic-bezier(0.2,0.6,0.3,1)] lg:flex">
        {railBody}
      </aside>

      {/* Mobile: the same item list, in the shared drawer. Opened by the
          <MenuButton /> the shell puts in its top bar. */}
      <NavDrawer label={subtitle} closeLabel={labels.close} tone="dark">
        {railBody}
      </NavDrawer>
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

  /* `max-w` belongs on the label, not the input: the label is the
     positioning context for the icon and the shortcut hint, so if it stays
     wider than the field, `end-2` anchors the hint to the edge of the empty
     flex slot instead of the edge of the input. */
  return (
    <label className="relative flex min-w-0 max-w-[440px] flex-1 items-center">
      <IconSearch className="pointer-events-none absolute start-2.5 size-[15px] text-muted" />
      <span className="sr-only">{label}</span>
      <input
        ref={input}
        type="search"
        placeholder={placeholder}
        className="t-fast h-9 w-full rounded-sm border border-border bg-surface pe-3 ps-8 text-ui text-ink placeholder:text-muted hover:border-border-strong focus:border-accent sm:h-8 sm:pe-14"
      />
      {/* Shortcut hint. Hidden on small screens, where there is no keyboard.
          The inner `dir="ltr"` is load-bearing: this is a flex row, and a
          flex row reverses its items under `direction: rtl`, so in Arabic
          the glyph and the letter swapped and the hint read "K ⌘". Key names
          are Latin in every locale, so the content is pinned LTR.
          It sits on the inner span rather than the <kbd> on purpose —
          `dir` on the <kbd> would also resolve its own `inset-inline-end`
          against LTR and throw the hint to the far side of the field, the
          same trap `.num` documents for `text-align: start`. */}
      <kbd
        aria-hidden
        className="pointer-events-none absolute end-2 hidden rounded-xs border border-border bg-sunken px-1.5 py-0.5 font-sans text-micro font-medium text-muted sm:block"
      >
        <span dir="ltr" className="flex items-center gap-0.5">
          <IconCommand className="size-3" />K
        </span>
      </kbd>
    </label>
  );
}

/** Skip link. First focusable element on the page; invisible until focused. */
export function SkipLink({ label, target = "#main" }: { label: string; target?: string }) {
  return (
    <a
      href={target}
      className="skip-link rounded-sm border border-accent-border bg-surface px-3 py-2 text-ui font-medium text-accent-text shadow-md"
    >
      {label}
    </a>
  );
}
