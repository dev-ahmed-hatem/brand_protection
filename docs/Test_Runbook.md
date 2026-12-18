# Test Runbook

| Field | Value |
|---|---|
| **Version** | 1.0 |
| **Date** | 16 December 2026 |
| **Purpose** | Every test case needed to accept the platform by hand, in the order a tester should run them. Written to be worked through offline, on paper or on a second screen, with no other document open. |
| **Scope** | Both gateways, the full client journey, the four external adapters, tenancy isolation, RBAC, evidence integrity, and the scheduled work |
| **Companion documents** | `Platform_Guide.md` for what each screen is, `Wiring_Status.md` for what is connected, `Open_Questions_and_Risks.md` for what is deliberately absent |

---

## 0. Before you start

### 0.1 What a pass means here

Every case below states an **expected result** that is observable from a screen,
an API response, a database row or a log line. A case passes when the observed
result matches, and fails otherwise — "it looked fine" is not a result. Where a
case can only be judged by reading a value, the value to read is named.

Three kinds of case are marked, because they need different conditions:

| Mark | Meaning |
|---|---|
| **[M]** | Runs against the **mock** adapters. Deterministic, repeatable, no network. |
| **[L]** | Needs the **live** adapters, real credentials and real outbound network. |
| **[P]** | Needs **PostgreSQL**. Skipped on SQLite, and the skip is not a pass — see §12. |

### 0.2 Environments

Three, and each proves a different thing. Do not try to prove all three in one.

| Environment | Settings module | Proves |
|---|---|---|
| **Development** | `config.settings.dev` | The domain: every workflow, every refusal, every state machine. SQLite, mock adapters, inline tasks. |
| **Staging** | `config.settings.prod` or `pythonanywhere` | The deployment: configuration refusals, migrations, seeding, scheduled jobs, real mail. |
| **Pilot** | `config.settings.prod` | The product: live registries, a live browser, a live model, real correspondence. |

### 0.3 Identities

From `manage.py seed_demo`. Password for all of them: `DemoPassword!2026`.

| Who | Email | Role | Surface |
|---|---|---|---|
| Layla Al-Harbi | `l.alharbi@sentinel-mssp.example` | approver | console |
| Omar Siddiqui | `o.siddiqui@sentinel-mssp.example` | analyst | console |
| Noura Al-Qahtani | `n.alqahtani@sentinel-mssp.example` | analyst | console |
| Faisal Al-Dosari | `f.aldosari@sentinel-mssp.example` | approver | console |
| Maha Al-Shehri | `m.alshehri@sentinel-mssp.example` | operator_admin | console |
| Tariq Benali | `t.benali@sentinel-mssp.example` | super_admin | console |
| Hessa Al-Mutairi | `h.almutairi@alnoor.example` | client_admin | portal |
| Yousef Al-Amri | `y.alamri@alnoor.example` | client_viewer | portal |
| Badr (Tahweel) | see the seed summary | client_admin | portal |

**Two approvers are seeded deliberately.** Four-eyes (AC-M3-02) cannot be
tested with one: the same person must not be able to draft and approve, and
proving that needs a second account to approve *with*.

### 0.4 The one thing that will waste your morning

**A stale dev server serves old code without saying so.** If a case fails in a
way that makes no sense — a field that is plainly in the source is missing from
a response, a route 404s that exists — stop and restart both servers before
investigating anything else. `runserver` reloads on Python changes and does not
reload on a settings change, and `next dev` inlines `NEXT_PUBLIC_*` at build
time, so an `.env.local` edit needs a restart.

---

## 1. Setup

```bash
# Backend — from the repository root
cd backend
.venv/Scripts/python.exe manage.py migrate
.venv/Scripts/python.exe manage.py seed_demo --reset
.venv/Scripts/python.exe manage.py runserver            # :8000

# Frontend — a second terminal
cd frontend
npm run dev                                             # :3000
```

`--reset` rebuilds the demonstration from nothing. Without it the seed runs
into whatever is already there and fails on a case it expects in an earlier
state, so reach for it by default.

**Back up `backend/dev.sqlite3` before any destructive case.** Several below
suspend tenants, destroy keys and tamper with evidence. Copy the file; restoring
is faster than re-seeding.

### 1.1 Automated gate — run this first

Nothing below is worth doing if this does not pass.

| ID | Command | Expected |
|---|---|---|
| **S-01** | `cd backend && .venv/Scripts/python.exe -m pytest tests/ -q` | `734 passed, 4 skipped`. The 4 skips are PostgreSQL-only (§12). |
| **S-02** | `cd backend && .venv/Scripts/python.exe -m ruff check apps/ tests/ adapters/ config/` | `All checks passed!` |
| **S-03** | `cd frontend && npx tsc --noEmit` | No output. |
| **S-04** | `cd frontend && npx eslint src/` | No output. |
| **S-05** | `cd frontend && npm run build` | Completes; every route listed as `ƒ` (dynamic). |
| **S-06** | `python docs/wiring_audit.py` | `91 of 101 non-GET endpoints are called by the frontend`. The 10 are listed in §13 — each is deliberate or a known gap, and none is a surprise. |
| **S-07** | `cd backend && .venv/Scripts/python.exe manage.py makemigrations --check --dry-run` | `No changes detected`. A model edited without a migration fails here rather than on deploy. |

---

## 2. Deployment and configuration

These run against a **deployment** settings module, not `dev`. They are first
because a deployment that boots wrongly makes every later result meaningless.

| ID | Case | Steps | Expected |
|---|---|---|---|
| **D-01** | A missing secret key is refused | Unset `DJANGO_SECRET_KEY`; `manage.py check --settings=config.settings.prod` | `RuntimeError`, naming `DJANGO_SECRET_KEY` and saying the default is in version control |
| **D-02** | The development key is refused | Set `DJANGO_SECRET_KEY=dev-only-insecure-key-change-in-production`; repeat | Same refusal. A deployment that inherited the default by copying `.env` is caught. |
| **D-03** | The auth bypass cannot be set | Set `DEV_AUTH_BYPASS=1` with everything else valid; repeat | Refusal naming `DEV_AUTH_BYPASS` |
| **D-04** | A missing master key is refused | Unset `MASTER_ENCRYPTION_KEY`; repeat | Refusal explaining per-tenant keys cannot be unwrapped |
| **D-05** | A missing public URL is refused | Unset `PUBLIC_APP_URL`; repeat | Refusal explaining that a relative path in an email is not a link |
| **D-06** | A localhost public URL is refused | `PUBLIC_APP_URL=http://localhost:3000`; repeat | Refusal saying links would point the recipient at their own computer |
| **D-07** | Every problem is named at once | Unset three of the above together | One message listing all three, not the first |
| **D-08** | Shared database roles are refused **[P]** | `POSTGRES_APP_USER` = `POSTGRES_MIGRATOR_USER` | Refusal: the application role must not own the tables it queries (Architecture §5) |
| **D-09** | PythonAnywhere needs a host | `--settings=config.settings.pythonanywhere` with `DJANGO_ALLOWED_HOSTS` empty | Refusal explaining Django would answer 400 to every request |
| **D-10** | PythonAnywhere says what is synthetic | Boot it with the defaults | A warning naming `MockCaptureProvider` and `MockFeedProvider`, and saying captures, PDFs and collection are synthetic on that host |
| **D-11** | A fresh deployment can be seeded | On an empty database: `migrate`, then `seed_platform --mail-domain example.com` | 3 package tiers, the scoring rules, the connector registry, the prompt templates and 4 mailboxes. Then: a tenant can be onboarded. |
| **D-12** | Seeding is idempotent | Run `seed_platform` again | No error, no duplicates |
| **D-13** | Seeding refuses a half-configured mailbox | `seed_platform` with no `--mail-domain` and no `MAIL_*_ADDRESS` | `CommandError` naming the missing variable and explaining that a missing mailbox sends nothing at all |
| **D-14** | The database cache exists | `manage.py createcachetable`, then exercise any scan | No "no such table" error. Without it the scan lock and the RDAP budget fail at first use. |

---

## 3. The public surface

| ID | Case | Steps | Expected |
|---|---|---|---|
| **PUB-01** | The bare root lands somewhere sensible | Signed out, open `/` | Redirect to `/en/` — the landing page, not a guarded screen |
| **PUB-02** | Arabic is honoured | `/` with `Accept-Language: ar` | `/ar/`, laid out right-to-left |
| **PUB-03** | The landing page offers both doors | Read `/en/` | Sign in and Create an account, both reachable |
| **PUB-04** | A signed-in operator is routed to the console | Sign in as Layla, then open `/en/` | Redirect to `/en/console` |
| **PUB-05** | A signed-in client is routed to the portal | Sign in as Hessa, then open `/en/` | Redirect to `/en/portal` — **not** to the console. This was the two-redirect bounce. |
| **PUB-06** | A client cannot reach the console | Signed in as Hessa, open `/en/console` | Redirected out to the portal |
| **PUB-07** | An operator cannot reach the portal | Signed in as Layla, open `/en/portal` | Refused, with an explanation rather than a blank screen |
| **PUB-08** | Guarded routes need a session | Signed out, open `/en/console/cases` | Redirect to `/en/login?from=…`; after signing in, land on the case list |
| **PUB-09** | `from` cannot be an open redirect | `/en/login?from=//evil.example` | Sign-in succeeds and lands on the console, not on the foreign host |

---

## 4. Self-service onboarding (FR-TEN-07)

The journey the platform exists for. Run it in order; each case depends on the
one before.

| ID | Case | Steps | Expected |
|---|---|---|---|
| **REG-01** | A client can register | `/en/register`; organisation, domain, sector, name, email, password twice; submit | Land on `/en/verify-email?sent=…`, which names the address |
| **REG-02** | No account exists yet | Check: `User.objects.filter(email=…)` and `Tenant.objects.filter(name=…)` | **Neither exists.** A `Registration` row does. An unverified claim must not occupy an address. |
| **REG-03** | The password is never stored in the clear | Read `Registration.password_hash` | A hash. The typed password does not appear. |
| **REG-04** | A weak password is refused usefully | Register with `short` | 422 on the `password` field, quoting the rule: "at least 12 characters" |
| **REG-05** | A password like the email is refused | Register with the password set to the email address | 422 on `password` |
| **REG-06** | Required fields name themselves | Submit with the organisation blank | 422 on `organisation`, and the other typed values are still in the form |
| **REG-07** | An existing address reveals nothing | Register with `h.almutairi@alnoor.example` | **Identical** response and identical screen. No new `Registration`. No email. |
| **REG-08** | The verification email is real | Read `GET /api/v1/notifications/outbox` **[M]**, or the inbox **[L]** | One message with an **absolute** link: `https://…/en/verify-email?token=…`. Not a bare path. |
| **REG-09** | Arabic registration gets an Arabic link | Register from `/ar/register` | The link is `/ar/verify-email?…` and the body is Arabic |
| **REG-10** | Verifying provisions everything | Open the link, press Confirm | Signed in and landed on `/en/portal/onboarding` |
| **REG-11** | The tenant is correctly shaped | Read `GET /api/v1/me` | `role=client_admin`, `scope=tenant`, tenant on the **basic** tier, lifecycle **onboarding** |
| **REG-12** | The tenant can hold evidence | Check the tenant has an active key | One active `TenantKey`. Without it the first capture fails for a reason nobody configured. |
| **REG-13** | The domain is already monitored | `GET /api/v1/portal/assets` | The registered domain, normalised, active, on the package cadence |
| **REG-14** | Verifying twice is safe | Open the same link again | Same tenant, same account. **One** tenant, not two. (Mail clients prefetch links.) |
| **REG-15** | A spent link says so | Use a token after a different one was verified for that address | Refusal explaining the link is no longer valid |
| **REG-16** | An expired link says so | Age a `Registration` past its expiry; open the link | Refusal saying it expired and to register again. No tenant created. |
| **REG-17** | An unknown token is refused | `/en/verify-email?token=nonsense`, press Confirm | Refusal. No hint about what a real token looks like. |
| **REG-18** | Resending works | On `/en/verify-email`, press Send it again | A second email. **Only the newest link works** — the older one is now refused. |
| **REG-19** | Resending is capped | Press it four times | The fourth sends nothing, and the screen does not change. |
| **REG-20** | A bad domain does not cost the account | Register with `our company website` as the domain, then verify | The account and tenant exist; no asset. The onboarding checklist asks for a domain. |
| **REG-21** | Colliding organisations both work | Register twice with the same organisation name, from different addresses | Two tenants, two distinct short names |

### 4.1 The first-run checklist

| ID | Case | Steps | Expected |
|---|---|---|---|
| **ON-01** | The checklist states what is outstanding | Open `/en/portal/onboarding` as a fresh client | Step 1 (a domain) **Done**; step 2 (authority) **To do**; step 3 is information, not a task |
| **ON-02** | It is reachable while incomplete | Look at the portal navigation | A "Finish setting up" entry with a count badge |
| **ON-03** | It disappears when finished | Complete step 2, reload | The navigation entry is gone. A permanent "finish setting up" link on a finished account stops being read. |
| **ON-04** | A client can add a domain | Step 1 → Add a domain → `acme-pay.example` | Registered, normalised, listed |
| **ON-05** | A URL is folded, not refused | Add `https://www.Acme-Pay.example/login?x=1` | Accepted as `acme-pay.example`. Pasting the address bar is the expected case. |
| **ON-06** | A non-domain is refused with a reason | Add `our company website` | 422 naming the `value` field: "not a domain name… no scheme, no path, and no spaces" |
| **ON-07** | A duplicate is refused | Add the same domain twice | "already monitored for this tenant" |
| **ON-08** | The package limit holds | On a Basic tenant, add a sixth domain | Refused, naming the limit. A client gets their package's ceiling, not an exemption. |
| **ON-09** | Takedowns are blocked until authority is lodged | `GET /api/v1/portal/brand-authorisation` | `recorded: false`, `maySubmitTakedowns: false` |
| **ON-10** | Lodging authority unblocks it | Step 2 → party, document name, SHA-256, dates | `maySubmitTakedowns: true` |
| **ON-11** | An expired authorisation does not unblock | Lodge one with dates in the past | `recorded: true`, `valid: false`, `maySubmitTakedowns: false`, and the screen says so |
| **ON-12** | A malformed date writes nothing | Submit `effectiveFrom` as free text | 422, and no `BrandAuthorisation` row |
| **ON-13** | Lodging is attributed | Read the audit log | `brand_authorisation.recorded`, actor = the client administrator |
| **ON-14** | A viewer may read and not change | Sign in as a `client_viewer`; open the checklist | Readable; the controls are replaced by "an administrator on your team completes it" |

### 4.2 Invitations

| ID | Case | Steps | Expected |
|---|---|---|---|
| **INV-01** | An invitation is emailed | Portal → Users → Invite | "Invitation sent to …". **No token on the screen.** |
| **INV-02** | The email carries an absolute link | Read the outbox **[M]** / inbox **[L]** | `https://…/en/accept-invite?token=…`, with the expiry stated |
| **INV-03** | A failed send shows the link | Point `MAIL_TRANSPORT` at `UnavailableMailTransport`; invite | A warning note carrying the link, and a hint saying the email could not be sent. An invitation nobody can act on is worse than none. |
| **INV-04** | Accepting activates the account | Open the link, set a password | Signed in, landed by scope |
| **INV-05** | Re-inviting supersedes | Invite the same address again, then use the **first** link | Refused. Only the newest invitation is live. |
| **INV-06** | The invitee cannot choose their role | Inspect the accept form | No role, scope or tenant control. They were fixed at invite time by somebody authorised to set them. |
| **INV-07** | A client admin may invite only into their own tenant | Portal → Users → Invite as Hessa | No tenant control; the new user lands in Al-Noor |

### 4.3 Password reset

| ID | Case | Steps | Expected |
|---|---|---|---|
| **PW-01** | The form reveals nothing | Request a reset for an unknown address | Identical response to a known one |
| **PW-02** | The email link is absolute | Read the outbox | `https://…/en/reset-password?token=…` |
| **PW-03** | The policy is enforced | Reset to `password` | Refused, quoting the rule |
| **PW-04** | Mismatched entries are caught locally | Type two different passwords | Refused before the request is sent |
| **PW-05** | A reset ends other sessions | Sign in elsewhere, then reset | The other session is revoked |
| **PW-06** | The date is recorded | Open the profile screen | "Password changed" shows today, not a date from the source |

---

## 5. The operator console

| ID | Case | Steps | Expected |
|---|---|---|---|
| **CON-01** | The dashboard is real | Open `/en/console` | Open cases by severity, the detections/removals trend, median time to removal, and what needs attention — all from the API |
| **CON-02** | Relative ages move | Note a "2h ago"; wait and reload tomorrow | It changes. It used to be measured against 21 November 2026. |
| **CON-03** | The review queue groups by decision | Open `/en/console/review` | Escalations counting down, takedowns awaiting approval, provider rejections, ambiguous replies, stale cases |
| **CON-04** | The case list filters | Filter by severity, state, tenant, source | The table narrows; the filter is in the URL and survives a reload |
| **CON-05** | The case screen carries the whole case | Open a case | Six tabs: Overview, Evidence, Score factors, AI analysis, Takedown, History |
| **CON-06** | Only legal transitions are offered | Read the state control | Exactly the moves `permitted_transitions` allows — not a fixed list |
| **CON-07** | Severity can be overridden with a reason | Override it | Recorded with the reason, the actor and the previous value |
| **CON-08** | A false positive allowlists | Mark one | The case closes; the identity is allowlisted; a later scan does not re-raise it |
| **CON-09** | Findings can be exported | `/en/console/findings` → Export with a filter applied | The export contains **the filtered set**, not everything |
| **CON-10** | Bulk actions report two numbers | Select several cases, apply an action | "N changed, M refused" — not a bare success |
| **CON-11** | The package table is real | `/en/console/admin` | Limits match `GET /platform/packages`. Change a tier through the API and the screen follows. |
| **CON-12** | The brand-seed reference is real | `/en/console/admin/{tenant}` | Authorising party, document name and hash from the record — not a composed `BSA-XX-2026-04` |
| **CON-13** | A client can be onboarded by an operator | `/en/console/admin/new` | A tenant end-to-end with no developer involvement (AC-M1-01) |
| **CON-14** | Health distinguishes quiet from absent | `/en/console/admin/health` | Each adapter's status, its last success, and for the feed adapter **which collection sources are configured** |
| **CON-15** | The audit log is append-only | `/en/console/audit` | Entries with a verified hash chain; no edit or delete control |

---

## 6. The client portal

| ID | Case | Steps | Expected |
|---|---|---|---|
| **POR-01** | The dashboard is the client's own | Sign in as Hessa | Their findings, cases, severity mix and takedown status. Nobody else's. |
| **POR-02** | Internal work is stripped | Open a case | Evidence and status, yes. Agent reasoning, provider correspondence and internal comments, **no** — stripped server-side, not hidden in the browser |
| **POR-03** | The screenshot is the real capture **[L]** | Open a case with a live capture | The stored PNG, with its capture time and hash beneath it |
| **POR-04** | A synthetic capture says so **[M]** | Open a seeded case | The schematic, captioned "produced by the mock adapter, not by a browser" |
| **POR-05** | A failed capture says why | Find a case with `capture_failure` | The schematic, captioned as a failure, with the recorded reason below |
| **POR-06** | Captured markup is never rendered | Open the Evidence tab | DOM shown as escaped text. No live iframe, no clickable link to the host. |
| **POR-07** | A client can comment | Add one | Visible to operators. No visibility control — a client cannot write an internal note. |
| **POR-08** | A client can confirm removal | On a case marked removed | Recorded with their identity and time (FR-POR-04) |
| **POR-09** | Discovered hosts can be classified | `/en/portal/assets` | Classify one as ours or not; the confirmation feeds the allowlist |
| **POR-10** | Reports can be downloaded | `/en/portal/reports` | The file downloads, and its hash matches the one shown |
| **POR-11** | CC lists are read-only | Portal → Settings | Shown with "your account manager maintains these lists". `cc_list.manage` is operator-only. |

---

## 7. Takedown lifecycle and four-eyes

The separation of duties this product is sold on. Run every case.

| ID | Case | Steps | Expected |
|---|---|---|---|
| **TKD-01** | An analyst may draft | As Omar, draft a takedown | Drafted, with the evidence manifest attached |
| **TKD-02** | An analyst may **not** approve | As Omar, try to approve it | Refused. `takedown.approve` is a hard ❌ for an analyst (AC-M3-02). |
| **TKD-03** | The drafter may not approve their own | As Layla, draft, then approve | Refused for separation of duties, even though she holds the capability |
| **TKD-04** | A second approver may | As Faisal, approve Layla's draft | Approved, recorded against him |
| **TKD-05** | Submission is blocked without authority | Clear the tenant's brand seed; submit | Refused (FR-TEN-06), naming the authorisation |
| **TKD-06** | Sandbox is the default | Inspect a fresh draft | `sandbox: true`. The safe default cannot email a real abuse desk by accident. |
| **TKD-07** | A sandbox submission is marked | Submit in sandbox | The case screen shows it as a sandbox submission, not a filed one |
| **TKD-08** | A sandbox submission spends no quota | Check the takedown allowance | Unchanged |
| **TKD-09** | A live submission spends quota | Submit with `sandbox: false` | The monthly allowance decrements (FR-QTA-04) |
| **TKD-10** | The sandbox redirect works **[L]** | Set `MAIL_SANDBOX_REDIRECT`; submit | The mail goes to that one address; `X-Original-To` carries the real recipient; nothing reaches the abuse desk |
| **TKD-11** | A web-form provider is prepared, not pretended | Submit against a `web_form_manual` playbook | Marked submitted for manual lodging, with a copy-ready draft. It does not claim to have sent anything (DEV-05). |
| **TKD-12** | A delivery failure keeps the work | Point the transport at `UnavailableMailTransport`; submit | The takedown stays approved and visible with the error recorded. It is retryable. |
| **TKD-13** | A reply threads to its submission **[L]** | Reply to the submission from the provider address; `run_due_jobs --job comms.poll_mailboxes` | The reply appears on **that** case, matched by `In-Reply-To` |
| **TKD-14** | A removal is recognised | Reply "the content has been removed" | Classified `removed`; the case advances |
| **TKD-15** | A refusal is recognised | Reply "does not violate our policy" | Classified `rejected` |
| **TKD-16** | An unclear reply is not guessed | Reply with both "has been removed" and "does not violate" | Classified **ambiguous** and routed to human review (AC-M3-08). Not resolved by whichever phrase list is longer. |
| **TKD-17** | A vacation responder is not a decision | Reply with `Auto-Submitted: auto-replied` | Marked an auto-reply; the case does **not** advance |
| **TKD-18** | An ambiguous reply can be resolved by hand | Review → resolve it | Recorded against the person who read it |

---

## 8. Escalation

| ID | Case | Steps | Expected |
|---|---|---|---|
| **ESC-01** | An escalation can be raised | Raise one on a critical case | Created with a hold window and the proposed action stated |
| **ESC-02** | The notice states the action | Read the email | The proposed action is **in the body**, not merely linked. A responder on a phone can see what they are approving. |
| **ESC-03** | The decision link is absolute and localised | Read the link | `https://…/en/escalations/decide/{token}` — or `/ar/…` for an Arabic tenant |
| **ESC-04** | An analyst may not decide | As Omar, try | Refused. `escalation.decide` is a hard ❌. |
| **ESC-05** | An approver may | As Layla, approve, modify or cancel | Recorded with the outcome and the channel |
| **ESC-06** | The default policy holds indefinitely | Let a hold window elapse; `run_due_jobs --job escalation.expire_due` | The case stays pending a human decision. **No action is taken.** (RISK-01, D-08) |
| **ESC-07** | `auto_proceed` is logged as itself | Set the policy; let a window elapse | The action executes and is recorded as `acted_on_timeout` — never as a human approval |
| **ESC-08** | The second tier is notified | Let the primary's share of the hold pass; run `escalation.notify_secondary` | The second contact tier is notified |
| **ESC-09** | ⚠️ The decision link has no page | Open the link in a browser | **Known gap — see §13.** The endpoints work; the page does not exist. Do not file this. |

---

## 9. Reporting

| ID | Case | Steps | Expected |
|---|---|---|---|
| **REP-01** | A report can be generated | Console → Reports → Generate | Issued, with PDF, CSV and XLSX artefacts |
| **REP-02** | A PDF is a PDF **[L]** | Download it | `Content-Type: application/pdf`, and it opens in a reader |
| **REP-03** | A browserless host is honest **[M]** | Download it on the mock capture adapter | `Content-Type: text/html`. The fallback is labelled rather than served as a PDF. |
| **REP-04** | The hash is verified before serving | Tamper with a stored artefact; download | Refused: it is not the file that was issued |
| **REP-05** | A report is delivered with the document | Publish it; read the mail | The PDF is **attached**, the hash is in the body, and a portal link is given |
| **REP-06** | An issued report is never re-sent | Publish twice | The second press is refused. A client receiving a report again reads it as a correction. |
| **REP-07** | A failed delivery may be retried | Fail the transport, publish, fix it, publish | Allowed. Nothing arrived, so nothing is being re-sent. |
| **REP-08** | A correction is a new version | Supersede a report | Version 2, with version 1 retained and the chain intact |
| **REP-09** | An Arabic report renders | Generate for an Arabic tenant | Right-to-left, with numerals and dates in the right direction |

---

## 10. Tenancy isolation and RBAC

The control the whole product rests on. A failure here is a stop-ship.

| ID | Case | Steps | Expected |
|---|---|---|---|
| **ISO-01** | A client cannot read another's case | As Hessa, request a Tahweel case id | **404**, not 403. A refusal confirms the case exists. |
| **ISO-02** | A client cannot remove another's asset | As a Tahweel admin, delete an Al-Noor asset | 404; the asset is untouched |
| **ISO-03** | A client cannot see another's authorisation | Compare two tenants | Each sees only their own |
| **ISO-04** | A client cannot see another's screenshot | Request another tenant's evidence image | 404 |
| **ISO-05** | A payload cannot name a tenant | `POST /portal/assets` with `tenantId` set to another tenant | The asset lands in the **session's** tenant. The body is ignored. |
| **ISO-06** | A query without tenant context returns nothing **[P]** | Query a scoped table with no tenant bound | Zero rows (AC-M1-08) |
| **ISO-07** | Cross-tenant reads are audited | Open any cross-tenant console view | A `data_access` audit record naming the reason |
| **ISO-08** | Evidence is encrypted per tenant | Destroy a tenant's key | That tenant's evidence is unreadable; every other tenant is unaffected (FR-FDB-08) |
| **ISO-09** | A suspended tenant stops being scanned | Suspend one; run `dispatch_due_scans` | Skipped, with the reason. Data is retained (FR-TEN-05). |
| **ISO-10** | A role change ends sessions | Change a user's role while they are signed in | Their session is invalidated |
| **ISO-11** | A suspended user is signed out | Suspend an account | Their sessions end immediately |
| **ISO-12** | The capability list is display only | Call any mutating endpoint directly without the capability | Refused server-side, whatever the UI drew (FR-RBAC-02) |

---

## 11. Evidence integrity

| ID | Case | Steps | Expected |
|---|---|---|---|
| **EV-01** | Every object has a hash and a chain | Open the Evidence tab | Each artefact shows its SHA-256, its chain index and its verification state |
| **EV-02** | The chain verifies | `GET /api/v1/evidence/case/{id}/chain` | Verified end to end |
| **EV-03** | Tampering is caught on read | Alter a stored `sha256`; download | **409**, in both languages, saying the stored bytes do not match the digest recorded at capture |
| **EV-04** | A screenshot can be shown | `GET /api/v1/evidence/{id}/image` on a screenshot | The image, `nosniff`, a sandboxing CSP, and `Cache-Control: private` |
| **EV-05** | Markup cannot be shown | Request the image endpoint for a `dom` artefact | **404** naming it as not an image. Refused, not downgraded to an attachment. |
| **EV-06** | A mislabelled file cannot be shown | Store a screenshot with `text/html`; request the image | 404: not an image type |
| **EV-07** | Looking at evidence is a data access | Open a screenshot; read the audit log | `evidence.viewed`, with the object and the actor |
| **EV-08** | The platform-wide sweep passes | `run_due_jobs --job audit.run_integrity_check --force` | Every audit chain and every evidence object verified; the count is reported |

---

## 12. The live adapters **[L]**

Each needs credentials. Run them one adapter at a time — a failure is much
easier to attribute that way.

### 12.1 Collection and enrichment

| ID | Case | Steps | Expected |
|---|---|---|---|
| **FEED-01** | Unconfigured sources refuse | Unset `CT_LOG_URL`; ingest | `AdapterUnavailable` naming `CT_LOG_URL`. **Not** an empty batch — that would advance the cursor over a source never read. |
| **FEED-02** | Health names what is missing | Unset two sources; read the health screen | Degraded, naming `ct` and `nrd` as not configured |
| **FEED-03** | CT ingestion reads a real log | Set `CT_LOG_URL`; `run_due_jobs --job detection.ingest_feeds --force` | Records with hostnames, a log index and an issuer |
| **FEED-04** | The cursor resumes | Run it twice | The second run starts where the first stopped. No re-reading. |
| **FEED-05** | A rate limit defers | Force a 429 | Deferred, not dropped; the cursor does not move |
| **FEED-06** | Per-apex discovery works | `run_due_jobs --job detection.dispatch_discovery --force` | Subdomains of each monitored apex appear in the discovered inventory |
| **FEED-07** | Discovery stays inside the apex | Inspect the results | Only hosts under the apex. Somebody else's infrastructure on a shared certificate is not attributed to this client. |
| **FEED-08** | RDAP answers are real | Run a scan | Registrar, registration date, nameservers and expiry from the registry |
| **FEED-09** | The RDAP budget holds | Lower `RDAP_BUDGET_PER_MINUTE`; run a large scan | A partial run that resumes. Findings already raised are kept. A lookup never made must never read as "not registered". |
| **FEED-10** | NRD lists are read once | Drop a list in `NRD_SOURCE_DIR`; ingest twice | Read once; the second run reports nothing new |

### 12.2 Capture

| ID | Case | Steps | Expected |
|---|---|---|---|
| **CAP-01** | A page is captured | Scan a domain serving content | A real screenshot, the DOM, headers, a HAR and a perceptual hash |
| **CAP-02** | Nothing is probed | Watch the traffic | Ordinary retrievals and an ordinary TLS handshake on 443. No port scanning, no fingerprinting, no credential submission. |
| **CAP-03** | The crawler identifies itself | Check the request | `CAPTURE_USER_AGENT`, naming the platform |
| **CAP-04** | A failure is recorded as evidence | Capture an unreachable host | A `capture_failure` artefact with the reason, in the chain |

### 12.3 The language model

| ID | Case | Steps | Expected |
|---|---|---|---|
| **LLM-01** | An unpriced model is refused | Configure a model with no price | Refused, naming `LLM_PRICES` and `LLM_ALLOW_UNPRICED`. A zero price silently removes the spend cap. |
| **LLM-02** | A local model may run unpriced | Set `LLM_ALLOW_UNPRICED=1` | Runs; cost recorded as zero, deliberately |
| **LLM-03** | Triage reaches a real model | Run triage on a high-severity finding | The invocation records the provider, the resolved model version, tokens, latency and cost. `synthetic` is **false**. |
| **LLM-04** | Citations are checked | Inspect the claims | Every citation names an evidence id actually shown. A fabricated reference fails validation. |
| **LLM-05** | Bad output goes to a human | Force unparseable output | `valid=false`, the raw text retained, the finding flagged, the pipeline continues (FR-AI-09) |
| **LLM-06** | An unreachable gateway defers | Stop the endpoint; run triage | The finding is flagged and work is deferred (FR-AI-10). Detection is not stopped. |
| **LLM-07** | A revoked key says so | Use a bad key | Refused with "re-prompting cannot fix this one" |
| **LLM-08** | The spend cap pauses enrichment | Set `LLM_MONTHLY_CAP_USD` low; exhaust it | Enrichment pauses. **Detection does not.** |
| **LLM-09** | Redaction happens before egress | Capture a page with an email address and a card number; run triage; read the stored prompt | The patterns are redacted. Note the known limit: unstructured person names are not (G-2). |
| **LLM-10** | The data boundary survives | Read the assembled prompt | Collected content is inside a nonce-fenced block, and the standing rule is in the system message |

### 12.4 Mail

| ID | Case | Steps | Expected |
|---|---|---|---|
| **MAIL-01** | Deliverability is checked for real | Console → Settings → re-verify | Real SPF, DKIM and DMARC lookups on the sending domain |
| **MAIL-02** | Two SPF records are a failure | Test a domain with two | Failed, explaining that RFC 7208 makes it a permanent error |
| **MAIL-03** | `p=none` is not a pass | Test a domain with `p=none` | Reported as `none`, explaining it asks receivers to take no action |
| **MAIL-04** | An unknown DKIM selector is unknown | Test a domain whose selector is not configured | **`unknown`, not `fail`.** A selector cannot be discovered from DNS. |
| **MAIL-05** | A test notification arrives | Console → Settings → send one | It arrives at the operator mailbox |
| **MAIL-06** | Send-only is reported as half-configured | Unset `IMAP_HOST` | Health degraded: "IMAP is not configured, so replies are never read" |

### 12.5 Social, app-store and marketplace collection

The channel that needs the most careful reading, because its sources are not
equivalent and a single pass/fail hides that. Run **SOC-01 and SOC-02 first**:
every later case is meaningless if the capability matrix is wrong about what is
reachable.

| ID | Case | Steps | Expected |
|---|---|---|---|
| **SOC-01** | Coverage is reported per platform, not as one word | `GET /api/v1/detection/social/capabilities` | One row per platform, each with `search`, `lookup`, `covered` and the environment variable missing when it is not covered. **Not** a single status for "social". |
| **SOC-02** | An unconfigured platform is not covered | Unset `WEB_SEARCH_API_KEY` and `META_APP_TOKEN`; re-read | `instagram.covered` is `false` and names both variables. The health screen says **degraded**, naming the platforms it cannot see — not green. |
| **SOC-03** | The App Store needs no credential **[L]** | Sweep a brand with every key unset | Real applications, with bundle ids, seller names and rating counts. This is the one source that works with nothing configured. |
| **SOC-04** | A platform search is cached against its daily quota **[L]** | Set `YOUTUBE_API_KEY`; sweep the same brand twice | The second sweep makes no call. `search.list` costs 100 of 10,000 units a day — a hundred searches — so a re-read would exhaust it by mid-morning. |
| **SOC-05** | An exhausted quota defers and says so **[L]** | Force a 403 from YouTube | The pass is `partial`, the note names the quota, and **the App Store still answers**. One source failing never ends the sweep. |
| **SOC-06** | Scoped web search reaches the platforms with no search API **[L]** | Set `WEB_SEARCH_API_KEY`; sweep | Real Facebook, TikTok, LinkedIn and Google Play URLs. Confirm the query sent is `site:<host> "<term>"` — a search engine's own API, never an authenticated platform surface (FR-SOC-01). |
| **SOC-07** | A result from the wrong platform is discarded | Inspect a sweep's candidates | Every record's platform matches the site it was searched within. A provider honouring `site:` loosely is not a near miss. |
| **SOC-08** | A post URL is not an account | Search a brand with public posts | `instagram.com/p/…` and `facebook.com/groups/…` produce no candidate. |
| **SOC-09** | A login wall is reported as unknown, never as absent | Look up an Instagram handle with no Meta credential | Refused, explaining that a logged-out retrieval cannot tell a handle that exists from one that does not. **Never "no such account".** This is the one error with no recovery: nobody looks again at a name that came back clear. |
| **SOC-10** | Meta's two 400s are distinguished | Look up a handle that does not exist, then one that is not a business account | The first is an absence (no finding, counted as `no_such_account`); the second is an unavailability. |
| **SOC-11** | The client's own accounts are never raised | Declare a handle as an asset, then sweep | Rejected as `is_own_asset` (FR-SOC-05). A client must never open the portal to find their own account listed as an impersonation of itself. |
| **SOC-12** | An executive's own handle is allowlisted on their own platform | Set `Executive.official_handles` to `{"linkedin": "@name"}`; sweep | The LinkedIn account is rejected; the same name on Instagram is **not**. `official_handles` existed and nothing read it before. |
| **SOC-13** | An unrelated name is rejected before the capture | Sweep a brand whose app-store search returns unrelated apps | Rejected as `name_too_different`. Apple's search for "STC Pay" returns WhatsApp and Snapchat; without this the first sweep a client sees raises a case against WhatsApp. |
| **SOC-14** | A name with words added still counts | Find an account called "<brand> \| Customer Care" | Raised. Edit distance scores it poorly *because* the impersonator added words. |
| **SOC-15** | The same handle on two platforms is two cases | Sweep a handle present on Instagram and TikTok | Two cases, identities `social_handle:instagram:<h>` and `social_handle:tiktok:<h>`. Merging them halves the count in a client's report. |
| **SOC-16** | A profile has no hosting state | Read a social finding | `hosting_state` is `not_applicable`, and the screen says so. `unregistered` would read as a claim the account does not exist. |
| **SOC-17** | Profile metadata is evidence | Open the Evidence tab of a social case | A `profile_metadata` artefact in the hash chain, carrying the handle, account id, follower count and creation date as the platform reported them (FR-SOC-06). A screenshot taken next week will not show this week's numbers. |
| **SOC-18** | The profile page is captured **[L]** | Open a social case with a live capture | A real screenshot. On Instagram and Facebook this is frequently a login wall, stored honestly as what it is rather than discarded. |
| **SOC-19** | The handle generator costs nothing to demonstrate | `GET /api/v1/detection/handles/preview?value=<brand>&platform=instagram` | Candidates with their classes and the classes the cap dropped. **No platform is contacted**, so this is the one safe thing to run in front of an audience. |
| **SOC-20** | A handle cap is a budget of calls, not of candidates | Preview with `cap=20` on X and on Instagram | Exactly 20 each. X allows fifteen characters and no periods, so folding collapses candidates — capping before folding would under-spend the budget worst where it matters most. |
| **SOC-21** | Generation is deterministic and priority-first | Preview the same brand twice; then with `cap=8` | Identical lists. At a tight cap the claims of officialdom survive and the leetspeak is gone — not the alphabetical first eight. |
| **SOC-22** | A sweep of nothing says so | Sweep a client with no brand term, handle, executive or app identifier | Zero assets checked, and the panel says so before the press rather than after. |
| **SOC-23** | A suspended client is not swept | Suspend a tenant; sweep | Refused (FR-TEN-05), checked in the pass rather than only in the scheduler. |
| **SOC-24** | The two passes do not block each other | Start a domain scan, then a social sweep | Both run. Separate locks: a fifty-minute registry sweep has no business suppressing a social one. |
| **SOC-25** | The adapter is recorded on the run | Read `GET /api/v1/detection/scans` after a sweep | `provider` is `live-social` or `mock-social`. A mock-built result can never be mistaken for a live one. |

---

## 13. Scheduled work

| ID | Case | Steps | Expected |
|---|---|---|---|
| **JOB-01** | The schedule is complete | `run_due_jobs --list` | 16 jobs, each with its interval, its last run and its purpose |
| **JOB-02** | Every job runs | `run_due_jobs --force` | All 16 succeed. **This is the case that caught the `Tenant.unsafe` defect** — four tasks had never been called by anything. |
| **JOB-03** | Due-ness is respected | Run twice in a row | The second says "Nothing due." |
| **JOB-04** | A constrained host can skip the optional work | `run_due_jobs --only-essential --dry-run` | The integrity sweep, health refresh and counter roll are skipped; the scan scheduler is not |
| **JOB-05** | One failure does not stop the rest | Break one job | It is recorded `failed`, the others still run, and the command exits non-zero |
| **JOB-06** | Overlapping runs are declined | Start two at once | The second skips with "already running" |
| **JOB-07** | A crashed claim is reclaimed | Leave a job `running` with an old timestamp | Reclaimed, with a warning. One crash must not retire a job permanently. |
| **JOB-08** | Scans are dispatched fairly | `run_due_jobs --job detection.dispatch_due_scans --force` | Tenants ordered by how overdue they are, with a reason for each one skipped |
| **JOB-09** | Beat reads the same list **[L]** | Start `celery -A config beat` | The same 16 jobs. One definition, two runners. |

---

## 14. Bilingual and right-to-left

| ID | Case | Steps | Expected |
|---|---|---|---|
| **I18N-01** | Both dictionaries agree | Diff the key sets of `en.json` and `ar.json` | Identical. 1,665 keys. |
| **I18N-02** | Arabic lays out right-to-left | Open `/ar/console` | Mirrored, with no horizontal page scroll |
| **I18N-03** | Numerals keep their direction | Read any table of figures in Arabic | Latin numerals, read left to right inside right-to-left text |
| **I18N-04** | A domain reads correctly in Arabic | Read a case identifier on `/ar` | The host is not reversed |
| **I18N-05** | A punycode identifier shows both forms | Find an IDN case | Unicode and punycode, both shown |
| **I18N-06** | Refusals are bilingual | Trigger a refusal on `/ar` | The backend's own Arabic wording, not an English fallback |
| **I18N-07** | A table may scroll; a page may not | Narrow the window to 400px | Tables scroll sideways inside their own container; the page does not |

---

## 15. What cannot be tested on PythonAnywhere

Not failures. Record them as **not run**, with this as the reason.

| Cases | Why |
|---|---|
| **CAP-01 … CAP-04**, **REP-02** | Playwright needs a Chromium binary. There is none, and none can be installed. Reports store HTML under the `pdf` format with an honest content type (REP-03 covers that). |
| **FEED-03 … FEED-10**, **CON-14** (live portion) | Free-tier outbound goes through a proxy allowlist; `dnspython` cannot reach UDP/53; the TLS inspector opens a raw socket to 443. A paid tier lifts the first restriction only. |
| **ISO-06**, and the 4 skipped unit tests | PostgreSQL row-level security. PythonAnywhere issues one database role, so the layer-2 control cannot exist there. Isolation rests entirely on the application-layer scoping — which is the same code the suite exercises, but a passing suite does not prove a policy that is not installed. |
| **JOB-09** | No long-running scheduler process. `run_due_jobs` from Scheduled Tasks covers the same list (JOB-01 … JOB-08). |

**LLM-\*** and **MAIL-\*** *do* run there on a paid tier: they need outbound
HTTPS and nothing else.

---

## 16. Known gaps — do not file these

Outstanding work, not defects. A tester who files them wastes a triage cycle.

| Gap | Where it shows |
|---|---|
| **The escalation decision link has no page** | ESC-09. `GET`/`POST /escalations/decide/{token}` both work and the email links to them; `/[locale]/escalations/decide/[token]` does not exist, and the link carries no locale so the proxy would 404 it. |
| **Two inert buttons on the audit screen** | "Export log" and "Download signed report" — no form, no action, no effect. |
| **The console tenant switcher is cosmetic** | It sets local state. No page reads it. Filter per screen instead. |
| **Both search boxes do nothing** | The console's ⌘K field and the portal's. No form, no handler. `POST /cases/search` exists and is wired elsewhere. |
| **Tables paginate over a truncated window** | Cases, findings, takedowns and audit sort, filter and count over at most the first 200–400 rows, and discard the server's real total. |
| **`/en/session-expired` is unreachable, and its inline reason is inverted** | Nothing redirects there; the subtitle and the inline box disagree about idle versus absolute. |
| **The portal has no notification centre** | `unreadNotifications` is fetched and no bell is drawn. In-app notifications are console-only. |
| **Rejected drafts are fetched and never rendered** | The review queue has no group for them. |
| **`GET /detection/workers` invents six worker classes** | The operations and health screens read it. Queue depths other than the live one are not measured. |
| **`GET /platform/settings` claims a hardened capture container** | `adapters/capture/live.py` says there is none. |
| **~60 UI strings bypass the dictionary** | Inline `locale === "ar" ? … : …`, including client-facing ones on `/portal/assets`; the takedown channel labels on the case screen are English-only. |
| **MFA is off** | `MFA_ENABLED=False` in `dev.py`. The TOTP challenge, enrolment, recovery codes and the per-tenant floor are all built and tested, and unreachable while it is off. `base.py` defaults it on, so a deployment does not inherit this. |
| **Presidio is not installed** | Unstructured person names are not redacted before a prompt leaves the process (LLM-09). Patterns are. |
| **No visual similarity beyond pHash** | Stage 1 feeds the scoring engine. CLIP embeddings and LLM vision do not exist. |
| **Social coverage is partial by construction, not by omission** | Only YouTube and the Apple App Store offer a public search by name. Facebook, TikTok, LinkedIn and Google Play are reachable only through a scoped web search; Instagram and X need their own credentials, and Meta business verification takes four to eight weeks and can be refused (RISK-02). The capability matrix reports this per platform — do not file a platform the matrix already says is not covered. |
| **Marketplaces have a playbook kind and no takedown path** | `PlaybookKind.MARKETPLACE` exists and the hosts to search are configuration. Nothing routes a marketplace takedown, and no playbook is seeded for one. |
| **The takedown `api` channel still has no transport** | A Meta IP-reporting submission is a tracked manual lodging, like `web_form_manual`. The state machine is real; the delivery is not. |
| **No `.env.example`, no deployment runbook** | Configuration has to be read out of `config/settings/base.py`. |
| **Four write endpoints have no caller** | `POST /escalations/contacts/{tenant_id}` (contacts are readable and not editable), `POST /audit/integrity/run` (runnable only from the scheduler), `DELETE /me/mfa-devices/{id}`, and `POST /assets/discover`. |

---

## 17. Results sheet

One row per case. A case with no result is a case that was not run, which is
not the same as a pass.

```
ID       Env   Run by        Date        Result   Notes / defect ref
------   ---   -----------   ---------   ------   ------------------------
S-01     dev                             PASS     645 passed, 4 skipped
S-02     dev                             PASS
…
REG-01   dev                             PASS
REG-02   dev                             PASS     no User, no Tenant — Registration only
…
```

### Sign-off

```
Functional acceptance      ____________________   Date __________
Security review            ____________________   Date __________
Operator sign-off          ____________________   Date __________
```

---

*End of Test Runbook v1.0.*
