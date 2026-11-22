import type { ReactNode } from "react";

/* Inline icon set.
 *
 * Hand-drawn on a 20px grid rather than pulled from an icon library: this
 * is ~2 KB of markup against ~40 KB+ for a package, it tree-shakes
 * perfectly because each icon is a function, and the set stays small enough
 * that every glyph matches the others in weight and terminal style.
 *
 * All strokes are 1.6 at 20px with round caps and joins, and all icons
 * inherit `currentColor`, so one component controls colour and size. */

function Svg({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <svg
      viewBox="0 0 20 20"
      aria-hidden
      className={className ?? "size-[18px] shrink-0"}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      {children}
    </svg>
  );
}

export type IconProps = { className?: string };

/* Mirror a directional glyph (an arrow, a door, a chevron that means
 * "forward") under RTL.
 *
 * `origin-center` is the load-bearing half. For an SVG CHILD element Chrome
 * resolves `transform-origin` to `0 0`, not to the `50% 50%` a div gets, so
 * `-scale-x-100` on its own does not mirror the glyph in place — it reflects
 * it across the left edge of the viewBox, where it is clipped and simply
 * vanishes. That is exactly what was happening to the rail's collapse
 * chevron in Arabic. Naming the origin puts it back in the middle of the
 * view box, where the flip reads as a mirror. */
const MIRROR = "origin-center rtl:-scale-x-100";

/** Dashboard — a sparkline in a frame. */
export const IconDashboard = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2.5" y="3.5" width="15" height="13" rx="2.5" />
    <path d="M5.5 12.5l2.5-3 2.5 2 4-4.5" />
  </Svg>
);

/** Review queue — an inbox with an arrow landing in it. */
export const IconReview = (p: IconProps) => (
  <Svg {...p}>
    <path d="M2.5 11.5h4l1 2h5l1-2h4" />
    <path d="M3.5 11.5l2-6.5a1.5 1.5 0 011.4-1h6.2a1.5 1.5 0 011.4 1l2 6.5v3a1.5 1.5 0 01-1.5 1.5h-12a1.5 1.5 0 01-1.5-1.5v-3z" />
  </Svg>
);

/** Cases — stacked folders. */
export const IconCases = (p: IconProps) => (
  <Svg {...p}>
    <path d="M2.5 7.5a2 2 0 012-2h2.8l1.4 1.8h6.8a2 2 0 012 2v5.2a2 2 0 01-2 2h-11a2 2 0 01-2-2v-7z" />
  </Svg>
);

/** Findings — a database of records. */
export const IconFindings = (p: IconProps) => (
  <Svg {...p}>
    <ellipse cx="10" cy="5.5" rx="6.5" ry="2.5" />
    <path d="M3.5 5.5v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-4" />
    <path d="M3.5 9.5v4c0 1.4 2.9 2.5 6.5 2.5s6.5-1.1 6.5-2.5v-4" />
  </Svg>
);

/** Takedowns — an outbound paper plane. */
export const IconTakedown = (p: IconProps) => (
  <Svg {...p}>
    <path d="M17 3.5L8.5 11" />
    <path d="M17 3.5l-5.5 13-3-5.5-5.5-3 14-4.5z" />
  </Svg>
);

/** Reports — a document with lines. */
export const IconReports = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4.5 3.5h7l4.5 4.5v8a1.5 1.5 0 01-1.5 1.5h-10a1.5 1.5 0 01-1.5-1.5v-11a1.5 1.5 0 011.5-1.5z" />
    <path d="M11 3.5V8h4.5M7 11.5h6M7 14h4" />
  </Svg>
);

/** Tenants — two figures. */
export const IconTenants = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="7.5" cy="7" r="2.5" />
    <path d="M3 16c0-2.5 2-4 4.5-4s4.5 1.5 4.5 4" />
    <path d="M13.5 5.4a2.5 2.5 0 010 4.7M14.5 12.3c1.6.5 2.5 1.8 2.5 3.7" />
  </Svg>
);

/** Scoring — sliders. */
export const IconScoring = (p: IconProps) => (
  <Svg {...p}>
    <path d="M3.5 6h13M3.5 14h13" />
    <circle cx="8" cy="6" r="2" />
    <circle cx="13" cy="14" r="2" />
  </Svg>
);

/** System health — a pulse line. */
export const IconHealth = (p: IconProps) => (
  <Svg {...p}>
    <path d="M2.5 10h3l2-4.5 3 9 2-4.5h4" />
  </Svg>
);

/** Assets — a layered stack. */
export const IconAssets = (p: IconProps) => (
  <Svg {...p}>
    <path d="M10 2.8l7 3.7-7 3.7-7-3.7 7-3.7z" />
    <path d="M3 10.5l7 3.7 7-3.7" />
  </Svg>
);

/** Search. */
export const IconSearch = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="8.8" cy="8.8" r="5.3" />
    <path d="M12.8 12.8L17 17" />
  </Svg>
);

/** Hamburger / rail collapse. */
export const IconMenu = (p: IconProps) => (
  <Svg {...p}>
    <path d="M3 5.5h14M3 10h14M3 14.5h14" />
  </Svg>
);

/** Close. */
export const IconClose = (p: IconProps) => (
  <Svg {...p}>
    <path d="M5 5l10 10M15 5L5 15" />
  </Svg>
);

/** Rail collapse — panel with an inward chevron. Mirrors under RTL. */
export const IconCollapse = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2.5" y="3.5" width="15" height="13" rx="2.5" />
    <path d="M7.5 3.5v13" />
    <path d="M13 7.5L10.5 10l2.5 2.5" className={MIRROR} />
  </Svg>
);

/** Shield — the product mark. Stroked outer, filled inner. */
export const IconShield = ({ className }: IconProps) => (
  <svg viewBox="0 0 20 20" aria-hidden className={className ?? "size-5 shrink-0"} fill="none">
    <path
      d="M10 1.9l6.6 2.7v5.7c0 3.9-2.6 6.7-6.6 7.9-4-1.2-6.6-4-6.6-7.9V4.6L10 1.9z"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinejoin="round"
    />
    <path d="M10 5.4l3.4 1.4v3.3c0 2.2-1.4 3.8-3.4 4.5-2-.7-3.4-2.3-3.4-4.5V6.8L10 5.4z" fill="currentColor" />
  </svg>
);

/** External / open-in. */
export const IconExternal = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8 4.5H5a1.5 1.5 0 00-1.5 1.5v9A1.5 1.5 0 005 16.5h9a1.5 1.5 0 001.5-1.5v-3" />
    <path d="M11.5 3.5h5v5M16.5 3.5L9 11" />
  </Svg>
);

/** Download. */
export const IconDownload = (p: IconProps) => (
  <Svg {...p}>
    <path d="M10 3v9M6.5 8.5L10 12l3.5-3.5" />
    <path d="M3.5 14.5v1a1.5 1.5 0 001.5 1.5h10a1.5 1.5 0 001.5-1.5v-1" />
  </Svg>
);

/** Filter funnel. */
export const IconFilter = (p: IconProps) => (
  <Svg {...p}>
    <path d="M3 4.5h14l-5.5 6.2v5.3l-3-1.6v-3.7L3 4.5z" />
  </Svg>
);

/** Keyboard — used on the quick-access hint. */
export const IconCommand = (p: IconProps) => (
  <Svg {...p}>
    <path d="M7.5 7.5h5v5h-5v-5z" />
    <path d="M7.5 7.5V5.8a2.3 2.3 0 10-2.3 2.3h2.3M12.5 7.5V5.8a2.3 2.3 0 112.3 2.3h-2.3M7.5 12.5v1.7a2.3 2.3 0 11-2.3-2.3h2.3M12.5 12.5v1.7a2.3 2.3 0 102.3-2.3h-2.3" />
  </Svg>
);

/** Chevron pointing down — dropdown affordance on menu triggers. */
export const IconChevronDown = (p: IconProps) => (
  <Svg {...p}>
    <path d="M5 7.5l5 5 5-5" />
  </Svg>
);

/** Sign out — a door with an arrow leaving it. Mirrors under RTL. */
export const IconSignOut = (p: IconProps) => (
  <Svg {...p}>
    <g className={MIRROR}>
      <path d="M12.5 5.5V4A1.5 1.5 0 0011 2.5H5A1.5 1.5 0 003.5 4v12A1.5 1.5 0 005 17.5h6a1.5 1.5 0 001.5-1.5v-1.5" />
      <path d="M8 10h9M14 7l3 3-3 3" />
    </g>
  </Svg>
);

/** Person — account and profile affordances. */
export const IconUser = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="10" cy="7" r="3.2" />
    <path d="M4 16.5a6 6 0 0112 0" />
  </Svg>
);

/** Shield with a check — "protected", the portal's status mark. */
export const IconShieldCheck = (p: IconProps) => (
  <Svg {...p}>
    <path d="M10 2.2l6.2 2.5v5.4c0 3.6-2.4 6.3-6.2 7.4-3.8-1.1-6.2-3.8-6.2-7.4V4.7L10 2.2z" />
    <path d="M7.4 9.9l1.9 1.9 3.5-3.7" />
  </Svg>
);

/** Clock — elapsed time, SLAs, "in progress". */
export const IconClock = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="10" cy="10" r="7" />
    <path d="M10 5.8V10l2.8 1.8" />
  </Svg>
);

/** Warning triangle — something needs the reader's attention. */
export const IconAlert = (p: IconProps) => (
  <Svg {...p}>
    <path d="M8.7 3.4L2.5 14.2a1.5 1.5 0 001.3 2.3h12.4a1.5 1.5 0 001.3-2.3L11.3 3.4a1.5 1.5 0 00-2.6 0z" />
    <path d="M10 7.8v3.4M10 14.1h.01" />
  </Svg>
);

/** Arrow pointing along the reading direction. Mirrors under RTL. */
export const IconArrow = (p: IconProps) => (
  <Svg {...p}>
    <g className={MIRROR}>
      <path d="M3.5 10h13M11.5 5l5 5-5 5" />
    </g>
  </Svg>
);

/** Users and roles — a figure with a second behind it, plus a badge. */
export const IconUsers = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="8" cy="6.8" r="2.8" />
    <path d="M2.8 16.2c0-2.7 2.3-4.4 5.2-4.4s5.2 1.7 5.2 4.4" />
    <path d="M14.2 4.9a2.6 2.6 0 010 4.9" />
  </Svg>
);

/** Settings — a gear reduced to four teeth, so it stays legible at 17px. */
export const IconSettings = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="10" cy="10" r="2.6" />
    <path d="M10 2.6v2.1M10 15.3v2.1M2.6 10h2.1M15.3 10h2.1M4.8 4.8l1.5 1.5M13.7 13.7l1.5 1.5M15.2 4.8l-1.5 1.5M6.3 13.7l-1.5 1.5" />
  </Svg>
);

/** Integrations — two plugged connectors. */
export const IconPlug = (p: IconProps) => (
  <Svg {...p}>
    <path d="M7.8 2.8v3.4M12.2 2.8v3.4" />
    <path d="M5.6 6.2h8.8v2.6a4.4 4.4 0 11-8.8 0V6.2z" />
    <path d="M10 13.4v3.8" />
  </Svg>
);

/** Audit log — a scroll with a chain link, for the per-tenant hash chain. */
export const IconAudit = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4.5 3.5h8l3 3v10a1 1 0 01-1 1h-10a1 1 0 01-1-1v-12a1 1 0 011-1z" />
    <path d="M7 7.5h4M7 10.3h6M7 13.1h4.5" />
  </Svg>
);

/** Operations — a schedule dial with a queue beside it. */
export const IconOperations = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="7.6" cy="10" r="5.1" />
    <path d="M7.6 6.9V10l2.2 1.4" />
    <path d="M15 5.6v8.8M17.5 7.4v5.2" />
  </Svg>
);

/** Report template — a document with a framed block, i.e. a layout. */
export const IconTemplate = (p: IconProps) => (
  <Svg {...p}>
    <rect x="3.5" y="3" width="13" height="14" rx="1.6" />
    <path d="M6.2 6.2h7.6M6.2 9.2h7.6v4.6H6.2z" />
  </Svg>
);

/** Provider playbook — a bound book. */
export const IconPlaybook = (p: IconProps) => (
  <Svg {...p}>
    <path d="M3.5 4.4a1.4 1.4 0 011.4-1.4H9v14H4.9a1.4 1.4 0 01-1.4-1.4V4.4z" />
    <path d="M16.5 4.4A1.4 1.4 0 0015.1 3H9v14h6.1a1.4 1.4 0 001.4-1.4V4.4z" />
  </Svg>
);

/** Notification bell. */
export const IconBell = (p: IconProps) => (
  <Svg {...p}>
    <path d="M5.6 8.4a4.4 4.4 0 018.8 0c0 3.3 1.1 4.5 1.1 4.5H4.5s1.1-1.2 1.1-4.5z" />
    <path d="M8.2 15.4a1.9 1.9 0 003.6 0" />
  </Svg>
);

/** API key. */
export const IconKey = (p: IconProps) => (
  <Svg {...p}>
    <circle cx="6.6" cy="13.4" r="3.1" />
    <path d="M8.8 11.2L16 4M13.4 6.6l2 2M15.2 4.8l2 2" />
  </Svg>
);

/** Lock — security sections, MFA, encrypted fields. */
export const IconLock = (p: IconProps) => (
  <Svg {...p}>
    <rect x="4.2" y="8.8" width="11.6" height="8.2" rx="1.6" />
    <path d="M6.9 8.8V6.6a3.1 3.1 0 016.2 0v2.2" />
  </Svg>
);

/** Mail — mailboxes, correspondence, report delivery. */
export const IconMail = (p: IconProps) => (
  <Svg {...p}>
    <rect x="2.8" y="4.6" width="14.4" height="10.8" rx="1.6" />
    <path d="M3.4 5.8l6.6 4.7 6.6-4.7" />
  </Svg>
);

/** Check — a completed step, a confirmed value. */
export const IconCheck = (p: IconProps) => (
  <Svg {...p}>
    <path d="M4 10.4l3.8 3.8L16 5.8" />
  </Svg>
);

/** Plus — add a row, invite a user, create a key. */
export const IconPlus = (p: IconProps) => (
  <Svg {...p}>
    <path d="M10 4.2v11.6M4.2 10h11.6" />
  </Svg>
);

/** Retry — a circular arrow. Not mirrored: rotation has no reading direction. */
export const IconRetry = (p: IconProps) => (
  <Svg {...p}>
    <path d="M16.4 10a6.4 6.4 0 11-2.1-4.7" />
    <path d="M16.8 3.2v3.4h-3.4" />
  </Svg>
);

/** Device — a laptop, for the active-session list. */
export const IconDevice = (p: IconProps) => (
  <Svg {...p}>
    <rect x="4.2" y="4.4" width="11.6" height="8" rx="1.3" />
    <path d="M2.5 15.6h15" />
  </Svg>
);
