# Wiring status

What is connected between the frontend and the API, what is not, and the
conventions anything new has to follow. Written to be picked up cold.

Regenerate the endpoint counts rather than trusting the ones below:

```bash
python docs/wiring_audit.py        # from the repo root
```

It reads every non-GET operation out of the routers and every path the
`"use server"` modules post to, and prints them side by side. The numbers in
this file were true at the commit that last touched it.

---

## Where things stand

**Reads: complete.** `frontend/src/lib/data.ts` is 100% API-backed. There are
no mock modules left — `src/lib/mock/` is gone, and any instruction to edit
it is out of date.

**Writes: 48 of 92 mutating endpoints**, covering four slices:

| Slice | State |
|---|---|
| Authentication, MFA, invitations | done |
| Case & takedown lifecycle | done |
| Account (profile, password, sessions, notifications) + portal writes | done |
| Admin & tenancy (onboarding, configuration, quotas, users) | done |
| Assets | **not started** |
| Integrations & settings | **not started** |
| Reports | **not started** |
| Detection triggers | **not started** |
| Notifications (read/poll/test) | **not started** |
| Agents (triage, investigate, proposal review) | **not started** |
| Scoring rules | **not started** |

No screen claims to be inert any more: `common.unsavedHint` — "This is a
demonstration build… nothing here saves" — has been removed from the
codebase. If you add a control that does not work, say *why* in words on the
screen; do not reintroduce a blanket disclaimer.

---

## The write-path convention

Read these four files before adding an action. Everything below is already
implemented in them; the point is not to invent a second way.

| File | What it owns |
|---|---|
| `frontend/src/lib/formResult.ts` | `localeOf`, `safeBack`, `failure`, `refuse`, `errorMessage`, `swapLocale` |
| `frontend/src/components/domain/formShell.tsx` | `ActionButton`, `ActionLink`, `Panel`, `Submit`, `Context`, `Reason` |
| `frontend/src/lib/caseActions.ts` | the shape every action module copies |
| `frontend/src/components/domain/actions.tsx` | the shape every panel copies |

**The shape.** Every mutation is a plain `<form action={serverAction}>`
posting to a `"use server"` module. No client state, no fetch in a click
handler, so it survives a reload and works with scripting off.

- A decision complete in itself (approve, submit, assign to me) is an
  `ActionButton`: a one-control form.
- A decision needing words (a reason, a password, a rewritten message) is a
  panel opened by `?act=…` in the URL. The server renders it; submitting
  posts it. The URL *is* the panel state, so panels are linkable and a
  refusal reopens the one it came from.
- Failures redirect carrying `?error=&m=&mAr=` — the backend's own wording in
  both languages — plus `&act=` to reopen the panel. `errorMessage()` reads
  them back.
- `return` travels in a hidden field and is checked against a path allowlist
  in `safeBack`. A `return` taken as given is an open redirect.
- Each action ends in `redirect()`. No `refresh()` is needed: a redirect from
  an action streams the destination's RSC payload freshly rendered.

**Two traps that have already bitten.**

1. Every form carries a hidden `locale` naming the submitting page.
   `FormData.get` returns the *first* input of a name, so a form field also
   called `locale` is never read. The profile form's language field is
   `preferredLocale` for this reason.
2. django-ninja filters responses through the declared schema and silently
   drops keys the schema does not name. Adding a key to a `*_out` dict is
   half the job — add it to the `Schema` too, and test over the wire rather
   than by calling the serialiser.

**Authorisation is never the control.** `disabled`, a missing button and a
hidden panel are presentation. Every endpoint re-checks role, capability,
four-eyes and the state machine on the call (FR-RBAC-02). Where a control is
drawn disabled, the reason is stated in words.

---

## Backend changes made to serve the frontend

These exist because a screen needed them; they are not frontend concerns
leaking into the API.

- `apps/cases/services.permitted_transitions()` → `stateOptions` on the case
  payload. The case screen draws exactly the legal moves instead of keeping
  a copy of `TRANSITIONS` in TypeScript.
- `apps/tenancy/services.permitted_lifecycles()` → `lifecycleOptions` on the
  tenant payload, for the same reason (FR-TEN-05).
- `apps/accounts/services.assert_password_allowed()` — applies
  `AUTH_PASSWORD_VALIDATORS` on change, reset and invitation-accept. The
  settings block previously governed nothing but `createsuperuser`.
- `apps/accounts/services.reissue_recovery_codes()` + `POST /me/recovery-codes`
  — codes are spent one at a time and an operator may not disable MFA to get
  more (NFR-SEC-04).
- `invite_user` now creates the person, not just a token; `accept_invitation`
  activates that row; `POST /auth/accept-invitation` exposes it; both go
  through `start_session` so an operator still lands on MFA enrolment.

---

## Deliberately not wired

Not oversights. Changing any of these back needs a reason.

- **`console/settings`** — session lifetimes, retention, the MFA floor, mail
  transport and capture concurrency are read from `django.conf.settings`.
  There is no write endpoint by design; a session policy lowerable from a web
  page is not a policy. The screen shows locked read-outs saying where the
  value comes from. The one live control is mailbox re-verification.
- **Master key rotation on `console/settings`** — a management command with a
  tested rollback. The API rotates per tenant, not platform-wide.
- **Portal report recipients** — `cc_list.manage` is super_admin/operator_admin
  only, so a client_admin's Edit button would be refused on every press. Shown
  read-only with "your account manager maintains these lists".
- **Asset enable/cadence on the tenant screen** — belongs to the assets slice.
  Shown as a status pill, not a switch.
- **`POST /platform/seed-defaults`**, `escalations/expire-due`,
  `notifications/poll`, `detection/feeds/{feed}/ingest` — scheduled or
  operational jobs, not user actions. Leave them to the runner.
- **`DELETE /me/mfa-devices/{id}`** — the only `/me` endpoint with no caller.
  `TwoFactorSetting` offers "turn off" (`/me/mfa/disable`) rather than
  per-device removal; wire it when the UI offers more than one device.

---

## What each remaining slice needs

Endpoints are grouped the way the screens group them. Each line is a control
that exists on a screen today and does nothing, unless marked otherwise.

### Assets — `console/assets`, `portal/assets`, `console/admin/[tenantId]`
```
POST   /assets                                   add a monitored asset
PATCH  /assets/{id}                              rename, retype, enable/disable
DELETE /assets/{id}
POST   /assets/cadence                           per-tenant / per-type override
POST   /assets/allowlist                         suppress a known-good match
DELETE /assets/allowlist/{id}
POST   /assets/suppressions/{id}/lift            undo a false-positive suppression
POST   /assets/discovered/{id}/classify          the portal's "needs you" queue
POST   /assets/discover                          operational trigger
```
Note: the tenant admin screen's asset table turns read-only switches back into
controls once this lands.

### Integrations & settings — `console/integrations/*`
```
POST   /integrations/keys                        issue an API key (show once)
DELETE /integrations/keys/{id}
POST   /integrations/webhooks
PATCH  /integrations/webhooks/{id}
POST   /integrations/webhooks/retry
POST   /integrations/cef/{tenant_id}             SIEM forwarding config
PUT    /notifications/cc-lists/{tenant_id}       operator-side distribution lists
POST   /notifications/test                       send yourself one
```
The API-key issue flow needs the show-once treatment already used for recovery
codes (`security.ts`, httpOnly cookie) — a key is a standing credential and
must not travel in a query string the way an invitation link does.

### Reports — `console/reports`, `console/admin/templates`
```
POST   /reports/generate
POST   /reports/{id}/publish
POST   /reports/templates
POST   /reports/templates/{id}/versions
POST   /reports/templates/{id}/assign
```
An issued report is immutable and is never re-sent; the portal already says
so, and publish must not contradict it.

### Agents — `console/cases/[id]` (AI analysis tab)
```
POST   /agents/invocations/{id}/review           Accept / Reject a proposal
POST   /agents/triage
POST   /agents/investigate
```
The Accept/Reject buttons at `components/domain/evidence.tsx:422`
(`caseDetail.acceptProposal` / `rejectProposal`) are the inert pair most
visible in a demo — they sit on the case screen's AI analysis tab.

### Scoring — `console/admin/scoring`
```
PATCH  /scoring/rules/{id}
POST   /scoring/simulate                         no control exists yet
```
Simulate wants a panel showing the score before and after, not a toast.

### Notifications — `console/notifications`
```
POST   /notifications/read                       mark read
POST   /notifications/messages/{id}/resolve      already wired, from the review queue
```

### Detection — `console/operations`
```
POST   /detection/scans                          run a scan now
POST   /detection/recapture                      re-capture evidence for a case
```

### Takedown playbooks — `console/admin/playbooks`
```
POST   /takedowns/playbooks
PATCH  /takedowns/playbooks/{id}
POST   /takedowns/playbooks/recompute            refresh the 90-day removal rates
```

### Cases, remaining
```
POST   /cases/bulk                               bulk assign / transition
POST   /cases/search                             saved searches
```

---

## Running it locally

```bash
# backend
cd backend && .venv/Scripts/python.exe manage.py runserver        # :8000
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q        # 307 passing
cd backend && .venv/Scripts/python.exe -m ruff check apps/ tests/

# frontend
cd frontend && npm run dev                                        # :3000
cd frontend && npx tsc --noEmit && npx eslint src/
```

**Dev auth bypass.** `frontend/.env.local` sets
`NEXT_PUBLIC_DEV_AUTH_BYPASS=1` and a per-surface identity, so no sign-in is
needed while developing. The console identity defaults to an approver, who
does **not** hold `tenant.manage` — set
`NEXT_PUBLIC_DEV_AUTH_CONSOLE_USER=tariq` (super_admin) or `maha`
(operator_admin) and restart `npm run dev` to reach the admin screens.
Operators: `layla omar noura faisal maha tariq`. Portal:
`hessa yousef badr abeer`. Seeded password is in
`backend/apps/common/management/commands/seed_demo.py`.

Signing in for real mints a session cookie that **overrides** the bypass, and
a tenant session will bounce you out of the console. Sign out to get the dev
identity back.

`manage.py seed_demo` resets the demo data.

## Still outstanding, unrelated to wiring

- `frontend/src/lib/format.ts` pins `NOW` to a fixed timestamp so relative
  ages stay stable during a presentation. Swap it for `Date.now()` before any
  real deployment.
- No TanStack Query. Nothing on the client fetches — every read is a server
  component. Add it only if a screen needs client-side revalidation.
