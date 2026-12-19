# حِصنك / Hisnak — Brand Protection Platform Frontend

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

### If the conversation turns to governance, integration or onboarding

Four more screens, each answering a question a buyer's security or
procurement function tends to ask rather than one an analyst asks:

| Screen | The question it answers |
|---|---|
| `/en/console/audit` | "Can you prove nobody edited this?" Append-only, hash-chained per tenant, with the last verification run and its mismatch count at the top. A person, an agent and the system are three visibly different actors, and an action taken on a timer is recorded differently from one a human decided. |
| `/en/console/integrations` | "What happens when a source goes down?" Each connector states *what depends on it* in operational terms beside its status. Passive DNS is deliberately unavailable, and `not_configured` is a fourth state so an M3 connector nobody has set up does not read as an outage. |
| `/en/console/admin/users` | "Who can approve a takedown?" The permission matrix, with the analyst's refusal on *Approve* drawn as an explicit × rather than a blank — four-eyes is enforced in the state machine, not in this interface. |
| `/en/console/admin/new` | "How long does onboarding take, and does it need your developers?" Every item in FR-TEN-01 as a control on one page. One long form rather than a wizard, because onboarding information does not arrive in step order. |

Rough edges left in on purpose, worth pointing at rather than hiding:

- `c-0090` has `agentEnrichmentMissing` — graceful degradation when the model
  gateway is down.
- `t-saafi` has no brand-seed authorisation — takedown submission blocked at
  configuration time, not at submit time.
- The Al-Masar webhook endpoint is `failing` with seven consecutive failures,
  and `/en/console/integrations/webhooks` shows the retry-with-backoff trail
  rather than silently losing the events.
- The offshore registrar playbook submits 31 and removes 9 in ninety days.
  `/en/console/admin/playbooks` marks the removal rate, which is the argument
  for changing an escalation path rather than sending more submissions.
- Saafi's monthly report has no recipients configured at all, shown as an
  empty state on `/en/console/admin/templates` rather than defaulted to the
  primary contact — a silent default is how a report reaches the wrong inbox.

## Layout

```
src/
  app/[locale]/           every route is locale-scoped; dir comes off the path
    console/              operator console (19 screens)
      review/ cases/ findings/          the queue-driven day
      takedowns/ reports/               delivery
      admin/                            tenants, users, templates, playbooks,
                                        scoring, health, onboarding wizard
      operations/ integrations/ audit/  cross-tenant platform screens
      profile/ settings/ notifications/ account and platform configuration
    portal/               client portal (8 screens) — tenant from session, never URL
    login/ login/mfa/ login/mfa/enroll/
    forgot-password/ reset-password/ session-expired/
  components/
    ui/primitives.tsx     Card, Button, chips, Num, Chevron, Pagination,
                          SortableTH, StatusPill, SettingRow, Tag, CodeBlock…
    ui/DataTable.tsx      the one table every list uses (server component)
    chrome/nav.tsx        dark rail: collapse, quick access, skip link
    chrome/drawer.tsx     the one mobile drawer, shared by both shells
    chrome/authShell.tsx  the one shell behind all five unauthenticated screens
    chrome/icons.tsx      hand-drawn inline icon set
    chrome/shell.tsx      console + portal shells (server)
    chrome/interactive.tsx client bits: locale toggle, tenant switcher, tabs,
                           nav links, account menu, notification bell
    domain/charts.tsx     inline-SVG charts, no charting library
    domain/evidence.tsx   evidence / score / agent / history panels
  lib/
    types.ts              domain types mirroring the System Specification
    data.ts               ← the seam. Every screen reads through this.
    tableState.ts         URL-driven sort/page/filter parsing + clamping
    format.ts             locale-aware dates/numbers + severity token maps
    mock/                 tenants, cases, ops, people, platform, audit fixtures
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
things, that is why they are gone. 4px (`rounded-xs`) is the floor for
anything with a border or a fill; the only shapes below it are four
severity swatches at 8px and smaller, where a radius is a mark rather
than chrome.

**Nine type sizes exist and nothing between them.** The steps are named for
roles — `text-micro`, `text-meta`, `text-body`, `text-ui`, `text-title`,
`text-subhead`, `text-head`, `text-display`, `text-hero` — and defined as
`--text-*` in `globals.css`. Before the scale there were twenty sizes across
twenty-three files, including four pairs half a pixel apart (11/11.5,
12/12.5, 14/14.5, 21/22): invisible side by side, but enough that the same
role rendered differently from one screen to the next, which is what reads
as assembled rather than designed. The ratios are deliberately tight — a
dense console needs four usable text sizes within 3px of each other, so this
is not a 1.25 modular scale, and the jumps widen only above `title` where
display type carries the hierarchy. Reach for the role; if no role fits, the
screen needs different structure, not a twentieth size. `.label` reads its
size from `--text-meta` for the same reason.

The four small steps are bumped ~7% under `html[dir="rtl"]` and the display
steps are not: Arabic at 11.5px has no ascenders to carry the eye and needs
the pixel, while Arabic headings are already optically larger at a given px
and grow into wrapped page titles. One block in `globals.css`, not per call
site.

**Tokens are semantic, not literal.** `--color-surface`, never
`--color-white`. There is no dark theme yet, but the token names are already
theme-shaped, so adding one means redefining ~30 values in the `@theme`
block in `app/globals.css` and changing no components.

**Depth is elevation, not shadow-on-everything.** Four surfaces: `page`
(ground) → `surface` (card) → `sunken` (fill inside a card) → `inset`
(tracks, wells). Real shadows are reserved for things that genuinely float:
menus and the drawer.

**Severity has THREE colour sets and they are not interchangeable.** Each
level has a fill (dots, spines, chart bars), a `-ring` 1px boundary drawn on
every mark, and a darker `-ink` for text (>=4.5:1 on all four surfaces). The
ring is not decoration. Separating Medium from High by enough to clear the
colourblind floor forces Medium to be a bright yellow at 1.95:1, so the
mark's legibility rests on its boundary rather than its fill. The ramp is
ordered by lightness so the sequence survives protanopia, deuteranopia and
tritanopia, and it was stepped against a palette validator — the obvious
Tailwind-style ramp fails adjacent-pair separation at ΔE 2.9 under
deuteranopia. The same fill/ink split applies to takedown pipeline states, which live in
`globals.css` as tokens too — they reuse the status fills wherever the
meaning already matches (amber waits on a person, green is done, red is
refused) and add exactly two of their own, `--color-stage-draft` and
`--color-stage-sent`, for the two in-flight queues.

**Motion is compositor-only.** Only `transform` and `opacity` are animated,
120–180ms, on hover/focus/open. Those never trigger layout or paint, so they
cost effectively nothing and cannot jank a long table. There is no animation
library (0 KB added), no scroll-triggered reveal, and nothing above 200ms.
`prefers-reduced-motion` is honoured. The one exception is the rail's width
transition, which does cost layout — but it fires only on an explicit click,
never during scroll or render.

**The rail's active item is the LONGEST match, not every prefix.** `isActive`
in `chrome/nav.tsx` compares the path against every entry in the rail and
marks only the most specific one; the section root (`…/console`, `…/portal`)
matches exactly and never by prefix. The obvious `pathname.startsWith(href)`
was wrong in two directions at once — on `/console/admin/scoring` it lit
*both* "Scoring rules" and "Tenants", and on any sub-page it also lit
"Dashboard", so three items carried `aria-current="page"` at the same time.
Adding `/admin/users`, `/admin/templates` and `/admin/playbooks` would have
made that four. If you add a nav entry nested under another, this is already
handled; if you replace it with a startsWith, it is not.

**`.sr-only` inside a horizontally scrolling table needs a positioned
ancestor.** It is `position: absolute`, so with no positioned ancestor its
containing block is the initial one: the spans keep their static x inside a
1120px-wide table, escape the `.scroll-x` container that should clip them, and
stretch the *document's* scroll width to 1083px on a 390px screen. The table
scrolled correctly and the page scrolled sideways behind it — the one thing
the responsive rules forbid. The permission-matrix cells in
`console/admin/users` carry `relative` for exactly this reason. The same trap
applies to any visually-hidden text you add inside a wide table.

**A `<pre>` in a flex or grid child needs `min-w-0`.** Its intrinsic width is
its longest line, and a flex child defaults to `min-width: auto`, so the track
refuses to shrink below it and `max-w-full` on the `<pre>` resolves against a
parent that has already grown. `CodeBlock` sets `min-w-0` on its own wrapper;
the container you drop it into may need it too.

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
- The mobile drawer traps Tab, closes on Escape and on a route change,
  locks body scroll and moves focus into the panel; the hamburger that
  opens it is labelled and carries `aria-expanded`.
- The rail's collapse control renders both labels and lets CSS show one,
  which is also what gives it the right accessible name in each state —
  `display: none` content is excluded from the name computation.
- Touch targets clear 40px under a coarse pointer (`.tap`), and form text
  is 16px there so mobile Safari does not zoom the page on focus and leave
  it zoomed.
- Sortable column heads carry `aria-sort`; pagination is a labelled `<nav>`.
- Focus is never removed — a 2px accent ring, switched to the lighter accent
  inside `.on-dark` so it stays visible on the rail.
- Severity never relies on colour alone; every chip pairs a dot with a word.
- Anything that navigates is an anchor (`<LinkButton>`), never a `<button>`
  nested inside one.

### Responsive

The page never scrolls sideways. Tables do, each inside its own `.scroll-x`
container, which carries a pure-CSS scroll shadow so a column cut off at the
edge is visible rather than something you discover by swiping.

Below `lg` the console's rail becomes the shared drawer, opened from the top
bar; the portal does the same below `md`, where its four nav pills stop
fitting. The trend chart ships two geometries rather than one scaled SVG —
a 760-unit viewBox squeezed into 330px renders its axis labels at about four
pixels. CSS picks one, so the chart still works with no client JavaScript.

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

**`<DateText>` wraps every localized date**, and `<Num>` must not. In
Arabic a formatted date carries a month *name*, so `.num`'s `direction: ltr`
lays the parts out left to right and `21 نوفمبر 2026` renders as 21 · 2026 ·
نوفمبر — the year wedged between the day and the month. `.date` keeps the
tabular figures and the isolation (so a neighbouring `·` or `—` cannot leak
in) and drops the direction override, letting the run order itself from the
paragraph. `<Num>` stays correct for figures, ratios and times, which carry
no month in any locale. A date *range* goes inside one `<DateText>`, not one
per date — same rule as `115 / 130`.

For string props, `fsi()` rather than `lri()`: first-strong isolate fences
the run off but takes its direction from the run's own first strong
character, which is what a date needs and what `lri()` gets wrong.

**`<Chevron>`** handles direction-aware arrows. The obvious Tailwind
spelling, `rtl:-scale-x-100 rtl:group-open:rotate-90`, composes to
`scaleX(-1) rotate(90deg)` and makes the open arrow point **up** in Arabic.

Not every value with digits is a numeric: a person's name is prose and
belongs in neither `<Num>` nor `.ident`, or it renders in monospace. The
case-detail key-facts strip types each row `num | ident | text` for exactly
this reason.

Numerals stay Western (123) in both locales — identifiers like IPs and hashes
can never be converted, so mixing numeral systems on one screen is worse.

**`<StatTile>` takes `kind="date"`.** The tile owns its own figure wrapper, so
a localized date passed as `value` would otherwise be wrapped in `<Num>` and
hit exactly the reordering `<DateText>` exists to prevent — in Arabic the
month *name* sends the year into the middle. Counts, ratios, money,
percentages and times stay on the default `num`; a formatted date needs
`kind="date"`. The audit screen's "last verification" tile is the one place
that uses it.

Useful guards when adding screens:

```bash
# physical-direction utilities that break RTL
grep -rnoE 'className="[^"]*(ml|mr|pl|pr|text-left|text-right)-' src --include=*.tsx | grep -v 'rtl:'
# .num on a block element
grep -rnoE '<(dd|p|div|h[1-6])[^>]*className="num' src --include=*.tsx
# a localized date forced LTR — must be <DateText>, never <Num>
grep -rnE '<Num[^>]*>\s*\{fmtDate|className="num[^"]*">\{fmtDate' src --include=*.tsx
# letter-spacing with no RTL reset — it pulls connected Arabic apart.
# (`uppercase` alone is inert: Arabic has no case. Match to the closing
#  quote, or -o truncates the line before the rtl: reset can be seen.)
grep -rnoE 'className="[^"]*tracking-[^"]*"' src --include=*.tsx | grep -v 'rtl:tracking'
```

And one that is worth running in the browser rather than with grep, because
it catches the sideways-scroll failures above that no pattern will find —
paste it into the console on any screen, in both locales:

```js
// every route, rendered at phone width, must not scroll the PAGE sideways
const W = 390, f = document.createElement("iframe");
f.style.cssText = `position:fixed;left:-9999px;width:${W}px;height:900px;border:0`;
document.body.appendChild(f);
for (const r of ["/en/console/audit", "/ar/console/admin/users" /* … */]) {
  await new Promise((res) => { f.onload = res; f.src = r; });
  await new Promise((res) => setTimeout(res, 150));
  const sw = f.contentDocument.documentElement.scrollWidth;
  if (sw > W + 1) console.warn(r, sw);   // documentElement, not body:
}                                        // body misses escaped absolutes
f.remove();
```

## Wiring it to the real API

**Already done for every read.** `lib/data.ts` is the single seam and is
100% API-backed against `/api/v1/`. There are no mock modules — `src/lib/mock/`
no longer exists. Screens are server components that await `data.ts`; nothing
fetches on the client.

Two properties carried in the code:

- `tenantId` arguments narrow a view. They are **not** the security control —
  isolation is PostgreSQL row-level security, server-side (FR-TEN-03).
- `portalCase()` strips internal comments, agent runs and provider
  correspondence centrally, so no portal screen can leak by forgetting to.

**Writes are a slice at a time.** See **`docs/Wiring_Status.md`** for what is
connected, what is not, the conventions a new action has to follow, and the
things that are read-only on purpose. Run `python docs/wiring_audit.py` from
the repo root to regenerate the endpoint-by-endpoint picture.

`lib/format.ts` pins `NOW` to a fixed timestamp so relative ages ("2h ago")
stay stable during a presentation. Swap it for `Date.now()` before a real
deployment.

## Deviations from the Tech Stack ADR

- **Next 16.4 / React 19.3 / Tailwind 4.3**, not Next 15 — current versions as
  of scaffolding. No behavioural impact on the ADR's reasoning; worth a
  one-line ADR amendment.
- **`middleware.ts` is `proxy.ts`** — Next 16 renamed the convention.
- **Routes that read the query string are blocking** (`export const instant =
  false`): cases, findings, takedowns, reports, system health, scoring, audit,
  users, integrations, notifications, portal cases, portal assets, and the two
  auth screens that branch on a parameter (`forgot-password?sent`,
  `session-expired?reason`). Under Cache Components a URL-driven view cannot be
  prerendered, and on the table screens the table *is* the page so there is
  nothing useful to stream ahead of it. Every other route prerenders — do not
  add the flag to a route that takes no `searchParams`, where it is a no-op
  that implies the page is dynamic when it is not.
- **No TanStack Query** — every read is a server component awaiting
  `lib/data.ts`, and every write is a server action, so nothing fetches on
  the client. Add it only if a screen needs client-side revalidation.

## Re-branding

The product is **حِصنك** — "your fortress" — **Hisnak** in Latin.

### Two Arabic forms, and they are not interchangeable

The kasra under the ح is U+0650 ARABIC KASRA, a real codepoint sitting between
the ح and the ص. So `حِصنك` and `حصنك` are different strings to every
comparison, index, slug and filename in the system, and nobody types a kasra
into a search box.

| Use | Form | Where it lives |
| --- | --- | --- |
| Wordmark, headings, `<title>`, report cover | `حِصنك` | `OPERATOR.nameAr` |
| Comparison, search, slugs, any key or value | `حصنك` | `OPERATOR.nameArPlain` |
| Inside a running Arabic sentence | `منصة حِصنك` | `settings.BRAND["name_ar_phrase"]` |
| Latin, domains, email, code | `Hisnak` | `OPERATOR.name` |

The sentence form earns its own entry: bare, the name reads as the noun it
literally is, so *أكمل تسجيلك في حِصنك* parses as "complete your
registration in your fortress". Prefixed with منصة it reads as a proper noun.

### Three places hold the name

1. `src/lib/brand.ts` — what the chrome renders.
2. `src/i18n/{en,ar}.json` under `app.name` — the document `<title>`, and
   nothing else.
3. `settings.BRAND` in `backend/config/settings/base.py` — every email
   subject, takedown letter, report cover, admin page and the
   authenticator-app issuer. `MFA_ISSUER` defaults from it and stays ASCII:
   it is embedded in the `otpauth://` URI, where Arabic and a combining mark
   render unpredictably.

Tenants, people and mailboxes still come from the API, seeded by
`backend/apps/common/management/commands/seed_demo.py` — edit that and re-run
`manage.py seed_demo`. Tenant marks are two-letter blocks standing in for logo
files; swap `TenantMark` for an `<img>` when you have real assets.

### The mark and the wordmark are outlines, not text

`src/components/chrome/wordmark.tsx` holds the ح monogram and the حِصنك
wordmark as SVG paths, with the kasra on its own path so `.kasra` can tint it
(`--color-accent`, or `--color-nav-accent` under `.on-dark`).
`backend/apps/reporting/brand.py` holds a second copy for the report cover.

Two reasons they are outlines. A harakat mark is positioned by the font's GPOS
anchor, so it only lands correctly where that exact font is present — the
console has IBM Plex Sans Arabic, but a report renders through headless
Chromium against whatever the host has installed. And every slot the wordmark
sits in is a `leading-none` box: a line box one em tall has nothing below the
baseline, so live text would have the kasra clipped. The viewBox carries all
241 units of mark descent and brings its own room.

To regenerate both copies after a name change, shape the new string and
extract its outlines — no runtime dependency, a one-off script:

```bash
uv run --no-project --with fonttools --with uharfbuzz python - <<'EOF'
# 1. shape the vocalized string RTL with HarfBuzz against
#    IBMPlexSansArabic-SemiBold.ttf, so the kasra lands on the font's own
#    GPOS mark anchor rather than wherever it looks about right
# 2. draw each glyph through fontTools SVGPathPen under Transform(1,0,0,-1)
#    to flip font space (y up) into SVG space (y down)
# 3. keep the uni0650 glyph in its own path; take the viewBox from the tight
#    bounds of everything, mark included
EOF
```

Then paste the paths into both files and re-check the Arabic rail, the auth
lockup and a generated Arabic report. The two copies are one artefact with two
homes; they are regenerated together or not at all.
