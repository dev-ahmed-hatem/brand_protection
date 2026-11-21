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
    <path d="M13 7.5L10.5 10l2.5 2.5" className="rtl:-scale-x-100" />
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
