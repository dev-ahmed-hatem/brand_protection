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
| 3 | `/en/console/cases` | Click severity and state chips — filters live in the URL, so a filtered view is linkable and needs no JavaScript. |
| 4 | `/en/console/cases/c-0087` | **The main screen.** Walk the tabs: evidence with per-object SHA-256 and chain position → score factors with the mandatory rule called out → AI analysis where every claim is tagged observed-or-inferred and cites evidence ids → the takedown draft in provider-appropriate prose. |
| 5 | `/en/console/cases/c-0094` | **Four-eyes.** Layla drafted this one and Layla is signed in, so Approve is disabled and the reason is stated in words. Contrast with c-0087, where it is enabled. |
| 6 | `/en/console/cases/c-0081` | Homoglyph domain: Cyrillic `а`, flagged confusable, punycode shown beneath. |
| 7 | `/en/console/admin/t-alnoor` | Quota override with change history (who, from, to, why). Escalation policy — the default holds indefinitely; no timer approves anything. |
| 8 | `/en/console/admin/health` | Rate limits, capture backlog, model spend, backup and last restore test. |
| 9 | `/en/portal` | Switch personas. Same case, deliberately less of it — no agent internals, no provider correspondence, no internal comments. |
| 10 | **`ع` in the header** | Full Arabic and RTL on the screen you are already looking at. Language is in the path, so the toggle keeps your place. |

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
    ui/primitives.tsx     Card, Table, SeverityChip, Meter, Note, Identifier, Hash…
    chrome/shell.tsx      console + portal shells (server)
    chrome/interactive.tsx client bits: nav, locale toggle, tenant switcher, tabs
    domain/charts.tsx     inline-SVG charts, no charting library
    domain/evidence.tsx   evidence / score / agent / history panels
  lib/
    types.ts              domain types mirroring the System Specification
    data.ts               ← the seam. Every screen reads through this.
    format.ts             locale-aware dates/numbers + severity token maps
    mock/                 tenants, cases, ops fixtures
  i18n/                   en.json, ar.json, makeT()
  proxy.ts                / → /{locale}/console
```

## Design decisions worth knowing before you change anything

**Not stock shadcn.** The primitives in `ui/primitives.tsx` are hand-written.
Default shadcn is a large part of why AI-built apps look alike; the component
APIs are shadcn-shaped so you can adopt it later, but the look is ours.
Direction is editorial: warm paper ground, serif display face, hairline rules
instead of boxes, one accent, essentially no shadows.

**Severity has two colour sets, and they are not interchangeable.** Each level
has a `-mark` fill (charts, swatches, spines; ≥3:1 on paper) and a darker
`-ink` text colour (≥4.5:1). The amber that works as a 3.06:1 chart fill is
unreadable as 12px text. The ramp is ordered by lightness so severity order
survives protanopia, deuteranopia and tritanopia, and it was stepped against a
palette validator — the first attempt had High and Medium at ΔE 0.6 under
deuteranopia, i.e. identical. Severity is never carried by colour alone: every
chip pairs the swatch with the word and every chart segment is directly
labelled. See the severity block in `app/globals.css`.

**Captured content is inert, always.** Evidence markup renders as escaped text
in a `<pre>`; it is never injected as HTML, never put in a live iframe, and
the abusive host is never a clickable link. If you add an evidence view, keep
this — a demo that got it wrong would teach the client the wrong habit.

**Charts are inline SVG with no library.** Partly weight, mainly because the
report engine needs server-rendered SVG with no client JavaScript
(FR-REP-06), and these components can serve both.

**Plots stay LTR under RTL.** A numeric and time axis reads left-to-right in
Arabic data presentation too; mirroring would invert the trend. Only the
labels around the plot follow document direction.

**All spacing is logical** (`ms`/`me`/`ps`/`pe`/`start`/`end`), so RTL needs no
per-component work. A scan for physical-direction utilities is a useful guard
if you add screens.

**Milestone tags are deliberate.** `MilestoneTag` marks each case M1/M2/M3 so
a demo never implies an M3 capability ships with the December MVP.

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
- **`/console/cases` is a blocking route** (`export const instant = false`).
  Under Cache Components, URL-driven filters cannot be prerendered, and the
  filtered table is the whole page so there is nothing useful to stream ahead
  of it. Every other route prerenders.
- **No TanStack Query yet** — nothing fetches. Add it with the real API.

## Re-branding

Replace `src/lib/mock/tenants.ts` and nothing else. Operator name, mailboxes,
users and all four tenants live there. Tenant marks are two-letter blocks
standing in for logo files; swap `TenantMark` for an `<img>` when you have real
assets.
