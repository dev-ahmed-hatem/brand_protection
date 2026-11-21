# Brand Protection Platform — Frontend

Demonstration build of the operator console and client portal, built on the
real stack so it becomes the M1 frontend rather than a throwaway mockup.

**This is a non-functional demo.** Every domain, account, tenant, finding and
piece of page content is invented. Controls are styled and focusable but
inert. No network calls leave the process.

## Run it

```bash
npm install
npm run dev            # http://localhost:3000 → redirects to /en/console
```

For a presentation, prefer the production build — it is faster and every page
is prerendered:

```bash
npm run build && npm start
```

If you change mock data and a page 404s or shows stale content, delete
`.next` and rebuild. Next 16 persists route caches across restarts and will
otherwise serve the previous build's result.

## Demo path

A nine-minute walkthrough that hits every differentiator, in order:

| # | Screen | The point to make |
|---|---|---|
| 1 | `/en/console` | Awaiting-decision count is the first thing on screen. Collection health is on the dashboard because every failure here is silent. |
| 2 | `/en/console/review` | Everything waiting on a person, grouped by decision type. Hold timer shows time **remaining**. An expired hold says plainly that nothing happened — because under the default policy nothing does. |
| 3 | `/en/console/cases` | Click severity/state/tenant chips, click a column head to sort, change page size. All of it lives in the URL, so a filtered+sorted view is a shareable link and none of it needs JavaScript. |
| 4 | `/en/console/cases/c-0087` | **The main screen.** Walk the tabs: evidence with per-object SHA-256 and chain position → score factors with the mandatory rule called out → AI analysis where every claim is tagged observed-or-inferred and cites evidence ids → the takedown draft in provider-appropriate prose. |
| 5 | `/en/console/cases/c-0094` | **Four-eyes.** Layla drafted this one and Layla is signed in, so Approve is disabled and the reason is stated in words. Contrast with c-0087, where it is enabled. |
| 6 | `/en/console/cases/c-0081` | Homoglyph domain: Cyrillic `а`, flagged confusable, punycode shown beneath. |
| 7 | `/en/console/admin/t-alnoor` | Quota override with change history (who, from, to, why). Escalation policy — the default holds indefinitely; no timer approves anything. |
| 8 | `/en/console/admin/health` | Rate limits, capture backlog, model spend, backup and last restore test. |
| 9 | `/en/portal` | Switch personas. Same case, deliberately less of it — no agent internals, no provider correspondence, no internal comments. |
| 10 | **Rail collapse + `ع`** | Collapse the rail (bottom of the nav) — it persists across reloads with no flash. Then switch to Arabic: full RTL on the screen you are already on, because language is in the path. |

Two cases carry deliberate rough edges worth pointing at rather than hiding:
`c-0090` has `agentEnrichmentMissing` (shows graceful degradation when the
model gateway is down), and `t-saafi` has no brand-seed authorisation (shows
takedown submission being blocked at configuration time, not at submit time).

## Layout

```
src/
  app/[locale]/           every route is locale-scoped; dir comes off the path
    console/              operator console (10 screens)
    portal/               client portal (5 screens) — tenant from session, never URL
    login/
  components/
    ui/primitives.tsx     Card, Button, chips, Num, Chevron, Pagination, SortableTH…
    ui/DataTable.tsx      the one table every list uses (server component)
    chrome/nav.tsx        dark rail: collapse, drawer, quick access, skip link
    chrome/icons.tsx      hand-drawn inline icon set
    chrome/shell.tsx      console + portal shells (server)
    chrome/interactive.tsx client bits: locale toggle, tenant switcher, tabs
    domain/charts.tsx     inline-SVG charts, no charting library
    domain/evidence.tsx   evidence / score / agent / history panels
  lib/
    types.ts              domain types mirroring the System Specification
    data.ts               ← the seam. Every screen reads through this.
    tableState.ts         URL-driven sort/page/filter parsing + clamping
    format.ts             locale-aware dates/numbers + severity token maps
    mock/                 tenants, cases, ops fixtures
  i18n/                   en.json, ar.json, makeT()
  proxy.ts                / → /{locale}/console
```

## Design decisions worth knowing before you change anything

**Not stock shadcn.** The primitives in `ui/primitives.tsx` are hand-written.
Default shadcn is a large part of why AI-built apps look alike; the component
APIs are shadcn-shaped so you can adopt it later, but the look is ours.

**Direction: modern precision instrument.** Dark navigation rail, cool
neutral content, soft two-layer elevation, 10px radii, one confident accent.
An earlier pass aimed at "editorial" — warm paper ground, serif headings,
paper grain, 3px radii, inset bevels — and that combination read as a
Windows-XP dialog. If you are tempted to reintroduce any of those five
things, that is why they are gone.

**Tokens are semantic, not literal.** `--color-surface`, never
`--color-white`. There is no dark theme yet, but the token names are already
theme-shaped, so adding one means redefining ~30 values in the `@theme`
block in `app/globals.css` and changing no components.

**Depth is elevation, not shadow-on-everything.** Four surfaces: `page`
(ground) → `surface` (card) → `sunken` (fill inside a card) → `inset`
(tracks, wells). Real shadows are reserved for things that genuinely float:
menus, the drawer, the mobile trigger.

**Severity has THREE colour sets and they are not interchangeable.** Each
level has a fill (dots, spines, chart bars), a `-ring` 1px boundary drawn on
every mark, and a darker `-ink` for text (>=4.5:1 on all four surfaces). The
ring is not decoration. Separating Medium from High by enough to clear the
colourblind floor forces Medium to be a bright yellow at 1.95:1, so the
mark's legibility rests on its boundary rather than its fill. The ramp is
ordered by lightness so the sequence survives protanopia, deuteranopia and
tritanopia, and it was stepped against a palette validator — the obvious
Tailwind-style ramp fails adjacent-pair separation at ΔE 2.9 under
deuteranopia. The same fill/ink split applies to takedown pipeline states.

**Motion is compositor-only.** Only `transform` and `opacity` are animated,
120–180ms, on hover/focus/open. Those never trigger layout or paint, so they
cost effectively nothing and cannot jank a long table. There is no animation
library (0 KB added), no scroll-triggered reveal, and nothing above 200ms.
`prefers-reduced-motion` is honoured. The one exception is the rail's width
transition, which does cost layout — but it fires only on an explicit click,
never during scroll or render.

**The nav rail's collapsed state is not React state.** It is a `data-rail`
attribute on `<html>`, set before first paint by a ~90-byte inline script
(`RAIL_INIT_SCRIPT` in `chrome/nav.tsx`) and toggled directly on the DOM.
That buys three things: no hydration mismatch, no cascading render from a
`setState` inside an effect, and no width flash on load. The width and label
visibility come from CSS. Do not convert this back to `useState`.

**Tables are URL-driven.** Sorting, paging, page size and filters all live in
the query string — see `lib/tableState.ts` for the reasoning and the clamping
rules, and `ui/DataTable.tsx` for the one component every list uses.
`DataTable` is a *server* component on purpose: column `cell` functions pass
straight through because no client boundary is crossed, so a sorted, paged
table ships as static HTML with no hydration cost and no client-side sort of
a large array.

**Charts are inline SVG with no library.** Partly weight, mainly because the
report engine needs server-rendered SVG with no client JavaScript
(FR-REP-06), and these components serve both. Every mark carries its ring.

**Captured content is inert, always.** Evidence markup renders as escaped
text in a `<pre>`; it is never injected as HTML, never put in a live iframe,
and the abusive host is never a clickable link. Keep this — a demo that got
it wrong would teach the client the wrong habit.

**Icons are hand-drawn inline SVG** (`chrome/icons.tsx`), ~2 KB of markup
against 40 KB+ for a package, tree-shaken per glyph, and consistent in stroke
weight because the set is small enough to keep that way.

### Accessibility

- Skip link as the first focusable element on every screen; `<main id="main">`.
- Quick access: `/` or Ctrl/Cmd-K focuses the search field from anywhere.
- Menu toggle (mobile drawer, with Escape-to-close, scroll lock and focus
  move) and a rail collapse control, both properly labelled.
- Sortable column heads carry `aria-sort`; pagination is a labelled `<nav>`.
- Focus is never removed — a 2px accent ring, switched to the lighter accent
  inside `.on-dark` so it stays visible on the rail.
- Severity never relies on colour alone; every chip pairs a dot with a word.

### RTL is enforced by two components, not by vigilance

Read this before adding any screen.

**`<Num>` wraps every run containing digits.** In an Arabic paragraph the
bidi algorithm treats `/`, `-`, `·` and `—` as neutral and resolves them to
the paragraph's RTL direction — so `115 / 130` renders as `130 / 115`. `.num`
carries `unicode-bidi: isolate` to prevent that. Two numbers written as
separate JSX children with a literal separator between them are two runs and
**will** reorder, so put the whole expression inside one `<Num>`.

`.num` deliberately sets no `text-align`. An earlier version set
`text-align: start`, which resolved `start` against the span's own LTR
direction and pinned every stat-tile number to the left edge in Arabic while
its caption sat right. Alignment comes from the parent: table cells align
their own content, and stretched flex children take `self-start` (that is
what `<Num block>` does). Never put `.num` on a block-level element.

For plain-string props where an element is impossible — `hint`, `title`,
`aria-label` — use `lri()` from `lib/format.ts`, which wraps a string in
U+2066…U+2069. Order matters: LRI opens, PDI closes.

**`<Chevron>`** handles direction-aware arrows. The obvious Tailwind
spelling, `rtl:-scale-x-100 rtl:group-open:rotate-90`, composes to
`scaleX(-1) rotate(90deg)` and makes the open arrow point **up** in Arabic.

Not every value with digits is a numeric: a person's name is prose and
belongs in neither `<Num>` nor `.ident`, or it renders in monospace. The
case-detail key-facts strip types each row `num | ident | text` for exactly
this reason.

Numerals stay Western (123) in both locales — identifiers like IPs and hashes
can never be converted, so mixing numeral systems on one screen is worse.

Useful guards when adding screens:

```bash
# physical-direction utilities that break RTL
grep -rnoE 'className="[^"]*(ml|mr|pl|pr|text-left|text-right)-' src --include=*.tsx | grep -v 'rtl:'
# .num on a block element
grep -rnoE '<(dd|p|div|h[1-6])[^>]*className="num' src --include=*.tsx
```

## Wiring it to the real API

`lib/data.ts` is the only seam. Each function there becomes a `fetch` against
`/api/v1/` (wrapped in TanStack Query on the client) and **no screen changes**.
The filtering and sorting semantics defined in that file are the contract the
API needs to satisfy.

Two notes carried in the code:

- `tenantId` arguments narrow a view. They are **not** the security control —
  isolation is PostgreSQL row-level security, server-side (FR-TEN-03).
- `portalCase()` strips internal comments, agent runs and provider
  correspondence centrally, so no portal screen can leak by forgetting to.

`lib/format.ts` pins `NOW` to a fixed timestamp so relative ages ("2h ago")
stay stable during a presentation. Swap it for `Date.now()` when the API lands.

## Deviations from the Tech Stack ADR

- **Next 16.4 / React 19.3 / Tailwind 4.3**, not Next 15 — current versions as
  of scaffolding. No behavioural impact on the ADR's reasoning; worth a
  one-line ADR amendment.
- **`middleware.ts` is `proxy.ts`** — Next 16 renamed the convention.
- **Table routes are blocking** (`export const instant = false`): cases,
  findings, takedowns, reports, system health, scoring, portal cases, portal
  assets. Under Cache Components a URL-driven table cannot be prerendered,
  and the table is the whole page so there is nothing useful to stream ahead
  of it. Every other route prerenders.
- **No TanStack Query yet** — nothing fetches. Add it with the real API.

## Re-branding

Replace `src/lib/mock/tenants.ts` and nothing else. Operator name, mailboxes,
users and all four tenants live there. Tenant marks are two-letter blocks
standing in for logo files; swap `TenantMark` for an `<img>` when you have real
assets.
