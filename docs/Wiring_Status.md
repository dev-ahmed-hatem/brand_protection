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

**Writes: 84 of 94 non-GET endpoints**, covering thirteen slices. Every
slice is now wired; what remains is listed under "Still unwired" below
and is four endpoints, not a slice:

| Slice | State |
|---|---|
| Authentication, MFA, invitations | done |
| Case & takedown lifecycle | done |
| Account (profile, password, sessions, notifications) + portal writes | done |
| Admin & tenancy (onboarding, configuration, quotas, users) | done |
| Assets, allowlist, suppressions, discovered inventory | done |
| Agents (triage, investigate, proposal review) | done |
| Integrations, SIEM, distribution lists, test notification | done |
| Reports, templates, downloads | done |
| Scoring rules and simulation | done |
| Detection triggers (scan, re-capture) | done |
| Takedown playbooks | done |
| Cases (bulk, export, search assistant) | done |
| Notifications (mark read) | done |

The endpoint count went from 92 to 93 because the assets slice added one:
`POST /portal/assets/discovered/{id}/classify`. See below for why a second
endpoint for the same act is not duplication. The agents slice added none —
all three endpoints already existed and had nothing calling them, and
neither did the reports slice or the detection one.

The detection slice added a *read* instead: `GET /detection/scans/{id}`,
because the outcome of a manual scan is a run id in the URL and the page has
to be able to ask what that run did. It also removed two controls — see that
slice below. The playbooks slice added a read too,
`GET /takedowns/playbooks/placeholders`, for the same kind of reason: the
editor has to offer exactly the placeholder names the renderer substitutes,
and a copy of that list in TypeScript is a copy that drifts.

The count went from 93 to 94 in the cases slice without an endpoint being
added: `GET /findings/export` became `POST /findings/export`, so an endpoint
the audit script had never counted — a GET is not a write, whatever it does
— became one it does. That is the whole reason the change was made; see
below.

The count is of non-GET endpoints, which is not the same as the number of
controls wired. The reports slice moved it by five while connecting eight,
because the three download links are GETs that return a file and a server
action cannot hand a browser one — they are `<a download>` through the
same-origin API proxy. The scoring slice moved it by two, one of which is a
POST that writes nothing: `POST /scoring/simulate` asks the engine to score a
hypothetical, so its caller is a read in `data.ts` rather than an action. The
audit script scans both and names the module in its source column, which is
how you tell the two kinds apart.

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
- `asset.classify_own` in `apps/accounts/permissions.py`, and
  `POST /portal/assets/discovered/{id}/classify` to go with it. The operator
  endpoint for the same act requires `asset.configure`, which no tenant user
  holds, so the portal control FR-POR-06 asks for would have been refused on
  every press. See "A second classify endpoint" below.
- `apps/reporting/services.publication_of()` → `publishedAt`,
  `recipientCount`, `ccCount`, `deliveryStatus`, `deliveryError` and
  `deliverySandbox` on the report payload, read off the `Message` row
  publication already writes. Without them the console could not tell a
  report that had been sent from one that had not, and "an issued report is
  never re-sent" would have been a sentence rather than a behaviour. See
  "Publication has three states, not two" below.
- `apps/detection/tasks.exclusive()`, and both detection triggers taking
  the scheduler's own per-tenant lock through it. The manual endpoints did
  not take it, so "run now" during a scheduled pass ran a second pass beside
  the first. That does not duplicate cases — `open_or_update_case` is
  idempotent on identity — it doubles the `detections` count on every case
  both passes see, which is a number a client reads in a report.
- `apps/detection/services.MANUAL_PERMUTATION_CAP`, and `run_scan` refusing a
  stopped client with a `Conflict` rather than a `ValueError`. Both are about
  the one path that reaches them: see "Four things found by wiring it" below.
- `finished_at` on `ScanRunOut`, and `GET /detection/scans/{id}`. The first is
  the django-ninja trap in its pure form — `scan_run_out` had always built the
  key and the schema had always dropped it. The second exists because a manual
  scan's result is a link.
- An audit record on `recapture_open_cases`. A scan leaves `scan.completed`
  behind it; this left nothing, which made the one collection act an operator
  triggers by hand the only one with no account of itself.
- `PlaybookPatchIn` in `apps/takedown/api.py`, and `upsert_playbook` applying
  only the fields a caller named. `PlaybookIn` served both verbs, so a PATCH
  was a full replace wearing the wrong name — see "A PATCH that was a full
  replace" below. The audit record naming the fields that moved follows from
  the same change.
- `apps/takedown.services.assert_playbook_coherent()`, `PLAYBOOK_DAY_LIMIT`
  and `TEMPLATE_PLACEHOLDERS`, with `GET /takedowns/playbooks/placeholders`
  to serve the last of those to the editor. `choices` is checked by a Django
  form and by neither `save()` nor django-ninja, so three fields on this
  model accepted any string — one of which crashed the screen that renders
  it. An email destination is now judged against the use it is put to, and a
  template may only name placeholders the renderer fills.
- `escalation_path_ar` on the playbook input schema. On the model, served,
  rendered by the Arabic screen, and unsettable through the API.
- `appliesToAll`, `outcomesAsOf`, `expectedResponseDays` and the four
  templates on `playbook_out`. The first carries the distinction that
  `applies_to_types` destroys by resolving "any" into every abuse type; the
  second is what makes a recomputation that changed nothing distinguishable
  from a press that did nothing.
- An audit record on `recompute_outcomes`. The same figures also move
  incrementally as takedowns resolve, so a change in them had two possible
  causes and no way to tell them apart.
- `POST /findings/export` in place of the GET, with `ExportIn` carrying the
  case list's own filter vocabulary. The verb was wrong — queueing an export
  creates a row, spends a worker and writes a `data_access` audit record, and
  as a GET it did all three on being fetched. The filters are the second
  half: `perform_export` had always read `severities` and `states` out of the
  stored filter and the endpoint had never put them there, so an export taken
  from a filtered view quietly contained everything.
- `apps/scoring.services.WEIGHT_LIMIT`, and `Body(...)` plus per-field
  coercion on `POST /scoring/simulate`. The simulate endpoint had never been
  called and did not work: django-ninja read its bare `dict` parameter as
  query parameters, and the payload was splatted into a dataclass that does
  not coerce. See "Three things found by wiring it" below.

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
- **`POST /platform/seed-defaults`**, `escalations/expire-due`,
  `notifications/poll`, `detection/feeds/{feed}/ingest` — scheduled or
  operational jobs, not user actions. Leave them to the runner.
- **`POST /public/cases/{ref}/confirm-remediation`** — the API-key machine
  surface (FR-API-03), for a client automating its own confirmation. It is
  not reachable from the console by design: the console's own confirmation
  is `POST /portal/cases/{id}/confirm-remediation`, session authenticated,
  and already wired.
- **`DELETE /me/mfa-devices/{id}`** — the only `/me` endpoint with no caller.
  `TwoFactorSetting` offers "turn off" (`/me/mfa/disable`) rather than
  per-device removal; wire it when the UI offers more than one device.

---

## The integrations slice, as built

`frontend/src/lib/integrationActions.ts` and
`components/domain/integrationForms.tsx`, plus one action in
`platformActions.ts`. Five screens carry it: `console/integrations/api-keys`,
`console/integrations/webhooks`, `console/integrations` (the registry),
`console/admin/[tenantId]` (SIEM targets) and `console/admin/templates`
(distribution lists). The test notification sits on `console/settings`,
where `platformActions.ts` said the rest of this slice would land.

**A secret is shown once and never travels in a URL.** Issuing a key or an
endpoint returns a credential the server cannot produce again — it keeps a
keyed hash and a display prefix. That secret reaches the screen through a
short-lived httpOnly cookie (`bp_issued_credential`, 15 minutes), exactly as
recovery codes do in `security.ts`, and for the same reason: a query string
is written to browser history, to the next request's referrer and to every
proxy log in between. An invitation link may travel that way because it is
single-use and expires; a standing credential may not. The action redirects
to `?act=issued`, the panel reads the cookie, and acknowledging deletes it —
after which that URL renders nothing, which is the truth of the situation.

The webhook panel shows the signing secret together with `X-BP-Signature`,
`X-BP-Timestamp` and the signed material. Handing an integrator a secret and
leaving them to discover what it signs is how they end up checking the
digest and not the timestamp, which accepts a captured delivery for ever.

**Four things are not obvious from the endpoints.**

1. **Retry is a sweep, not a replay.** `POST /integrations/webhooks/retry`
   takes no endpoint id: it re-attempts every delivery whose backoff has
   elapsed, across all endpoints, capped at 200. The old screen had a
   "Replay" button inside an endpoint's row, which said something the
   endpoint does not do. It is now one control over the delivery log, with
   the scope written next to it.
2. **Resuming an endpoint is a repair.** `PATCH` to `active` clears
   `consecutive_failures` server-side, so a `failing` endpoint offers Resume
   rather than Pause: the marker means the receiver was refusing, and the
   act after fixing it is to put the endpoint back. Leaving the count would
   trip it again on the first flake.
3. **A key expiry is end-of-day.** The panel offers a date; the column is a
   timestamp. The action sends `T23:59:59Z`. Sent as a bare date it would
   land at midnight at the *start* of the chosen day, and a key meant to
   last until the 31st would stop working on the 30th.
4. **SIEM targets are per-tenant**, so they live on the screen where a
   client is configured rather than on the cross-tenant registry — the same
   reasoning that kept the asset controls off a second cross-tenant screen.
   `listCefTargets(tenantId)` is new in `data.ts` and takes the tenant
   rather than defaulting to all of them: there is no pooled view of these,
   because a collector belongs to a client.

**Distribution lists are the operator half of a split already documented.**
`cc_list.manage` is super_admin and operator_admin, which is why the portal
shows the same lists read-only with "your account manager maintains these".
The panel takes one textarea per list — these get pasted from an email
thread, so commas, semicolons and newlines all separate — and the action
refuses an entry that is not an address. The check is deliberately crude: an
`@` with something either side and no spaces. Anything stricter rejects
addresses that are legal and in use; anything looser lets a trailing comma
become a recipient, and that fails silently at send time, a month later, to
a client who did not get their report.

**The test notification takes no recipient**, and that is the design. One
that could be aimed elsewhere is a way to send mail from this platform to an
arbitrary address with none of the controls the real ones carry. It is
`operations.view` rather than super_admin: checking that your own alerts
reach you is not an administrative privilege. It proves more than it looks
like it does — `notify` writes the in-app row *and* sends through the same
transport a takedown goes out on, so a notification that reaches the bell
and not the inbox has located the fault.

### Four dead controls removed, with the reason left on the screen

Not oversights found and quietly deleted — each had no endpoint and could
never have had one, so the screen now says so instead of drawing a button.

- **Webhook row "Test"** — there is no test delivery, and there should not
  be: a synthetic ping proves the receiver answers, not that a real delivery
  is signed, routed and accepted. The delivery log is the evidence.
- **Connector "Configure" / "Test" / "Retry"** on the registry — those rows
  report adapter health, which is read from each adapter. A connector is
  configured by the environment the platform runs in. The row now shows the
  implementation in force (`adapters.llm.mock.MockLLMProvider`), which is
  also what stops a green dashboard implying a live integration.
- **SSO "Configure"** — an M3 capability that is not built.
- **"View schema"** — the schema is real and the API serves it at
  `/api/v1/docs`; naming the path beats a control this screen cannot route
  to, and it is what an integrator puts in their own tooling anyway.

### Two things found by wiring these

**`POST /notifications/test` raised `AttributeError` for every operator.**
`apps/comms/api.py` reached for `Tenant.unsafe` to borrow a tenant for
attribution — an operator has none of their own and `Notification` is
tenant-scoped. But `Tenant` is the root of the isolation hierarchy rather
than a row inside it, so it is an ordinary model with one manager and
`Tenant.unsafe` has never existed. The line could not have run. It is now
`Tenant.objects.order_by("created_at").first()`, ordered so the same
operator gets the same attribution every time rather than whichever row the
database happened to return
(`test_a_test_notification_goes_to_the_caller_and_nobody_else`).

**The webhook status pill read "Pause".** It was labelled with
`common.pause`, the imperative on the button, because nothing could ever be
paused while the control did nothing. `common.paused` now exists.

### Tested over the wire

Thirteen cases in `tests/test_api_contract.py`: the secret present on create
and absent from every later read, an unknown scope refused by name, the
end-of-day expiry stored as that instant, a revoked key still listed, a
plaintext endpoint refused with `messageAr` as well as `message`, resume
clearing the failure count, a CEF target visible to its own tenant and not
another's, `PUT` on a distribution list replacing rather than appending, and
`integration.manage` / `cc_list.manage` refusing an analyst whatever the
screen drew.

## The agents slice, as built

`frontend/src/lib/agentActions.ts`, `RejectProposalPanel` in
`components/domain/actions.tsx`, and the controls in `AgentPanel`
(`components/domain/evidence.tsx`). One screen carries all of it: the AI
analysis tab of `console/cases/[id]`.

**Accepting agrees; it does not apply.** This is the whole shape of the
slice. FR-AI makes agents reasoning-only — the application acts, the model
proposes — so Accept records that an analyst read the proposal and agreed
with it, and changes nothing else. The case's severity after an accepted
triage proposal is the severity it had before. Changing it is "Override
severity", a separate act with its own mandatory reason. Fusing the two into
one button would have been the obvious convenience and would have left the
case history unable to say whether the analyst or the model decided, which
is exactly what FR-AUD-05 exists to prevent.

**Accept and Reject are deliberately asymmetric.** Accept is an
`ActionButton` — agreement needs no words, and a note field nobody fills
teaches people to skip note fields. Reject opens a panel with a mandatory
note, because the note *is* the product: a rejection feeds the evaluation
set (FR-AI-12), and "rejected" alone tells the golden-dataset maintainer
nothing. The endpoint accepts an empty note quite happily, so the refusal is
the action's own — one of the few local refusals, alongside the password
confirmation in `auth.ts`.

The note is internal. `Reason` grew an optional `hint` for this: its default
says the text is readable in the client report, which is true of a case
closure and false of this, and the kind of false that changes what somebody
writes.

**An invocation that produced nothing is still a row.** `outcome` is on the
payload: `ok`, `schema_invalid`, `unavailable`, `budget_exceeded`. Anything
but `ok` means there is no proposal, so the card draws no review controls
and states which of the three happened — and states in the same breath that
detection, scoring and reporting were unaffected. FR-AI-10 wants the gap
visible in the console rather than inferred from an absence, and "the agent
failed" reads as "the platform failed" unless the card says otherwise.

That is also why running an agent by hand has no failure path. An
unreachable provider is a successful press that records a gap; refusing the
form would report the wrong thing failing and would leave the recorded row
unmentioned.

**`?id=` arrives on the case screen.** A case can carry several agent runs,
so the reject panel is the first on this screen opened from a row rather
than from a single control. It renders above the tab strip like every other
panel here — nothing moved — but `?id=` naming a run also seeds the tab
strip's initial tab to the agents tab, through a new optional `initial` prop
on `Tabs`. Without it, a panel link opened cold asks what was wrong with an
output the reader cannot see.

The two run actions reuse the same key: they redirect to `?id=<the new run>`
rather than to the bare case URL, so pressing "Run triage" leaves you
looking at what it said instead of back on the overview tab.

**`agent_output.review` is super_admin, analyst and approver.** The console
default dev identity is an approver, so the controls are live without
changing `NEXT_PUBLIC_DEV_AUTH_CONSOLE_USER`. operator_admin does *not* hold
it, and for that role the buttons are drawn disabled with the capability
named — presentation, as always; the endpoint refuses the post regardless
(`test_operator_admin_may_not_review_agent_output`).

### Tested over the wire

`tests/test_api_contract.py`, eight cases. The service layer was already
covered in `test_agents.py`; what was not was the layer the console talks
to — `reviewedBy`, `reviewNote`, `outcome` and `synthetic` arriving in the
casing the card reads them in, the second-decision conflict carrying
`messageAr` as well as `message` (the Accept button's failure redirect
renders whichever matches the submitted language), and the budget-exhausted
run coming back with `outcome: budget_exceeded` and no proposal.

## The assets slice, as built

`frontend/src/lib/assetActions.ts` and
`frontend/src/components/domain/assetForms.tsx`. Three screens carry it:
`console/admin/[tenantId]` (assets, cadence, allowlist, discovered
inventory), `console/operations` (suppressions) and `portal/assets`
(the client's own classification).

There is no `console/assets` route. The earlier plan named one; the asset
controls belong on the screen where a client is configured, and a second
cross-tenant asset screen would have had no question it answered that the
tenant screen does not.

**Four things here are not obvious from the endpoints.**

1. **Deactivating is not deleting, and the switch says so.** `DELETE
   /assets/{id}` deactivates — the verb is HTTP's, not the outcome's —
   because findings reference the asset that produced them and a case with
   no origin cannot be explained to a client or an auditor. The row control
   is therefore a switch posting `isActive`, and the `DELETE` route sits
   behind "Stop monitoring" in the edit panel with the reason written next
   to it.
2. **An asset's value is not editable.** The asset *is* the identity its
   findings were raised against, so the panel shows the value as a read-out.
   The endpoint accepts no such field either.
3. **Blank is a real value for the two overrides.** Cadence and severity
   floor are always posted, empty included, because empty is what clears an
   override. A form that skipped empty fields could never put an asset back
   on inherit. Everything else is posted only when filled, so the field-level
   audit (FR-AST-07) records what actually moved.
4. **Cadence is never computed in TypeScript.** FR-SCH-02 resolves through
   four levels server-side and the payload names the level that won
   (`cadenceSource`). The screens render that; a second implementation would
   eventually disagree with the first.

### A second classify endpoint, deliberately

`POST /assets/discovered/{id}/classify` requires `asset.configure`, which is
super_admin and operator_admin only. FR-EASM-03 and FR-POR-06 both put the
classification decision with the *client* as well — and rightly: only they
know whether a subdomain on their own certificate is theirs. A client_admin
pressing the portal's own button would have been refused on every press, the
same trap the portal report recipients avoided by going read-only.

So the portal has `POST /portal/assets/discovered/{id}/classify`, scoped to
the session like every other portal write, under a new capability:

- **`asset.classify_own`** — super_admin, operator_admin, client_admin. Not a
  row in specification §3.3. "Configure assets & scan cadence" there is the
  operator's act: what we monitor and how often. This is the narrower one:
  saying whether a host *we* discovered is yours. A client_viewer does not
  hold it, matching the matrix's treatment of `remediation.confirm` — reading
  the inventory and changing it are different rights.

Confirming is the moment the host joins the allowlist (AC-M2-05), which is
what makes the classification work worth doing and is why both screens say so
rather than labelling the control and leaving it at that.

### Still not wired, in this slice

- **`POST /assets/discover`** — a passive sweep, scheduled or operational
  rather than a user action. Same reasoning as `detection/feeds/{feed}/ingest`
  below: left to the runner.

## The reports slice, as built

`frontend/src/lib/reportActions.ts` and
`frontend/src/components/domain/reportForms.tsx`. Four screens carry it:
`console/reports` (generate, inspect, send, download),
`console/admin/templates` (create, publish a version, assign),
`portal/reports` (download) and `console/operations` (export download).

**Nothing in this slice edits anything, and that is the whole shape of it.**
An issued report is immutable; a template version is immutable; a correction
to either is a new one with the old one still retrievable (AC-M1-07). So
there are four verbs — generate, send, create a template, publish a version
— and every one of them creates. Where that leaves a control absent, the
screen says why in words instead of drawing a button that would be refused:
no Edit on a template, no Re-send on a report that went out.

**The report's name is the versioning key, not a label.** Generating with a
name the client already has issues v2 of *that* report and supersedes v1; a
different name starts a new series. The old screen had the name hard-coded
to `Bank Al-Noor_2026-11_v2`, which hid the one thing about the field that
matters. It is now a free-text input with a `<datalist>` of the client's
existing report names — plain HTML, no script — so correcting last month's
report is a choice rather than an accident of typing.

**The period is two dates, and the template select is gone.** The preset
month-or-quarter dropdown could not be expanded without script, and a
calendar in TypeScript would be a second one to disagree with the server's;
two date inputs are what the endpoint takes, and they also expose the
arbitrary period the preset list hid. The template dropdown offered a choice
`GenerateIn` does not accept at all: which template renders a report is
resolved server-side from the client's assignment, and the issued report
records the version that produced it. The screen says that in a sentence and
links to where assignment lives.

**Formats and the agent are real controls now.** `formats` and `useAgent`
were always on the endpoint and were never on the screen. One format at
least is required, refused locally — a report with no artefact is a row
nobody can read, and the endpoint's three-format default would have produced
everything rather than the nothing that was asked for. `useAgent` off is a
genuine choice; with it on, FR-AI still holds — the agent drafts prose and
changes no severity, metric or case, and an unreachable provider still
issues the report with the deterministic summary in its place.

### Publication has three states, not two

This is the part the slice is really about, and it is why a backend change
was needed. The doc's own constraint was *an issued report is never
re-sent*, and nothing on the payload said whether one had been. So:

- **Never sent** — the control, with who it goes to stated beside it.
- **Sent** — no control at all, and a line saying when and to how many.
- **Sent, not delivered** — the control again, labelled as a retry, with the
  transport's own error. Nothing arrived, so nothing is being re-sent.

`publishedAt`, `recipientCount`, `ccCount`, `deliveryStatus`,
`deliveryError` and `deliverySandbox` are on `report_out`, read off the
`Message` row that publication already writes rather than from a new flag.
There was no second record to keep in step, and "has this been sent, to how
many, and did it arrive" is a question the correspondence itself answers.
`publication_of()` reads `messages.all()` so a prefetching caller spends no
query per row — with one trap, written on the function: a caller that has
just *written* a message is holding a cache from before the write and has to
re-read. The publish endpoint does, and the first version of it did not,
which is exactly how the response came back saying the report had never been
sent.

**Publishing takes no recipient list, though the endpoint accepts one.** The
recipients are the client's own active portal users plus the cc/bcc
configured for that report type — both decided elsewhere, deliberately. A
free-text address field would be a way to send a client's findings anywhere
with none of the controls those lists carry, which is the same reasoning
that leaves `POST /notifications/test` with no recipient field.

### Downloads are links, because a server action cannot hand you a file

Eight inert format buttons across three screens are now `<a download>`
through the same-origin API proxy. `GET /reports/{id}/download/{fmt}`
verifies the artefact against the hash it was issued with before writing a
byte, so a download that works is itself a statement that the file is the
one that was issued — which is the claim the hash beside it is making, and
worth making twice. The export link on `console/operations` goes by
`downloadable` on the payload rather than `status === "ready"`: the link
expires against the server's clock, and a row read a minute ago may already
have lapsed.

`reportDownloadHref` and `exportDownloadHref` live in `lib/data.ts` with the
reads, not in an action module. They build a URL; they call nothing.

One development-only wrinkle: `src/proxy.ts` does not match `/api/`, so a
browser's direct GET to a download URL carries no `x-dev-as` header and the
backend's bypass answers as its own `DEV_AUTH_USER`. A portal download in
development is therefore attributed to the operator in the audit log. In
production the session cookie travels and it is whoever is signed in. The
alternative — matching `/api/` in the middleware — would break sign-in,
which has to stay reachable while signed out.

### The template card is the form

There is no Edit, because there is no PATCH for a template's content and
there should not be: changing which sections it carries means publishing a
new version, and reports already issued keep rendering from the version that
produced them. So the card itself is a `<form>` — tick the sections, name
the version, say what changed, publish.

The section list travels as the version's own JSON in a hidden field, with
the checkboxes deciding only `included`. The ids, both labels and the locked
flags are the server's; rebuilding them from the form would let the screen
invent a section the template does not have. The three locked sections —
cover, evidence manifest, methodology — are drawn as statements with no
checkbox, because `publish_version` forces them back on regardless and a
checkbox that could be cleared would be a control that lies.

Two smaller things on this screen. The status pill said **Issued**, which is
what a report is; a template is **published**, and the two words mean
different things everywhere else on the page. And the **Live preview** button
was removed rather than wired: there is no preview endpoint, rendering needs
a `ReportInstance` and a `ReportData`, and `templates.renderHint` already
says the part that was worth saying. A template's rendering is seen in the
report it produces, which the detail panel links to.

### Three backend changes, each because a screen needed it

- **A second publish is refused** (`Conflict`, both languages). The doc said
  an issued report is never re-sent; nothing enforced it. A failed delivery
  may still be retried — nothing arrived.
- **A draft template may not be assigned.** `template_for` only ever picks a
  published template, so an assigned draft records an intention the
  generator cannot act on. The screen claimed this already; now it is true
  of a management command and a shell too.
- **The publish audit record says what the transport did**, not what was
  intended. It read `sent to 4 recipient(s)` whether or not anything left,
  which is the kind of row that stops somebody chasing a report nobody got.

### Two more bugs underneath, found by wiring on top of them

Both pre-existing; neither is reporting-specific.

**A non-ASCII report name did not survive the download header.** Half the
reports in this product are named in Arabic. Put straight into
`filename="…"`, that name makes the whole header non-ASCII and Django
re-encodes the value as an RFC 2047 encoded word — correct for mail, and
wrong here, because no browser decodes one in this header. The file saved as
`=?utf-8?q?…?=`. Both download endpoints now emit RFC 6266: an ASCII
fallback plus `filename*=UTF-8''`.

**`<Meter>` defaults to `max = 1`.** Both call sites pass a 0-100 progress,
so any value at all drew a full bar, and the reports screen also fed the
same number to `fmtPct`, which multiplies by 100 — a report at 45% claimed
4,500%. Both now pass `max={100}` and a fraction respectively.

### Three bidi traps avoided, one of them twice

Counts are rendered as a label element beside a `<Num>`, never as one
interpolated string. `.num` sets `direction: ltr`, so an Arabic word inside
it is reordered — the same failure `<DateText>` exists to prevent for month
names. The first draft of this slice had `"Sent to {n} recipients, {cc}
copied"` and `"{n} versions published"` as single interpolated strings
inside `<Num>`; both are now `<span className="label">` + `<Num>` pairs with
a flex gap doing the separating, which also keeps the neutral characters out
of the bidi run. The dictionary has no pluralisation machinery and Arabic
plurals would need more than it has, so a label with a value beside it is
the right shape for this product regardless.

### Tested over the wire

`tests/test_api_contract.py`, thirteen cases. The service layer was already
covered in `test_quotas_evidence.py`; what was not was the layer the screens
read: the keys that decide what gets *drawn* (`publishedAt`,
`evidenceVerified`, `formats` being what was asked for rather than the
default three), the supersede chain as the detail panel renders it, a
download serving the artefact and refusing a format the report has not got,
the second publish refused with `messageAr` as well as `message`, an
approver who may generate and may not send, a locked section forced back on
when the post clears it, assignment replacing rather than appending, a draft
refused, and an Arabic report name surviving `Content-Disposition`.

## The scoring slice, as built

`frontend/src/lib/scoringActions.ts`, `frontend/src/lib/observation.ts` and
`frontend/src/components/domain/scoringForms.tsx`. One screen carries all of
it: `console/admin/scoring`.

The screen makes one claim — severity comes from a weighted rule engine whose
rules are *data*, editable with an audit record and no deployment, and no
model output ever sets one (FR-SCORE-02/03). Before this slice it asserted
that with a table of inert number fields. Now it shows it.

**There is no global Save, and there never could have been.** The screen had
one, next to twenty-four live weight inputs and twenty-four toggles. A single
button cannot collect twenty-four rows without client state, and the endpoint
is per-rule anyway. Each decision is now its own press: the switch posts the
state it wants, and the weight is a panel. One rule, one audit record, one
thing to explain later.

**A weight is edited in a panel rather than in the row.** It is a
configuration change with an audit record and a real effect on everything
scored afterwards, so it gets the context needed to decide it: the
predicate's own code (`recent_registration` — what the catalogue health check
reports against and what somebody would grep for), what it applies to, the
floor it forces if it is mandatory, and the sentence people get wrong.

**That sentence is the point of the panel.** Changing a weight changes what
is scored *next*. Findings already scored keep their score and the factors
that explain them — `GET /scoring/explain/{case}` reads stored factors rather
than recomputing, so a case stays explicable in the terms it was actually
judged by. An operator reasonably expects the opposite, and discovering it
from a case that no longer explains itself is the wrong way to find out.

**A mandatory rule's switch is drawn on and inert**, with the reason in the
row's own badge. That is presentation; the endpoint refuses the post whatever
was drawn. Reweighting one is still allowed, because the floor is applied
after the arithmetic — whether a rule is in play and what it contributes are
different questions.

### A simulation is a URL

`POST /scoring/simulate` had no control at all, and the note here said it
wanted a panel showing the score before and after rather than a toast. It has
one, and the whole thing is built out of the query string:

- The form is `method="get"` posting to the same page. No action, no client
  state — the observation ends up in the URL and the page reads it back.
- Every factor in the result links to the rule that produced it, carrying
  `was=<score>`.
- The weight edit's `return` is that same URL, so saving re-runs the
  simulation against the new catalogue and renders `58 → 46`.

So the before-and-after is not a thing the screen remembers; it is a thing
the link carries. A simulation is pasteable into a message, survives a
reload, and works with scripting off.

**It is `?sim=1`, not `?act=simulate`.** `act` belongs to the write-path
convention and `safeBack` strips it from a returned-to URL — right when the
panel *is* the decision being made, and wrong here, where the simulation is
the view the decision was made from and has to survive it. The first version
used `act` and silently returned to the table after every save. A question is
not an action.

`observation.ts` holds the vocabulary: twenty-one fields in the seven groups
the engine's own rule catalogue uses, so a factor in the result can be found
in the form that produced it. Nothing in that file decides what a value
*means* — which rules fire, what each contributes and which floor wins are
all the engine's, and the panel renders what comes back.

Four engine fields are deliberately not offered. `clipScore` and
`visionScore` are the M2 stages of the similarity ladder and are floats with
no natural control; the shared-nameserver and shared-ASN fields are
correlations a person cannot usefully assert by hand. The rules that depend
on them therefore do not fire in a simulation, and the panel says so rather
than letting their absence read as a rule that failed to match.

### Three things found by wiring it

All three were sitting behind an endpoint nothing had ever called.

**`POST /scoring/simulate` did not work at all.** The parameter was annotated
`observation: dict`, and django-ninja resolves a bare `dict` as *query*
parameters — so every post answered `422` asking for a query field named
`observation`, whatever the body held. It is `Body(...)` now.

**It also trusted the shape of its input.** The payload was splatted straight
into the `Observation` dataclass, which does not coerce: `{"phashDistance":
"4"}` stored the string and the first comparison against it raised a
`TypeError`, i.e. a 500 for a malformed field. A form posts strings, so this
would have been the first thing the panel did. The endpoint now coerces per
field against the engine's declared types (`get_type_hints`, because the
module is under `from __future__ import annotations` and the raw field type
is the string `"int | None"`), and refuses a bad value by name in both
languages. Absent and empty values are dropped rather than coerced, so the
engine's own default applies — an unticked checkbox and an unfilled number
both mean "not observed", which is exactly what those defaults encode.

**A weight had no bound.** The score is clamped to 0–100, so a weight of 500
does not fail — it quietly pins every matching case to the maximum, and the
mistake surfaces weeks later as "why is everything critical". `WEIGHT_LIMIT`
is ±100 with the reason in the refusal. Negative weights stay legal, because
"redirects to the legitimate site" is a reason to score lower.

### A note on the audit script

`docs/wiring_audit.py` scanned only `"use server"` modules, which left
`POST /scoring/simulate` permanently red while being wired — it is a POST
that writes nothing, so its caller is a read in `data.ts`. The script now
scans every `lib/*.ts` and names the calling module, so the two kinds stay
distinguishable without one of them reading as unfinished.

### Tested over the wire

`tests/test_api_contract.py`, nine cases. The engine itself is exercised
through detection; what was not covered is the layer this screen talks to —
that simulate takes a body at all, that every factor carries the `ruleId`
that makes it a link, that a string `"4"` is a distance and `"near"` is a
`422` naming the field rather than a 500, that an empty observation scores
nothing rather than failing (it is the baseline the panel opens on), that an
unknown key is named in `ignoredKeys`, that a mandatory rule may be
reweighted but not disabled, that a weight of 500 is refused in both
languages, and that changing a weight leaves an already-scored case and its
stored factors exactly as they were.

The floor test is worth reading. At its seeded weight the credential-form
rule reaches `high` on the arithmetic alone, and the engine then reports no
floor — correctly, because nothing was overridden. So the test weights it
down to 1 first: the arithmetic lands under 60, the severity is still `high`,
and `floorFrom` names the rule that did it. That is the property FR-SCORE-04
is actually asking for.

## The detection slice, as built

`frontend/src/lib/detectionActions.ts` and
`components/domain/detectionForms.tsx`. One screen carries it:
`console/operations`. Two endpoints, and they are the only two an operator
drives — `detection/feeds/{feed}/ingest` stays the runner's, for the reason
in "Deliberately not wired".

A scan looks for *new* subjects; a re-capture refreshes the evidence on
subjects already open (FR-SCH-07, FR-CAP-07). Both are per client, both are
panels rather than one-press buttons, and not because either needs a reason
typed: they need context, and a button with a confirm dialog would have
carried none of it.

**The header's "Run now" is gone rather than wired.** It had no tenant and
could not have had one. A scan spends that client's feed budget, is recorded
on that client's audit chain and is refused if that client's lifecycle has
stopped scanning — so a single control that fanned out to everybody is an
action nobody could explain afterwards. The reason now sits under the queues
table, beside the per-client triggers that replaced it.

**A manual scan asks how much of the permutation space to generate, and that
is the whole reason it is a panel.** It runs *inline* — the operator who
pressed it is waiting for the result — while the scheduled pass generates the
configured 3,000 per asset on a worker nobody is watching. Generation is
deterministic and ordered by class priority (FR-DOM-03), so the panel can say
the true thing: a smaller number is fewer permutation *classes*, not a
different sample of them. At 25 per asset a run is combosquats only, which the
result then shows, so the priority order is visible rather than documented.

**The asset picker offers only what a scan actually sweeps.** `run_scan`
filters to domains, brand terms and email domains; a social handle in the
list would have produced a scan of zero assets reporting `succeeded`, which
is the worst available answer. A client with none of the three says so in the
panel instead of offering a press.

**The result of a scan is a run id in the URL.** The action redirects with
`?ran=…`, and the page reads that run back from the API — the numbers, the
rejections and their reasons. So a result survives a reload, is pasteable
into a message, and is re-read rather than restated. That is the same
reasoning as `?sim=` on the scoring screen, and like `sim` it is not `act`:
`safeBack` strips `act` from a returned-to URL, which is right for a panel
and wrong for a result. `ran` and `recap` are in `OWNED` for the opposite
reason — an outcome must not be *inherited* by the next press, or the page
would read a stale one.

**New cases are not the same as findings, and the tile says the narrower
thing.** `findingsRaised` counts cases the pass opened; a repeat detection
attaches a finding to the case that subject already has (AC-M1-05), and a
closed one reopens rather than duplicating (FR-CASE-07). The first run on
seeded data produced fifty candidates, zero new cases and five findings — so
a tile reading "findings raised: 0" above five rows tagged as findings would
have read as a contradiction rather than as the specification working.

**The rejections are the body of the result.** A capped sweep rejects nearly
everything, so "candidates: 50, new cases: 0" reads as a broken scan until
the reasons are visible: 45 not registered, 5 became findings. The counts are
a breakdown; the rows beneath are every finding plus three examples of each
rejection reason, because forty identical rows of "not registered" buried the
five anybody opened the card for.

**The re-capture panel exists for one sentence**, and it is the one people
have backwards: a pass does not keep what it captures. A new capture is
retained only when the perceptual hash moved far enough to mean the page
changed, on a first capture, or on a hosting-state change — which is what
keeps evidence storage bounded (Architecture §4.2). There is deliberately no
threshold control: a capture retained because somebody relaxed a threshold by
hand is evidence nobody can rely on afterwards.

**Its result is three numbers with nowhere durable to live.** A pass writes
evidence objects, not a run row, so unlike a scan there is no id to link to.
The counts travel in `?recap=considered.recaptured.retained` and render as a
past-tense sentence about the press that produced them — the same shape, and
the same staleness on a reload, as the refusal notes this convention already
carries. If a re-capture ever gains a durable row, that key should become an
id like `ran`.

### Five things found by wiring it

**A manual scan ran beside a scheduled one.** `scan_tenant` takes a
per-tenant lock and skips if it cannot have it; `POST /detection/scans` took
nothing. Both endpoints now go through `tasks.exclusive()` — one lock
namespace, released only by the holder — and refuse with the cost named.

**A stopped client answered 500.** `run_scan` guards `is_scanning` so a
manual trigger cannot bypass the scheduler's own check (FR-TEN-05), and
raised `ValueError` to do it. Nothing handles `ValueError`, and the manual
trigger is the only path that reaches the guard — so the one case it exists
for was an unhandled exception with nothing for the screen to say. It is a
`Conflict` now, naming the lifecycle in both languages. The screen does not
draw the trigger for a stopped client anyway, and the row says why: before
this slice the queues table showed `paused` nowhere at all, so a suspended
client looked like one waiting its turn.

**A permutation cap of zero meant "no cap".** `permutation_cap or
settings.PERMUTATION_CAP` reads a falsy cap as unset, so the one value that
looks like "scan nothing" ran the full 3,000 per asset inline, on a request
somebody is waiting for. `MANUAL_PERMUTATION_CAP` is 500 with the reason in
the refusal, and the form posts the cap as the string it was chosen as rather
than through `Number()` — the same reasoning as the scoring weight, and the
same trap: `Number("")` is 0.

**`finishedAt` never left the building.** `scan_run_out` built it and
`ScanRunOut` did not declare it, so django-ninja dropped it from every
response — the trap in the conventions section above, in its pure form. The
frontend `ScanRun` was missing `findingsRaised`, `errorSummary` and
`provider` as well, all three of them served and none of them read.

**The fifth is on the screen rather than behind an endpoint.** `sharePct` is
a percentage, 0–100, as its name says. It was being passed to `fmtPct`, which
multiplies by 100, and to a `Meter` whose default `max` is 1 — so a client
taking all the worker time read as 10,000% with a full bar beside it. It is
invisible in development, where Celery is eager and nothing is ever running,
which is exactly why it survived.

### Tested over the wire

`tests/test_api_contract.py`, seven cases: that a manual scan hands back a run
whose id resolves on its own endpoint and carries `finishedAt`; that a second
scan while one holds the lock is refused before a run row is written, and that
the lock is then free; that a suspended client is a 409 with `messageAr` and
not a 500; that 0, −5, over the ceiling and `"forty"` are each refused by name
while an omitted cap still means the configured one; that an analyst reads the
queues and the scan history and is refused both triggers; that a re-capture
reports its three counts and leaves a `capture.refreshed` record attributed to
the operator; and that a run's candidates come back with the rejections that
explain them.

The cap cases post strings as well as integers, because a browser form posts
the value as the string it was chosen as — which is the whole reason the
action does not convert it.

### Three reads with no screen, still

Not oversights, and not this slice's to fix — but they are the reason the
next person should not assume `data.ts` being API-backed means everything the
API serves is on a screen somewhere.

- `GET /detection/feeds` has a reader (`listFeeds` in `data.ts`) and no
  caller. A feed cursor that has not advanced is the difference between
  "nothing new" and "nothing arriving", which is what FR-API-07 exists for,
  and nothing on any screen says it.
- `GET /detection/permutations/preview` has neither. It answers "what will
  actually be monitored for this asset, and which classes is the cap
  dropping?" — the question the scan panel's priority note now raises and
  cannot answer in place.
- `GET /detection/scans/{id}/candidates` had no caller until this slice and
  now has exactly one, on the result card. It is per-run; there is still no
  way to ask it about a *scheduled* run from the health screen's scan table.

---

## Two things that were broken underneath

Both found while verifying the write path above, both pre-existing, both now
fixed with tests that fail without the fix.

**The development bypass could not post.** `session_auth` carries
`csrf = True`, the token comes from a cookie, and the only thing that ever set
that cookie was `login()` rotating it on a real sign-in — which
`DevAutoSignInMiddleware` deliberately never does. So every screen was
readable and every form came back `CSRF check Failed`. The middleware now asks
for a token (`get_token`), which marks the cookie for update;
`CsrfViewMiddleware` sits above it and writes the cookie on the way out. The
check itself is untouched and still requires the header to match the cookie
(`tests/test_dev_auth.py`).

**An eagerly-run Celery task unbound its caller's tenant.** `task_prerun`
clears the principal so a task that forgets to bind its own tenant context
sees zero rows — correct, and worth keeping. But under
`CELERY_TASK_ALWAYS_EAGER` (development, the seed command, the test suite) a
task runs *inline on the caller's stack*, so clearing without restoring took
the caller's context with it. A signal handler firing a delivery task halfway
through a scan left the rest of that scan unbound, and every remaining write
was refused for having no tenant — a long way from its cause. `task_postrun`
now resets the token that `task_prerun` took, keyed by task id so nested eager
tasks unwind one level at a time (`tests/test_isolation.py`).

Together those two are why `manage.py seed_demo` could not finish. `--reset`
was broken too, separately: it filtered users on `is_superuser`, a field this
User model does not have — authorisation here is the role matrix, so the model
is `AbstractBaseUser` without `PermissionsMixin`. It now deletes the
`OPERATOR_USERS` addresses by name, so an account made by hand with
`createsuperuser` survives a reset, which is what the flag was reaching for.

---

## The playbooks slice, as built

`frontend/src/lib/playbookActions.ts` and
`components/domain/playbookForms.tsx`. One screen carries it:
`console/admin/playbooks`. Three endpoints, and a fourth that is a read.

A playbook is how a provider is asked to take something down: the address,
the channel, the tone, the evidence, and when a submission becomes an
escalation (FR-ADM-11). The screen already argued that this is not a contact
list — the outcome columns are the argument — but every control on it was
inert, so the claim that a playbook is *data*, addable on a Tuesday without a
deployment, was a sentence rather than a behaviour.

**One panel serves create and edit**, because they differ in exactly two ways
— where the form posts, and whether the fields start filled — and a second
copy would have drifted on the parts that matter most: which placeholders a
template may use, what a destination has to look like for the chosen channel,
and what an empty abuse-type list means.

**Retiring is a press, not a panel, and it is not deleting.** A playbook
carries ninety days of observed outcomes and is referenced by every takedown
ever sent through it — `on_delete=PROTECT` says so from the other side — so
there is no version of this that removes a row, only one that stops it being
selected for new drafts. The row stays, dimmed and tagged, and its ninety days
stay in the totals because those ninety days happened. `select_playbook`
already filtered on `is_active`, so the control had a meaning waiting for it.

**Recomputing the outcomes is the one control that changes no
configuration.** It re-reads every tenant's takedown rows and replaces six
numbers per playbook — the numbers an operator decides a provider on. Its
result is a count with nowhere durable to live, so it travels in
`?recomputed=` and renders as a past-tense sentence, the same shape as
`?recap=` on the operations screen.

### A PATCH that was a full replace

The central defect, and the reason the schema is now split in two.

`PlaybookIn` served both verbs. Four of its fields were required and the rest
carried defaults, so every field a caller did not mention arrived anyway with
a default in it, and `upsert_playbook` assigned all of them. An edit that sent
a corrected destination also turned `requires_brand_seed` back on, blanked all
four templates, reset both day windows and un-retired a retired playbook.
Nothing refused it, and the audit record — `before` and `after` both read
`"<provider> via <channel>"` — could not have shown it: it named two fields
that had not changed and none of the six that had.

`PlaybookPatchIn` is all-optional, the handler passes on only what
`exclude_unset` reports, and the service compares each named field against
what was there. That is what makes the audit record able to name the fields
that moved, which is the only question it exists to answer. It is also what
makes the retire button possible at all: a one-boolean form against a
full-replace endpoint would have had to carry the entire record in hidden
inputs to avoid wiping it.

An edit naming no fields is a 422 rather than a write of nothing, because a
PATCH with an empty body is a malformed post and not a decision.

### Five things found by wiring it

**Three fields with `choices` accepted any string at all.** Django validates
`choices` in a form and in `full_clean`, and in neither `save()` nor
django-ninja — so `channel="pigeon"` was a 200, a row in the database, and
then a crash on the screen that renders it, because the console maps a
channel to an icon and an unknown key maps to `undefined`. `kind` and
`language` had the same hole more quietly: an unknown key renders as the
translation key. `assert_playbook_coherent` refuses all three by name in both
languages, in the service rather than the router, so a management command
cannot route around it either.

**An email destination was never checked against the thing it is used for.**
`comms.send_takedown` puts `playbook.destination` straight into the
recipients, so a destination that is not an address is caught neither at
configuration time nor at submission: the mail is accepted, goes nowhere, and
the case sits in `submitted` waiting for a reply that cannot come. It is
checked now, and only on the email channel — on the other two the destination
is deliberately prose ("Registry abuse portal — manual submission with case
pack"), and a rule that demanded an address there would refuse the valid
cases. The pairing is re-judged on the merged record, so changing only the
channel on a playbook whose destination is prose is refused too.

**A template could name a placeholder the renderer does not fill.**
Substitution in `render_from_template` is plain string replacement, chosen
deliberately over a template engine: a playbook template is operator-editable
content, and giving operator-editable content attribute access is how a
configuration screen becomes a code-execution surface. The cost of that choice
is that `{{identifer}}` is not an error when the draft is written — it is two
braces and a typo sent to a provider's abuse desk over our signature.
`TEMPLATE_PLACEHOLDERS` is now the list, `GET /takedowns/playbooks/placeholders`
serves it to the editor, and anything else is refused with the available names
in the message.

**`escalation_path_ar` was unsettable.** It is on the model, it is served, the
Arabic screen renders it — and it was not in the input schema, so a playbook
created through the API had an empty Arabic escalation ladder and the Arabic
console showed an empty box where the English showed a paragraph. The seed
command set it directly on the model, which is why nobody had noticed.

**A day window had no bound.** `escalate_after_days` is copied onto every
takedown drafted through the playbook and compared against days since
submission, so zero makes every submission due for escalation the moment it is
sent and the escalation queue becomes every open takedown. The ceiling is the
same argument from the other end: a window longer than the ninety days the
provider is judged in never arrives. One to 90, with the reason in the
refusal — the same shape as the scoring weight's bound and the manual scan's
permutation cap.

### Zero submissions is not a removal rate of zero

The screen computed `removed90d / submitted90d` in four places with nothing
guarding the denominator. Every seeded playbook has outcomes, so the case
never arose — and the first thing an operator does on this screen now produces
it. `NaN` neither fails nor flags: `fmtPct` renders "NaN%", the `Meter` gets
`max={0}`, and `NaN < 0.5` is false so the row is not even marked for review.

A provider asked twenty times that removed nothing and a provider never asked
are both "0 removals", and only one of them is an argument for changing an
escalation path. So the rate is `null` rather than zero where there is nothing
to divide by, and the column says "nothing submitted yet".

"Needs review" counts live playbooks only, for a related reason: a retired
playbook with a low removal rate is a decision already taken, not one
outstanding.

### Two things the read served that an edit form must not save back

**`appliesTo` is resolved, and the resolution is lossy in the dangerous
direction.** An empty `applies_to` means the playbook is selected for *any*
abuse type, and `applies_to_types` expands that to the whole vocabulary so a
reader sees what will actually match. Round-tripped through an edit form, that
expansion pins the playbook to today's eleven types — and the twelfth abuse
type added to the platform then silently stops selecting it, with nothing on
any screen having changed. `appliesToAll` carries the distinction the
expansion destroys; the panel offers "any" as an explicit checkbox that
overrides the grid, and the card renders "any abuse type" rather than eleven
tags.

**`providerAr` falls back to the English name.** That is right for every
screen that reads it and wrong for a field that is about to be saved: a form
prefilled from the fallback persists the English name as the Arabic one on the
next save. The panel leaves the Arabic field empty when the two are equal.
Where a provider genuinely has the same name in both, clearing it changes
nothing a reader sees, because the read falls back again.

### An audit record on the recomputation

A scan leaves `scan.completed` behind it and a playbook edit leaves
`playbook.updated`; recomputing left nothing. The same six numbers also move
incrementally as takedowns resolve (`_bump_outcome`), so "the removal rate
dropped on Tuesday" had two possible causes and no way to tell them apart.
`playbook.outcomes_recomputed` lands on the operator chain rather than any
tenant's, because a playbook is platform-wide and so is the act.

`outcomesAsOf` is the other half of making the press legible. It is
`recomputed_at`, named for what it means rather than for the column: both
paths write it, so "the figures are current as of" is the only thing the
timestamp can truthfully promise. Without it, a recomputation that changed
nothing — which is a real answer, meaning nothing has resolved since the last
pass — is indistinguishable from a press that did nothing.

### One defect found and deliberately not fixed

`comms.send_takedown` ignores the channel. `submit` returns early for
`web_form_manual` — DEV-05 excludes automating web forms, so the honest
outcome is to mark it for manual lodging — and everything else goes to
`send_takedown`, which emails `playbook.destination`. For the `api` channel
that destination is prose by design ("Meta IP reporting API — brand rights
owner account", "CDN abuse API — verified reporter programme"), so submitting
an API-channel takedown mails a sentence.

This is not the playbook editor's to fix, and the validation added here
deliberately does not pretend otherwise: an email-channel destination must be
an address, and the other two channels are left as free text because that is
what they hold. Fixing it properly means either an API adapter per provider
or `submit` refusing the channel the way it already handles the manual one —
a product decision, and one that changes the behaviour of two seeded
playbooks and therefore of the demo. It belongs with whoever next opens the
submission path.

### A refusal still empties the panel

Worth knowing before the next large form. This convention re-renders a panel
server-side after a refusal, and the submitted values are not carried back —
so a refused sixteen-field playbook has to be retyped. That is the existing
behaviour of every panel here and of the tenant create screen at
`console/admin/new`, which is why it was not changed for this one; it is more
visible here because the form is larger and because three of the refusals are
easy to hit the first time. Fixing it means deciding where submitted values
live on a redirect, which is a change to the convention rather than to this
screen.

### Tested over the wire

`tests/test_api_contract.py`, eleven cases, nine of which fail without the
changes above: that a created playbook reads back with the Arabic escalation
ladder and the templates it was given; that an empty `appliesTo` comes back as
the whole vocabulary *and* as `appliesToAll`; that an edit naming one field
leaves the other fifteen alone and that an edit naming none is refused; that
the audit record lists the two fields that moved and not the ones that did
not; that `pigeon`, `banana`, `fr` and an unknown abuse type are each refused
by name with `messageAr`; that an email destination of prose is refused while
the same prose is accepted on the manual channel, and that changing only the
channel is judged against the destination already on the row; that a mistyped
placeholder is refused and that a template made of every placeholder the
endpoint advertises renders with none left in it; that 0, −1 and 91 are
refused while an omitted window still means the configured default; that
retiring removes a playbook from selection, keeps it listed, and that with
every playbook retired `select_playbook` refuses in the words that say what to
do about it; that a recomputation reports its count and leaves a record; and
that an analyst reads the catalogue, reads the placeholder list, and is
refused all three writes.

The day-window cases post strings as well as integers, because a browser form
posts the value as the string it was chosen as — which is the whole reason the
action does not convert it.

---

## The notifications slice, as built

`frontend/src/lib/notificationActions.ts` and
`components/domain/notificationForms.tsx`. One screen,
`console/notifications`, and one endpoint — `POST /notifications/read`, which
takes an optional list of ids.

Which of its two forms a press sends is the whole of this slice.

**"Mark all read" has to mean what the viewer is looking at.** The list
filters by kind and by unread and pages at fifty. A single button that always
posted no ids would, from a screen showing six escalations, also mark read
twenty approvals nobody had looked at. So the screen sends ids whenever it is
showing a subset and posts none when it is not, and the label says which it
is about to do with the count in it. Unfiltered, "mark all read" correctly
reaches past the fifty rows fetched, which a list of ids could not.

That asymmetry matters because there is no way back. `read_at` is a timestamp
rather than a flag, so there is no "mark unread" and there could not be one
without making "when did this person first see this" unanswerable.

**The row stays a link.** Following a notification is a navigation — it has
to middle-click, open in a new tab and be pasteable — and none of that
survives a POST, so marking read did not become a side effect of clicking
through. It is a separate press beside the row, rendered only on unread rows:
on a read one it would be a control present on every row and doing nothing on
any of them, which is how a screen teaches people its buttons are decorative.

**The unread filter is not a subset for this purpose.** It hides read rows,
and those are already read.

### Tested over the wire

`tests/test_api_contract.py`, four cases: that naming ids marks those and
leaves the others, returning the new unread count; that naming none marks
every unread notification the caller has and that a second press reports zero
rather than refusing; that an id belonging to somebody else matches nothing,
because `mark_read` filters on `recipient=user` before it filters on the ids
— the same reason `GET /notifications` takes no user id, since a user id in a
URL is how an IDOR gets built; and that the badge and the list agree after a
mark, which they must, because the nav count and the rows are two separate
reads of one number.

---

## The cases slice, as built

`frontend/src/lib/bulkActions.ts` and `components/domain/bulkForms.tsx`, over
`console/cases` and `console/findings`. Three endpoints, and they share a
module because they share the property that makes them awkward: what they act
on is defined by the view the operator is looking at, rather than by an id in
a path.

### The selection lives in the URL

`?sel=id,id,id`, toggled by a checkbox column that is a set of links — the
same mechanism as the severity chips. A real `<input type="checkbox">`
outside a form does nothing without script, and inside one it needs a submit
on change; a link needs neither. So a selection survives a reload, is
pasteable into a message — "these eleven, please" — and costs no hydration.
`aria-pressed` tells a screen reader what it actually is.

The bulk bar appears only once something is selected. A row of disabled
buttons above an empty selection is the other way to do it, and it teaches
people that the buttons are decorative.

Select-all is per page on purpose. The table pages at twenty-five and a
filtered set is often hundreds; a control that silently selected four hundred
rows and then closed them is not one anybody can supervise.

### A bulk result is two numbers, not a success

`bulk_action` applies what it can and names what it refused, one audit record
per affected case (FR-CASE-08). Closing nine of ten is the useful outcome and
rolling the nine back because the tenth was in the wrong state is not — so
the result is `?bulk=applied.refused`, and **the refused cases come back
selected**. What is left on the screen afterwards is exactly what still needs
dealing with, in rows showing the states that refused them.

That is also why `sel` is not one of `safeBack`'s owned keys. A selection is
the view rather than an outcome and every other control has to preserve it;
the bulk action is the one that replaces it, so it rewrites it itself.

The per-case refusal reasons do not travel. They are the server's words and
they are specific, but there is one per case and a query string is the wrong
place for twelve of them. What refused a case is nearly always its state,
which is in the row.

**The reason is checked in this layer as well as on the server**, which is
not the usual arrangement here. On a bulk action the server's refusal arrives
*per case*, so a missing reason would come back as twelve identical refusals
with nothing applied — which reads as the feature being broken rather than as
one field being blank.

### The export was a GET that wrote

`GET /findings/export` queued a job: it created a row, spent a worker and
wrote a `data_access` audit record. As a GET, anything that *fetched* the URL
did all three — a link prefetch, a crawler, a double-click, a retry. That is
why the two buttons on `console/findings` were left inert by the reports
slice rather than pointed at it, and why the verb moved before they were
wired. It is `POST /findings/export` now.

**The filters travel with it, and that was a second bug.**
`perform_export` has always read `severities` and `states` out of the stored
filter; the endpoint only ever stored `openOnly` and `q`. So an export taken
from a view of critical open cases quietly contained every case the client
had — a file that does not match the screen it came from, found after it has
been sent to someone. Measured on the demo data: an export of Saafi's
critical cases is 4 rows, where it would previously have been all 32.

**One client per export, and no cross-tenant form.** An export is recorded on
one client's chain as a data-access event — what left the platform and who
took it — so a file spanning three clients is one nobody can account for
afterwards. The picker defaults to the tenant filter when exactly one is
active, which is how the control is usually reached, and refuses rather than
guessing when none is.

**Two buttons became one panel.** "Summary" and "Detailed" were two controls
for one field of a form that also needs a client and a format; as separate
presses neither could have asked for either.

**The findings screen's source filter does not travel, and the panel says
so.** `perform_export` knows nothing about a detection source, so sending one
would be a field the worker silently drops — which is the bug above in the
other direction.

### `POST /cases/search` is the search assistant, not saved searches

Worth correcting in writing, because this document said otherwise until now:
`/cases/search` is FR-AI-03, a question in words turned into a *constrained
filter* by the model and then run through the ordinary authorised query path.
There is no saved-search feature and nothing was built for one.

It is wired as a **read**, like `POST /scoring/simulate`: nothing is written,
so the caller is `askSearch` in `data.ts` rather than an action module, the
panel is a `method="get"` form, and the question lives in the query string.
That makes an answer linkable and re-runnable against today's cases.

**The emitted filter is shown next to the answer.** The claim this feature
makes is that the model never touches the database and only recognised filter
keys are honoured (AC-M2-04) — and "what did it think I meant" is the
question an operator has about any answer whose filter they did not write.
An answer that cannot be checked has to be trusted instead.

**A `method="get"` form replaces the whole query string**, so everything the
view depends on rides along as a hidden input. Without that, asking a
question would silently clear the filters behind the answer.

### Three things found by wiring it

**An export format outside the vocabulary was a job that failed in a
worker.** `choices` is checked by a Django form and by neither `save()` nor
django-ninja — the same hole the playbooks slice found — so `fmt="pdf"` was
accepted, queued, and failed somewhere nobody was watching. It is refused by
name now, before a row is written.

**`findings.export` is held by every operator role and by `client_admin`.**
Taking the findings database away as a file is ordinary work rather than an
administrative act, which is worth knowing before drawing the control: the
role that does *not* hold it is `client_viewer`, the portal's read-only seat.

**An unfiltered export stores nulls rather than empty lists**, so the
worker's own "no filter" branch applies instead of "filter on nothing". The
distinction is invisible until a filter list is empty for a reason.

### Tested over the wire

`tests/test_api_contract.py`, twelve cases: that a bulk action applies what
it can and names what it refused, including a case id that does not exist;
that each affected case gets its own audit record, because "who closed this
case, and why" is asked of one case months later; that an unknown action is
refused per case rather than applied or crashing; that a `client_viewer` is
refused outright; that a GET to the export path is a 405 and creates no job
while the POST creates exactly one; that the severities, states, `openOnly`
and `q` all reach the stored filter and that an unfiltered export stores
nulls; that `fmt="pdf"` and `kind="everything"` are each refused by name with
`messageAr` before a row is written; that the export's audit record is a
`data_access` event on the exporting client's chain naming `kind.format`;
that the search assistant answers with its filter, its interpretation and a
count matching the rows, all scoped to the one client asked about; that it
refuses without a client, by name, in both languages; and that a tenant user
naming somebody else's client in the query is answered about their own,
because the endpoint reads the tenant from the session when the scope is
`tenant` and ignores the parameter.

---

## Still unwired

Every slice is wired. Four non-GET endpoints have no caller and are not a
slice; three of them are deliberate and the fourth is a gap.

| Endpoint | Why |
|---|---|
| `POST /escalations/decide/{token}` | The signed-link surface, decided from an email rather than the console. Same reasoning as `POST /public/cases/{ref}/confirm-remediation`: the console's own path is `POST /escalations/{id}/decide`, session authenticated, and already wired. |
| `POST /assets/discover`, `POST /notifications/poll`, `POST /detection/feeds/{feed}/ingest`, `POST /escalations/expire-due`, `POST /platform/seed-defaults` | Scheduled or operational jobs. Left to the runner — see "Deliberately not wired". |
| `DELETE /me/mfa-devices/{id}` | Wire it when the UI offers more than one device. |
| **`POST /escalations/contacts/{tenant_id}`** | **A genuine gap.** The escalation contact ladder (FR-ESC-01, FR-ESC-08) is readable and not editable: `GET /escalations/contacts/{tenant_id}` has a caller and the write does not, so a tenant's contacts can only be set by the seed command. It belongs on the tenant admin screen beside the other per-client configuration. |
| `POST /audit/integrity/run` | Arguably a control rather than a job: it verifies every audit chain and every evidence object across every tenant (FR-AUD-06) and its output is a compliance artefact. There is nowhere on `console/admin/health` that starts one, and running it by hand is the thing an auditor asks for. Wire it or write down why not. |

## Running it locally

```bash
# backend
cd backend && .venv/Scripts/python.exe manage.py runserver        # :8000
cd backend && .venv/Scripts/python.exe -m pytest tests/ -q        # 402 passing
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

The bypass issues a CSRF cookie, so forms submit under it. Until recently it
did not, and every mutation came back `CSRF check Failed` — see "Two things
that were broken underneath" above.

`manage.py seed_demo --reset` rebuilds the demo data from nothing. Without
`--reset` it seeds into whatever is already there, which works the first time
and then fails on a case it expects to find in an earlier state — so reach for
`--reset` by default.

## Still outstanding, unrelated to wiring

- `frontend/src/lib/format.ts` pins `NOW` to a fixed timestamp so relative
  ages stay stable during a presentation. Swap it for `Date.now()` before any
  real deployment.
- No TanStack Query. Nothing on the client fetches — every read is a server
  component. Add it only if a screen needs client-side revalidation.
