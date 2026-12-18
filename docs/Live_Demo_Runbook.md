# Live Demo Runbook

| Field | Value |
|---|---|
| **Version** | 1.0 |
| **Date** | 18 December 2026 |
| **Purpose** | Walk the platform as a real anonymous client, against a real brand, with every result on screen produced by a real registry, a real browser and a real mailbox. Written to be worked through at the keyboard, in order, with nothing else open. |
| **Scope** | Local machine, `config.settings.dev`, live adapters. The journey from an anonymous visitor to a case with real evidence. |
| **Companion documents** | `Test_Runbook.md` for acceptance by hand · `Platform_Guide.md` for what each screen is · `Wiring_Status.md` for what is connected · `Open_Questions_and_Risks.md` for what is deliberately absent |

---

## 0. Read this first

### 0.1 What this runbook is for

`Test_Runbook.md` proves the platform is **correct**. This one proves it is
**real** — which is a different claim and needs different conditions. Everything
below runs against live registries and a live browser, so results are not
reproducible, not deterministic, and not assertable. That is the point: a
stakeholder is not asking whether the state machine is sound, they are asking
whether the thing finds anything.

### 0.2 The two things that will waste your morning

**You are not anonymous by default.** `DEV_AUTH_BYPASS` is on in
`config/settings/dev.py`, which installs `DevAutoSignInMiddleware` and answers
every unauthenticated request as a seeded operator. The landing page, the
sign-in screen and `/register` are all unreachable as a stranger, because you
are never a stranger. `frontend/.env.local` carries the matching
`NEXT_PUBLIC_DEV_AUTH_BYPASS`. **Both** have to be off, and **both** servers have
to restart — `runserver` does not reload on a settings change, and `next dev`
inlines `NEXT_PUBLIC_*` at build time.

**A stale dev server serves old code without saying so.** If something fails in a
way that makes no sense — a field plainly in the source missing from a response,
a route that exists returning 404 — restart both servers before investigating
anything else.

### 0.3 What is real here, and what is still synthetic

Say this out loud before a demonstration rather than being asked.

| Real | How you can tell |
|---|---|
| Lookalike domain discovery | 342 permutations per asset, generated locally, then asked of the registry one at a time |
| Registrar, registration date, nameservers, expiry | RDAP, from the registry's own endpoint via IANA bootstrap |
| IP, ASN, country | Live DNS, then Team Cymru over DNS |
| TLS certificate and issuer | A real handshake on 443 |
| Subdomain discovery | crt.sh, live, no credential |
| Screenshots, DOM, headers, HAR, perceptual hash | A real headless Chromium |
| The verification, invitation and report email | Real SMTP, arriving in a real inbox |
| SPF, DKIM and DMARC status | Real DNS lookups on the sending domain |
| App Store listings impersonating the brand | Apple's iTunes Search API — real bundle ids, sellers and rating counts, and **no credential at all** |
| YouTube channels impersonating the brand | YouTube Data API v3 — real channel search, with subscriber counts and creation dates. Needs a free key |
| Instagram, Facebook, TikTok, LinkedIn, Google Play profile URLs | An official web-search API scoped with `site:` — real URLs of real accounts. Needs a key; free tiers are small |

| Still synthetic or absent | Why |
|---|---|
| **AI triage and the analyst narrative** | `LLM_PROVIDER` is still the mock. Every invocation records `synthetic: true` and the screen says so. Set `LLM_BASE_URL`/`LLM_API_KEY`/`LLM_MODEL` to change it. |
| **Newly-registered-domain feed** | There is no free NRD firehose. ICANN CZDS access is open action #14. `NRD_SOURCE_DIR` unset reports *not configured*, not an empty day. |
| **Certificate-transparency log feed** | Code is complete; `CT_LOG_URL` has no sensible default because Argon and Xenon shard by expiry year. Per-apex discovery via crt.sh works without it. |
| **WHOIS fallback** | Unbuilt. Where IANA publishes no RDAP service — `.sa` and `.com.sa` among them — registration is inferred from nameserver delegation, so those findings carry nameservers but **no registrar and no registration date**. |
| **Passive DNS, URLScan, PhishTank, OpenPhish, Safe Browsing** | Not written. |
| **Visual similarity beyond pHash** | CLIP and vision are columns with no producer. `favicon_matches_reference` is hardcoded `False`. The pHash distance threshold was calibrated against mock screenshots. |
| **Capture container isolation** | FR-CAP-01 asks for a non-root, egress-restricted container. There is none yet; the in-process mitigations are a throwaway context per capture, dialogs auto-dismissed and downloads refused. |
| **Second factor** | Off in dev. The whole TOTP path is built and tested and returns the moment `MFA_ENABLED` is true. |
| **Social coverage is partial — by construction** | Built, and genuinely real on two platforms with no credential at all. The rest is the platforms' doing rather than ours: see §5A. The login screen's "Marketplaces · Social · App stores · Ads" line still over-claims — ads are not collected at all and marketplaces have no takedown path. |

### 0.4 Identities

| Who | Address | Role | Surface |
|---|---|---|---|
| Operator | `hossam.brandprotection+ops@gmail.com` | `super_admin` | console |
| Client | whatever you register with | `client_admin` | portal |

The operator was created with `manage.py createsuperuser`; its password is
whatever you set then. Use **two browser profiles**, not two tabs — the session
cookie is per-origin and signing in as the client signs the operator out.

---

## 1. Setup

### 1.1 Configuration

`backend/.env` is already written. Confirm these four lines and **fill in the
password**:

```
DEV_AUTH_BYPASS=0
FEED_PROVIDER=adapters.feeds.live.LiveFeedProvider
CAPTURE_PROVIDER=adapters.capture.live.LiveCaptureProvider
MAIL_TRANSPORT=adapters.mail.live.SmtpImapMailTransport
SMTP_PASSWORD=          ← a Gmail app password, not the account password
IMAP_PASSWORD=          ← the same one
```

A Gmail app password needs 2-step verification on the account first:
Google Account → Security → 2-Step Verification → App passwords. The ordinary
account password is rejected by SMTP and the failure reads as a credential
error, not a configuration one.

`frontend/.env.local` needs `NEXT_PUBLIC_DEV_AUTH_BYPASS=0`. Already set.

See `backend/.env.example` for every other variable and what it does.

### 1.2 Bring it up

```bash
# Backend
cd backend
.venv/Scripts/python.exe manage.py migrate
.venv/Scripts/python.exe manage.py createcachetable     # once; DEV_SHARED_CACHE needs it
.venv/Scripts/python.exe manage.py seed_platform        # idempotent
.venv/Scripts/python.exe manage.py runserver            # :8000

# Frontend — a second terminal
cd frontend
npm run dev                                             # :3000
```

**`seed_platform`, not `seed_demo`.** `seed_platform` installs only what is
contractual: the three package tiers, the scoring rules, the connector registry,
the prompt templates and the four mailboxes. `seed_demo` invents four tenants,
six takedown playbooks carrying removal rates that were never measured, and a
brand reference perceptual hash with no image behind it. For a demonstration
that claims to be real, the second one is the thing you are trying not to show.

### 1.3 Confirm the adapters before anything else

```bash
.venv/Scripts/python.exe manage.py scan_now
```

With no `--tenant` this lists the tenants and refuses. What you are reading is
the two lines above the list:

```
  feeds   live-feeds
  capture playwright-chromium
```

`mock-feeds` or `mock-capture` here means the `.env` was not picked up — almost
always a server that was not restarted. Pass `--require-live` to any scan to
turn that warning into a refusal.

### 1.4 Back up before the destructive step

```bash
cp backend/dev.sqlite3 backend/dev.sqlite3.bak
```

Already done once. Restoring is faster than rebuilding.

---

## 2. Clear the fabricated demonstration

**Decide this before you show anybody.** The database currently holds 483
findings and 268 cases, **every one of them from `mock-feeds`** — and the mock
fabricates look-alikes of real Saudi brands from a hard-coded list
(`adapters/feeds/mock.py:183`): `stcpay-login.site`, `secure-aramco.shop`,
`alrajhi…`. They belong to the four `seed_demo` tenants.

This matters asymmetrically:

- **The client portal is safe either way.** Findings are tenant-scoped, so a
  newly registered tenant sees only its own, and the fabricated ones never
  appear there.
- **The operator console is not.** It spans tenants by design, so the dashboard,
  the case list and the review queue will show 268 invented cases next to your
  real ones — including invented cases about the very brand you are about to
  demonstrate.

Three ways to deal with it, in order of preference:

**(a) Remove the fabricated tenants.** Cleanest. Cascades their cases, findings,
evidence, assets and portal users.

```bash
.venv/Scripts/python.exe manage.py shell -c "
from apps.common.context import system_context
from apps.tenancy.models import Tenant
with system_context('purge demo data'):
    names = ['Al-Noor', 'Tahweel', 'Al-Masar', 'Saafi']
    for t in Tenant.objects.filter(short_name__in=names):
        print('deleting', t.short_name); t.delete()
"
```

Note what this leaves behind on purpose: the six takedown playbooks. They are
needed — `select_playbook` finds none without them and no takedown can be
drafted — but their 90-day outcome figures (*64 submitted, 51 removed, 41 hours
median*) were invented. Either zero those figures or never put that screen on a
projector.

**(b) Filter per screen.** The console case list filters by tenant and the
filter survives a reload in the URL. Workable, but one wrong click mid-demo
undoes it. The console's own tenant switcher does **not** help — it sets local
state that no page reads.

**(c) Start from an empty database.** Most honest, slowest: delete
`dev.sqlite3`, then `migrate`, `createcachetable`, `seed_platform`,
`createsuperuser`, and author one takedown playbook by hand in
`/en/console/admin/playbooks`.

---

## 3. The client journey

Run it in order. Each step depends on the one before.

| # | Step | What to do | What should happen |
|---|---|---|---|
| **1** | Arrive | Open `http://localhost:3000/` in a clean profile | Redirect to `/en/` — the landing page, signed out, offering both Sign in and Create an account. If you land in the console, the bypass is still on. |
| **2** | Register | `/en/register`. Fields in order: organisation, primary domain, sector, name, email, password twice | Lands on `/en/verify-email?sent=…`, naming the address |
| **3** | Check nothing was created | — | **No `User`, no `Tenant` — only a `Registration`.** An unverified claim must not occupy an address, or nobody could ever register an address somebody else typed by mistake. |
| **4** | Read the email | Your inbox | One message with an **absolute** link: `http://localhost:3000/en/verify-email?token=…`. Not a bare path. |
| **5** | Verify | Open the link, press Confirm | Provisioned, signed in, landed on `/en/portal/onboarding` |
| **6** | Check the shape | — | `client_admin`, scope `tenant`, tenant on the **basic** tier, lifecycle **onboarding**, one active `TenantKey`, and the registered domain already monitored and normalised |
| **7** | Finish setting up | The checklist | Step 1 (a domain) already **Done**; step 2 (authority) **To do**; step 3 is information. The navigation carries a "Finish setting up" entry with a count badge, and it disappears when complete. |
| **8** | Add the brand term | Step 1 → add `stcpay` as a brand term | This is the asset that matters. A **domain** asset permutes within its own suffix, so `stcpay.com.sa` yields `.com.sa` candidates; a **brand term** permutes across all 23 TLDs, which is where the registered look-alikes actually live. |
| **9** | Operator: lift the ceiling | Second profile → `/en/console/admin/{tenant}` | Basic is 5 domains and a daily cadence. Move the tier and the lifecycle `onboarding → active`. Scanning works in `onboarding` too — the lifecycle gate starts at `suspended` (FR-TEN-05) — so this is about limits, not about whether anything runs. |

### 3.1 Registering more than once

Every refusal on this path answers `{"ok": true}` and tells you nothing, because
a sign-up form that says "that address is taken" is an account-enumeration
oracle and on this platform the accounts are the client list. So on a second
attempt you will get a cheerful screen and no email. The caps:

| Cap | Limit |
|---|---|
| Registrations per email address | 3 per 24 hours |
| Registrations per network address | 10 per 24 hours |
| Verification sends per registration | 3, and only the newest link works |

Use a `+tag` on the address for each attempt — `you+try2@gmail.com` is a
different address to the throttle and the same inbox to you. To clear them
instead:

```bash
.venv/Scripts/python.exe manage.py shell -c "
from apps.accounts.models import Registration
print(Registration.objects.filter(verified_at__isnull=True).delete())
"
```

### 3.2 If the email never arrives

`send_verification` returning `False` is invisible to the caller: the
`Registration` row exists, the screen says "check your email", and nothing was
sent. Two causes, in order of likelihood:

1. **No active mailbox with purpose `general`.** `seed_platform` creates one.
   Confirm with the shell snippet in §5.2.
2. **SMTP refused the credential.** Check the `runserver` log — the live
   transport logs the failure. An empty `SMTP_PASSWORD` or an account password
   where an app password is required both land here.

---

## 4. Real detection

### 4.1 Run a pass

```bash
.venv/Scripts/python.exe manage.py scan_now --tenant <short-name> --cap 400 --require-live
```

`--require-live` refuses rather than warns if a mock is in force. `--asset` limits
the pass to one asset and is repeatable. With no `--tenant` the command lists what
exists.

### 4.2 What it costs, and why the first run is slow

RDAP is asked about **every** candidate, before anything else, because
"not registered" is the answer for the overwhelming majority and it is the
cheapest way to discard them. The budget is 60 lookups per registry per minute,
and exceeding it **defers** rather than drops — the run is recorded `partial`,
findings already raised are kept, and it resumes. So:

| Candidates | Roughly |
|---|---|
| 200 | 3–4 minutes |
| 400 | 7 minutes |
| 500 (the manual ceiling) | 8 minutes |
| 3,000 (the configured cap) | ~50 minutes, recorded `partial` |

**Run a warm-up pass the day before.** A positive RDAP answer is cached for 24
hours and a negative one for 6, and `DEV_SHARED_CACHE=1` makes that cache
survive a restart — which is the difference between a demonstration scan that
returns while somebody is watching and one that re-asks the registry about three
hundred domains it already asked about this morning.

### 4.3 What a pass actually reports

The rejection counts are the interesting half. "9 of 26 registered" is the
number that explains what the platform is for.

```
  succeeded  in 212s  (run 4f1c…)
  assets      2
  candidates  400
  raised      11
  updated     0

  Rejected, by reason:
     361  unregistered
      21  below_threshold
       5  is_own_asset
       2  allowlisted
```

Measured against `stcpay` on 18 December 2026, from a sample of 26 candidates:

| Candidate | Registered | Registrar |
|---|---|---|
| `stcpay.com` | 2015-01-06 | Alibaba Cloud Computing (Beijing) |
| `stcpay.org` | 2025-12-03 | Spaceship, Inc. |
| `stcpay.info` | 2022-01-06 | GoDaddy.com, LLC |
| `stcpay.online` | 2026-03-16 | HOSTINGER operations, UAB |
| `stcpay.app` | 2026-10-14 | Sav.com, LLC |
| `stcpy.com` | 2014-08-15 | NameCheap, Inc. |
| `stc-pay.com` | 2017-12-22 | GoDaddy.com, LLC |
| `stcpay.sa`, `stcpay.co` | yes | no RDAP service — nameservers only |

Two things to notice and to say:

- `.sa` and `.com.sa` carry **no registrar and no registration date**. SaudiNIC
  publishes no RDAP service, so registration is inferred from nameserver
  delegation. That is the unbuilt WHOIS fallback (FR-DOM-06), not a bug.
- `.shop` answered **429**. The adapter deferred the rest of that registry's
  lookups rather than recording them as "not registered", which is FEED-09
  passing live. A lookup never made must never read as an absence.

### 4.4 Where the results appear

| Screen | What |
|---|---|
| `/en/console/findings` | Every finding, filterable, exportable with the filter applied |
| `/en/console/cases` | One case per identity, deduplicated on `identity_key` |
| `/en/console/cases/{id}` | Six tabs: Overview, Evidence, Score factors, AI analysis, Takedown, History |
| `/en/portal` | The client's own, and nobody else's |
| `/en/portal/assets` | Subdomains discovered via crt.sh, for the client to classify as theirs or not |

The console's ⌘K field and the portal's search box do nothing — no form, no
handler. Known, listed in `Test_Runbook.md` §16.

### 4.5 Scheduled, not just on demand

```bash
.venv/Scripts/python.exe manage.py run_due_jobs --list          # the 15 jobs
.venv/Scripts/python.exe manage.py run_due_jobs --force          # run them all now
.venv/Scripts/python.exe manage.py run_due_jobs --job detection.dispatch_due_scans --force
.venv/Scripts/python.exe manage.py run_due_jobs --job detection.dispatch_discovery --force
```

`dispatch_due_scans` compares each tenant's own cadence against its last run and
queues the most overdue first, with a reason for each one skipped. That is the
answer to "does it monitor continuously, or only when somebody presses a
button" — and until recently the honest answer was the second one.

---

## 5. Proving it is real

### 5.1 From a screen

| Check | Fake | Real |
|---|---|---|
| `/en/console/admin/health` | adapters `degraded`, "Synthetic data — no live feed is configured" | `available`, with a last-success time |
| Case → Evidence tab | captioned "produced by the mock adapter, not by a browser" | the real PNG with its capture time and SHA-256 beneath it |
| Case → AI analysis | `synthetic` — still true, the LLM is mock | — |
| Finding identifiers | `stcpay-login.site`, `secure-aramco.shop` — mock inventions | whatever the registry actually says exists |

### 5.2 From the database

```bash
.venv/Scripts/python.exe manage.py shell -c "
from collections import Counter
from apps.common.context import system_context
from apps.comms.models import Mailbox
from apps.detection.models import ScanRun
from apps.evidence.models import EvidenceObject
with system_context('provenance check'):
    print('runs    ', Counter(ScanRun.objects.values_list('provider', flat=True)))
    print('capture ', Counter(EvidenceObject.unsafe.values_list('capture_agent_version', flat=True)))
    for m in Mailbox.objects.order_by('purpose'):
        print(f'{m.purpose:<11} {m.address:<46} {m.transport} spf={m.spf_pass} dmarc={m.dmarc_policy!r}')
"
```

- `ScanRun.provider` — `mock-feeds` or `live-feeds`. The adapter name is stored
  on the run, so a mock-built demonstration can never be mistaken for a live one.
- `EvidenceObject.capture_agent_version` — `mock-capture/1.0` or
  `playwright-chromium/…`. The API derives the UI's `synthetic` badge from
  exactly this field.
- A mock capture's DOM artefact also carries
  `<meta name="generator" content="mock-capture/1.0 synthetic capture">` and its
  headers carry `x-synthetic-capture: true`. Two reliable greps.

`gmail.com` genuinely publishes `p=none` and no DKIM selector we can discover
from DNS, so `dkim=False, dmarc='none'` against it is a correct reading, not a
failure — MAIL-03 and MAIL-04 cover exactly this.

---

## 5A. Real social, app-store and marketplace results

### 5A.1 Say the coverage before you show the results

This is the part a stakeholder will ask about, and the honest answer is more
interesting than a vague one. **"Social monitoring" is not one capability.** Only
two platforms in the world offer a public search by brand name:

| Channel | How it is reached | What it needs |
|---|---|---|
| **Apple App Store** | iTunes Search API | **nothing at all** |
| **YouTube** | Data API v3 channel search | a free API key, 100 searches/day |
| Instagram, Facebook, TikTok, LinkedIn, Google Play | an official web-search API, scoped `site:instagram.com "brand"` | a search API key (Brave: 2,000/month free) |
| Instagram (handle lookup) | Meta Graph `business_discovery` | a Meta app **and** our own IG Business account; verification takes 4–8 weeks and can be refused |
| X | API v2 user lookup | the paid Basic tier, $200/month |
| Telegram, TikTok, Snapchat, LinkedIn (confirm a name) | the public profile URL | nothing |

Three things follow, and all three are worth saying out loud:

1. **Nothing here scrapes.** FR-SOC-01 forbids it with no permitted fallback.
   Where a platform offers no search we ask a *search engine* — which is what
   search engines are for — and never retrieve an authenticated platform surface.
2. **Meta removed Page search from the Graph API.** No amount of credential turns
   `business_discovery` into a search: it confirms a username somebody already
   proposed. That is why there is a handle generator at all.
3. **An unconfigured platform reports that it is unconfigured**, per platform,
   with the variable to set. It never reports that it looked and found nothing.
   A client told they are watched on six platforms who is in fact watched on one
   has been misled by software, which is worse than being misled by a person.

Read the current position rather than reciting the table:

```bash
curl -s localhost:8000/api/v1/detection/social/capabilities | python -m json.tool
```

Or on screen: `/en/console/integrations`, category **Social** — four connectors
(`app-store`, `youtube-data`, `web-search`, `meta-graph`), each with its real
status rather than a permanent grey dot.

### 5A.2 The safest live demonstration: the generator, with no network

```bash
curl -s 'localhost:8000/api/v1/detection/handles/preview?value=STC%20Pay&platform=instagram&cap=20'
```

Touches no platform, spends no quota, retrieves nobody's page. It returns the
candidate handles in priority order, their classes, and the classes the cap
dropped — which is the whole of FR-SOC-03 made visible. `stcpay_official`,
`stcpay.support`, `stcpayksa` are what the abuse actually looks like; the
keyboard typos that dominate domain squatting are near the bottom, because
nobody mistypes their way to an impersonating account. They are found by search,
so the name has to read as *more* official than the real one.

Change `platform=x` and watch the same list fold to fifteen characters with no
periods. The cap still returns twenty, because a cap is a budget of API calls
and has to mean what it says.

### 5A.3 Sweep for real

```bash
.venv/Scripts/python.exe manage.py scan_now --social --tenant <short-name> --cap 25
```

The command prints which platforms are reachable and which variables are unset
before it starts. Add `--platform app_store` to sweep the one source that needs
no credential, or `--require-live` to refuse rather than warn if a mock is in
force. From the console: `/en/console/operations` → **Sweep now** on a client's
row.

**What it costs.** A handle is bounded by a *daily quota*, not by a per-minute
budget — which is the opposite of the domain scan and the thing most likely to
surprise. A sweep of 60 handles this morning is monitoring you no longer have
this evening. The manual ceiling is 60 per brand term for that reason, and
results are cached for a day so a second sweep of the same brand costs nothing.

**What to expect.** Two things that look like faults and are not:

- **The App Store returns unrelated apps.** Apple's relevance matching is loose:
  a search for "STC Pay" returns WhatsApp, Snapchat and TikTok. They are
  rejected as `name_too_different` and counted, which is the filter working.
  Without it the first sweep a client ever saw would raise a case against
  WhatsApp.
- **Instagram and Facebook captures are often a login wall.** A logged-out
  browser gets one, and the artefact is stored honestly as what it is rather
  than discarded. The profile metadata — handle, account id, follower count,
  creation date — is captured separately and is the evidence a takedown cites.

### 5A.4 Where social results appear

| Screen | What |
|---|---|
| `/en/console/findings` | A **Platform** column, sortable. Domain findings read "Domain" rather than blank |
| `/en/console/cases/{id}` | The platform on the case, the profile metadata in the Evidence tab |
| `/en/console/integrations` | The four social connectors and their real status |

### 5A.5 Getting the two free keys

Worth doing before a demonstration; neither needs approval.

- **YouTube**: Google Cloud console → enable *YouTube Data API v3* → create an
  API key → `YOUTUBE_API_KEY` in `backend/.env`. 10,000 units a day, and a
  channel search costs 100, so it is a hundred searches a day.
- **Brave Search**: `api.search.brave.com` → the free plan is 2,000 queries a
  month → `WEB_SEARCH_API_KEY`, with `WEB_SEARCH_PROVIDER=brave`. This is the
  one that unlocks Instagram, Facebook, TikTok, LinkedIn and Google Play.

Both are set and the sweep is live. Meta and X can arrive later, or never, and
nothing else stops working — which is why they are separate sources.

---

## 6. Guard rails for a demonstration on a brand you do not represent

Monitoring is passive and public: registry records, DNS, certificates, and an
ordinary HTTPS retrieval from a crawler that says who it is. Acting is not.

1. **Takedowns stay in the sandbox.** `sandbox: true` is the default on every
   draft and `MAIL_SANDBOX_REDIRECT` is set, so every outbound message goes to
   your own inbox with the real recipients in `X-Original-*` headers. The case
   screen shows it as a sandbox submission, not a filed one, and it spends no
   quota. Nothing reaches a registrar or an abuse desk.
2. **Do not lodge a brand authorisation for a brand you do not act for.** That
   record names an authorising party, a document and a SHA-256, and takedown
   submission is blocked until it exists (FR-TEN-06). Fabricating one is not
   demo data. Two honest options:
   - leave step 2 incomplete and **demonstrate the refusal** — it is a good
     slide, and it is the control the product is sold on;
   - create a second tenant for a domain you actually own, and run the
     authority → draft → four-eyes approval → submit path there.
3. **Put a real contact address in `FEED_USER_AGENT`.** Already set. An ordinary
   retrieval that says who it is does not read as evasion (FR-DOM-13).
4. **Four-eyes cannot be demonstrated with one account.** The drafter may not
   approve their own work even when they hold the capability, so a second
   approver account is needed to approve *with*.

---

## 7. Troubleshooting

| Symptom | Cause |
|---|---|
| `/en/register` redirects to the console | A bypass is still on, or a server was not restarted |
| Scan says `mock-feeds` | `.env` not loaded — restart `runserver` |
| No verification email | No `general` mailbox, or SMTP refused the credential. §3.2 |
| Register succeeds, no email, second attempt also silent | Throttled. §3.1 |
| `no such table: bp_cache` | `manage.py createcachetable` |
| Scan returns `partial` with RDAP errors | The per-registry budget deferred the rest. Expected on a large cap; re-run and the cache carries the earlier answers |
| Every candidate `unregistered` on a `.sa` asset | Correct, usually. `.sa` has no RDAP; registration is inferred from delegation, and most permutations genuinely are not delegated |
| Capture always fails | `playwright install chromium` |
| Tenant not scanned | `lifecycle` is `suspended` or beyond (FR-TEN-05). `scan_now` with no `--tenant` marks these |
| Social sweep finds nothing and reports `partial` | Read the per-source notes it printed. Almost always an unset variable, named in the note |
| Social sweep returns WhatsApp and Snapchat | It does not — they are rejected as `name_too_different` and counted. That is the filter working |
| Instagram lookup refuses rather than answering | Correct. A logged-out retrieval cannot tell a handle that exists from one that does not, so it reports unknown rather than guessing. Set `META_APP_TOKEN` and `IG_BUSINESS_ACCOUNT_ID`, or rely on the scoped web search |
| YouTube answers 403 | The daily quota. A channel search costs 100 of 10,000 units, so it is a hundred searches a day. Wait for the reset; the cache covers a repeat of the same brand |
| A social finding shows no registrar or certificate | Correct. A profile has neither. Its evidence is the profile metadata and the capture |
| A social sweep takes many minutes | Almost certainly the **mock** social provider against the **live** capture: the mock invents a profile URL per candidate and the real browser then fetches every one. Either set a live social source, or bound it with `CAPTURE_PROVIDER=adapters.capture.mock.MockCaptureProvider` for a rehearsal of the scheduling rather than of the evidence |

---

## 8. Results sheet

```
Step                        Run by        Date        Result   Notes
-------------------------   -----------   ---------   ------   ----------------------
1  anonymous landing                                           
2  register                                                    
4  email received                                              
5  verify + provision                                          
7  onboarding checklist                                        
8  brand term added                                            
9  tier lifted                                                 
4.1 live scan                                                  candidates / raised
5.1 provenance on screen                                       
5.2 provenance in the db                                       
5A.1 coverage stated                                           which platforms
5A.2 handle preview                                            no network
5A.3 live sweep                                                candidates / raised
```

---

*End of Live Demo Runbook v1.0.*
