"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { usePathname } from "next/navigation";
import { cn } from "@/components/ui/primitives";
import { IconClose, IconMenu } from "./icons";

/* ─────────────────────────────────────────────────────────────────────────
 * Mobile navigation drawer.
 *
 * One drawer serves both shells. The console opens it from the topbar and
 * fills it with the rail; the portal opens it from its app bar and fills it
 * with the tab list plus the account block. Same panel, same gesture, same
 * keyboard behaviour on both surfaces — which is the whole reason it is a
 * shared piece rather than two.
 *
 * Why a context rather than props: the button that opens the drawer lives
 * inside a header that the SERVER renders, and the panel lives next to the
 * navigation. Threading `open`/`setOpen` between them would mean turning
 * both headers into client components and passing state down through
 * server-rendered children, which React does not allow. A provider wrapping
 * the shell lets the trigger and the panel find each other while everything
 * between them stays on the server.
 *
 * The previous mobile affordance was a floating circle pinned to the bottom
 * corner. It was replaced because it sat on top of the content it was
 * supposed to navigate away from, it had no label until you opened it, and
 * it put the primary navigation somewhere no other application keeps it.
 * ───────────────────────────────────────────────────────────────────────── */

interface DrawerCtx {
  open: boolean;
  setOpen: (v: boolean) => void;
}

const Ctx = createContext<DrawerCtx>({ open: false, setOpen: () => {} });

export function NavDrawerProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return <Ctx.Provider value={{ open, setOpen }}>{children}</Ctx.Provider>;
}

export function useNavDrawer() {
  return useContext(Ctx);
}

/**
 * The hamburger. Lives in the top bar on small screens and disappears at
 * `lg`, where the rail or the horizontal nav takes over.
 *
 * `tone` exists because the console's bar is light and the portal's app bar
 * is tenant-tinted; the glyph has to stay legible on both.
 */
export function MenuButton({
  label,
  tone = "light",
  at = "lg",
  className,
}: {
  label: string;
  tone?: "light" | "dark";
  /** The width at which the surface's own navigation takes over. The
   *  console's rail needs 1024px; the portal's four pills fit from 768. */
  at?: "md" | "lg";
  className?: string;
}) {
  const { open, setOpen } = useNavDrawer();
  return (
    <button
      type="button"
      onClick={() => setOpen(true)}
      aria-label={label}
      aria-expanded={open}
      aria-haspopup="dialog"
      className={cn(
        "tap press t-fast -ms-1 inline-flex size-9 shrink-0 items-center justify-center rounded-sm",
        at === "md" ? "md:hidden" : "lg:hidden",
        tone === "dark"
          ? "text-nav-text hover:bg-nav-hover"
          : "text-ink-2 hover:bg-sunken hover:text-ink",
        className,
      )}
    >
      <IconMenu className="size-[20px]" />
    </button>
  );
}

/**
 * The panel itself. Renders nothing at all when closed, so there is no
 * hidden tab stop and no second copy of the navigation in the accessibility
 * tree while the drawer is shut.
 *
 * Three behaviours a drawer has to get right, all here rather than at the
 * two call sites:
 *   · Escape closes it, and focus lands inside it when it opens, so a
 *     keyboard user is never left behind the scrim.
 *   · Tab is trapped within the panel while it is open — without this the
 *     focus ring walks invisibly through the page underneath.
 *   · The body stops scrolling, and a route change closes it, because
 *     tapping a destination should take you there rather than leave the
 *     menu sitting over the page you just asked for.
 */
export function NavDrawer({
  label,
  closeLabel,
  children,
  tone = "dark",
  at = "lg",
}: {
  label: string;
  closeLabel: string;
  children: ReactNode;
  /** `dark` for the console rail, `light` for the portal. */
  tone?: "dark" | "light";
  /** Must match the <MenuButton /> that opens it. */
  at?: "md" | "lg";
}) {
  const { open, setOpen } = useNavDrawer();
  const panel = useRef<HTMLDivElement | null>(null);
  const pathname = usePathname();

  const close = useCallback(() => setOpen(false), [setOpen]);

  // A route change closes the drawer. This is an effect on `pathname`
  // rather than an onClick on every link because the drawer also holds
  // links it does not render itself (the shells pass their own footers in),
  // and because a browser back gesture has to close it too.
  useEffect(() => {
    setOpen(false);
  }, [pathname, setOpen]);

  useEffect(() => {
    if (!open) return;

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        close();
        return;
      }
      if (e.key !== "Tab" || !panel.current) return;
      const stops = panel.current.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input, select, textarea, [tabindex]:not([tabindex="-1"])',
      );
      if (!stops.length) return;
      const first = stops[0];
      const last = stops[stops.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panel.current?.querySelector<HTMLElement>("button, a[href]")?.focus();

    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [open, close]);

  if (!open) return null;

  return (
    <div className={cn("fixed inset-0 z-50", at === "md" ? "md:hidden" : "lg:hidden")}>
      <button
        type="button"
        aria-label={closeLabel}
        onClick={close}
        className="scrim-in absolute inset-0 bg-ink/50 backdrop-blur-[2px]"
      />
      <div
        ref={panel}
        role="dialog"
        aria-modal="true"
        aria-label={label}
        className={cn(
          "drawer-in safe-b absolute inset-y-0 start-0 flex w-[288px] max-w-[86vw] flex-col shadow-lg",
          tone === "dark" ? "on-dark bg-nav" : "bg-surface",
        )}
      >
        <button
          type="button"
          onClick={close}
          aria-label={closeLabel}
          className={cn(
            "tap t-fast absolute end-2 top-2.5 z-10 inline-flex size-9 items-center justify-center rounded-sm",
            tone === "dark"
              ? "text-nav-dim hover:bg-nav-hover hover:text-nav-text"
              : "text-ink-3 hover:bg-sunken hover:text-ink",
          )}
        >
          <IconClose className="size-[18px]" />
        </button>
        {children}
      </div>
    </div>
  );
}
