"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useId, useState, type ReactNode } from "react";
import type { Locale } from "@/i18n";
import { LOCALES } from "@/i18n";
import { Chevron, TenantMark, cn } from "@/components/ui/primitives";

/** Tab-style nav link, used by the portal's horizontal nav. The console
 *  rail renders its own items (see nav.tsx), so this only needs the tab
 *  treatment. The underline scales on X only — compositor-only. */
export function NavLink({
  href,
  children,
  variant = "tab",
}: {
  href: string;
  children: ReactNode;
  variant?: "tab";
}) {
  const pathname = usePathname();
  const seg = href.split("/").filter(Boolean);
  const last = seg[seg.length - 1];
  const isIndex = last === "console" || last === "portal" || seg.length <= 2;
  const active = isIndex ? pathname === href : pathname.startsWith(href);
  void variant;

  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "t-fast relative whitespace-nowrap px-3 py-3 text-[13px] font-medium",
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
      className="inline-flex shrink-0 overflow-hidden rounded-[var(--radius-sm)] border border-border bg-surface"
      role="group"
      aria-label={label}
    >
      {LOCALES.map((l) => (
        <Link
          key={l}
          href={swap(l)}
          aria-current={l === locale ? "true" : undefined}
          className={cn(
            "px-2 py-1 text-[11.5px] font-semibold uppercase tracking-wider transition-colors",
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
        className="flex items-center gap-2 rounded-[var(--radius-sm)] border border-border bg-surface px-2 py-1.5 text-[13px] hover:bg-sunken"
      >
        {current ? (
          <TenantMark mark={current.mark} accent={current.accent} size="sm" />
        ) : (
          <span aria-hidden className="inline-flex size-5 shrink-0 items-center justify-center rounded-[3px] border border-border-strong text-[9px] font-semibold text-ink-3">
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
            className="absolute start-0 top-[calc(100%+4px)] z-40 w-[260px] overflow-hidden rounded-[var(--radius-md)] border border-border-strong bg-surface shadow-[0_6px_20px_rgba(21,20,15,0.12)]"
          >
            <li>
              <button
                type="button"
                onClick={() => {
                  setSelected(null);
                  setOpen(false);
                  router.refresh();
                }}
                className="flex w-full items-center gap-2 border-b border-border px-3 py-2 text-start text-[13px] hover:bg-sunken"
              >
                <span aria-hidden className="inline-flex size-5 shrink-0 items-center justify-center rounded-[3px] border border-border-strong text-[9px] text-ink-3">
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
                  className="flex w-full items-center gap-2 border-b border-border px-3 py-2 text-start text-[13px] last:border-0 hover:bg-sunken"
                  lang={locale}
                >
                  <TenantMark mark={x.mark} accent={x.accent} size="sm" />
                  <span className="min-w-0 flex-1 truncate">{x.name}</span>
                  <span className="num shrink-0 text-[11.5px] text-ink-3">{x.openCases}</span>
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
}: {
  panels: Array<{ id: string; label: string; count?: number; content: ReactNode }>;
}) {
  const [active, setActive] = useState(panels[0]?.id);
  const baseId = useId();

  return (
    <div className="flex flex-col">
      <div role="tablist" className="flex gap-0.5 overflow-x-auto border-b border-border-strong">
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
                "relative flex shrink-0 items-center gap-1.5 whitespace-nowrap px-3 py-2 text-[13px] transition-colors",
                isActive ? "font-medium text-ink" : "text-ink-3 hover:text-ink",
              )}
            >
              {tab.label}
              {tab.count != null ? (
                <span className="num text-[11px] text-ink-3">{tab.count}</span>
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
      <summary className="flex cursor-pointer list-none items-center gap-1.5 text-[12.5px] font-medium text-accent hover:underline">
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
