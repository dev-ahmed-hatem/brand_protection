# Open Questions, Risks, Deviations and Decision Log

| Field | Value |
|---|---|
| **Version** | 1.0 |
| **Date** | 2 November 2026 |
| **Owner** | Development team lead |
| **Review cadence** | Weekly, alongside the status report |
| **Purpose** | One place for everything that is unresolved, deviates from a governing document, or needs the Operator's written decision. Nothing here should be a surprise in February. |

---

## 0. Immediate Action List

Ordered by urgency. Items 1–5 are overdue or due within days.

| # | Action | Owner | Due | Status |
|---|---|---|---|---|
| 1 | **Start the Meta Business and Developer account applications** (§RISK-02) | Operator | Week 1 — **now** | 🔴 Not started |
| 2 | **Procure the Saudi data-centre server** and provide access (§RISK-03) | Operator | Week 1 | 🔴 Not started |
| 3 | **Confirm the project start date.** Nominal start was 1 November 2026; today is 2 November. M0 is due 12 November. Confirm whether the schedule holds or shifts (§RISK-09) | Operator | Immediate | 🔴 Open |
| 4 | **Resolve the escalation-timer contradiction in writing** (§RISK-01) | Operator sponsor | M0 — 12 Nov | 🔴 Open |
| 5 | **Sign the Scope Reconciliation table** (`System_Specification.md` §2) | Operator sponsor | M0 — 12 Nov | 🔴 Open |
| 6 | **Verify SPF, DKIM and DMARC** on the Operator's sending domain | Operator + us | M0 — 12 Nov | 🟡 Open |
| 7 | **Approve the AI Options Paper** and record the provider decision | Operator + GRC | M0 — 12 Nov | 🔴 **Overdue.** §10 unsigned, §7 provider table still empty. Nothing AI-shaped can reach a model until this is settled (`AI_Build_State.md` §7) |
| 8 | **Grant a constrained Microsoft Graph application registration** for four mailboxes with an ApplicationAccessPolicy | Operator | Week 2 | 🟡 Open |
| 9 | **Name the pilot Tenant and provide written brand-seed authorisation** for 3–5 brands | Operator | Week 2 | 🟡 Open |
| 10 | **Acknowledge the secrets-management deviation** (§DEV-01) | Operator GRC | Before any regulated Tenant | 🟡 Open |
| 11 | **Acknowledge the backup RPO/RTO deviation** (§DEV-02) | Operator GRC | Before any regulated Tenant | 🟡 Open |
| 12 | **Sign ADR-OPEN-001** (agent orchestration approach) | Development team | Before Sprint 5 — 27 Dec | 🟢 **Answered in implementation — Option 1.** Built and tested; signature outstanding (`AI_Build_State.md` §4) |
| 12a | **Build a real `LLMProvider`.** Only the mock exists, so nothing can reach a model today. Blocked on action 7 | Us | With action 7 | 🔴 **Blocking all AI work** (`AI_Build_State.md` G-1) |
| 12b | **Start collecting the agent golden dataset** from reviewer decisions already recorded | Us | Start now | 🔴 Not started — accumulating 200 labelled findings takes calendar time (`AI_Build_State.md` G-3) |
| 13 | Register controlled test domains and provision the test brand and social account | Us | Week 3 | 🟡 Open |
| 14 | Apply for ICANN CZDS access for newly-registered-domain zone files | Us | Week 2 | 🟡 Open |
| 15 | Supply report template, logos and escalation contacts | Operator | Week 4 | ⚪ Scheduled |
| 16 | Provide the takedown approval matrix and choose the SIEM or ticketing target | Operator | Week 12 | ⚪ Scheduled |
| 17 | Commission independent penetration testing | Operator | Week 14 | ⚪ Scheduled |

---

## 1. Critical Risks

### RISK-01 — Direct contradiction between the SOW and the Proposal on automatic action

| | |
|---|---|
| **Severity** | 🔴 Critical — contractual and legal |
| **Status** | Open; mitigated in design, unresolved on paper |

**The contradiction.** SOW §9 states that if the hold window elapses with no response, *"the AI agent proceeds automatically with the proposed action."* Our Proposal states the opposite: *"Human approval: takedowns and other consequential actions always wait for an Approver; **no timer approves them**."*

**Why it matters.** This is not a detail. It determines whether the platform can file a report with a third party, in a client's name, with no human having looked at it. If a false positive is auto-reported, the consequence lands on the Operator's reputation and the Tenant's relationship with that provider.

**Our design response.** The escalation outcome is a **configurable policy** per Tenant and per action type:
- `hold_indefinitely` — **the default.** The case remains pending a human decision indefinitely. This is the Proposal's behaviour.
- `auto_proceed` — implemented but disabled. On expiry the proposed action executes and is logged as the distinct event type `acted_on_timeout`, never as a human approval.

Changing the policy is an audited configuration change recording who changed it, from what, to what and when.

**Why we built both rather than picking one.** It removes the decision from the critical path, costs little, and means a change of mind in February is a setting rather than a rebuild. It does not, however, remove the need for a decision — because the default we ship is itself a position.

**What we need.** A written confirmation from the Operator's sponsor stating which document governs. Our recommendation, stated plainly: **keep `hold_indefinitely` as the default.** An unreviewed outbound report in a client's name is a risk with no corresponding upside, and the thirty-minute hold is more reliably met by making approval fast (the signed mobile decision link, FR-ESC-02) than by removing the human.

---

### RISK-02 — Meta API access is a single point of failure for M2

| | |
|---|---|
| **Severity** | 🔴 Critical — schedule |
| **Status** | Open; not started |

**The risk.** All social-media detection in M2 depends on Meta official API access. Business verification and programme approval can take four to eight weeks and can be refused. The Proposal commits to *"Meta official APIs only, within Meta's terms and rate limits"* — so there is no permitted fallback that uses scraping.

**Application plan:**

| Step | Action | Owner | Target |
|---|---|---|---|
| 1 | Create Meta Business Account and Developer Account | Operator | Week 1 |
| 2 | Submit Business Verification with commercial registration documents | Operator | Week 1–2 |
| 3 | Apply to the brand-protection programme — requires trademark evidence **or** written authorisation from the brand owner (the pilot Tenant) | Operator + pilot Tenant | Week 2–3 |
| 4 | Create the Graph API application, request required permissions, submit for app review | Us + Operator | Week 3–5 |
| 5 | **Decision gate:** if access is not granted, activate the fallback | Operator | **Week 8** |

**Fallback plan if access is refused or materially restricted.** To be agreed in advance, not improvised in January. Options, in our order of preference:

1. **Reallocate M2 capacity to domain and web detection depth** — passive DNS enrichment, cross-case infrastructure clustering, brand-mention monitoring on the open web, deeper phishing-kit fingerprinting. This delivers real value rather than a diminished version of an unavailable feature.
2. **Detection-only social monitoring from public sources** — brand and executive mentions discoverable without authenticated Meta access. The platform would detect but could not file automated impersonation reports.
3. **Formal scope reduction** — M2 delivers EASM, the agents, the portal and alerts; social monitoring moves to Phase 2 with a documented reason.

In all three cases this requires a **written scope amendment**. The decision belongs to the Operator; the fallback must be chosen by week 8 so Sprint 6 can be planned.

**What we need now.** Step 1 started this week, with a named owner, and the capability matrix (FR-SOC-08) populated as soon as the access level is known.

---

### RISK-03 — Data residency commitment depends on server procurement

| | |
|---|---|
| **Severity** | 🟠 High — compliance and schedule |
| **Status** | Decision made (Saudi data centre); procurement not started |

**The risk.** The Proposal commits to a *"Saudi-region cloud"*, which is a principal argument for regulated Tenants under NCA, SAMA and PDPL. The agreed approach is a single dedicated server in a Saudi data centre managed with Coolify. If procurement slips, or if the host turns out to be outside the Kingdom, the residency argument is lost and regulated-client conversations become materially harder.

**Secondary consideration.** If a free or trial hosting tier is used for the pilot, it must be replaced with a paid, SLA-bearing instance before the first regulated Tenant. A tier with no availability guarantee cannot be presented to a SAMA-regulated client.

**Mitigation.** Procurement guidance is in `Architecture.md` §9.3, in priority order: Saudi location first, then RAM, then NVMe, then vCPU. The architecture is portable (ADR-002), so the host can change without rework — but the residency claim cannot be made retrospectively.

**What we need.** Server procured and accessible in week 1, with the data-centre location documented for the GRC file.

---

### RISK-04 — Advertised package features are not delivered in this engagement

| | |
|---|---|
| **Severity** | 🟠 High — commercial |
| **Status** | Open; requires Operator acknowledgement |

**The risk.** The package table (SOW §5, reproduced in `System_Specification.md` §6) advertises three features to Pro and Enterprise tiers that are **not delivered** in the four-month scope:

- Dark web and paste-site monitoring
- App store monitoring (Apple, Google Play)
- On-premise deployment

The Proposal explicitly places all three outside this phase. If the Operator sells Pro or Enterprise on these features before Phase 2, there is a gap between what is sold and what exists.

**Mitigation.** The platform displays per-Tenant feature availability, so an unavailable capability is visible rather than silently absent. Package definitions are data (FR-QTA-01), so a tier can be re-scoped without a code change.

**What we need.** Operator acknowledgement that these three features are roadmap items for commercial purposes until Phase 2 delivers them.

---

### RISK-05 — Single server: no high availability

| | |
|---|---|
| **Severity** | 🟠 High — availability |
| **Status** | Accepted and documented |

**The risk.** One host runs the application, workers, database and evidence store. A host failure is a full outage until restore. RPO is 6 hours and RTO is approximately 4 hours (`Architecture.md` §12). These figures are below what a SAMA-regulated client would typically expect.

**Mitigation in place.** Encrypted offsite backups every 6 hours in a separate failure domain; automated monthly restore test producing a dated report as compliance evidence; documented recovery runbook with a measured restore time.

**Upgrade path, in cost order.**

| Step | Effect | Cost |
|---|---|---|
| Continuous WAL archiving | RPO 6 hours → minutes | Disk only — no additional host |
| Warm standby replica on a second host | RTO 4 hours → minutes | A second server |
| Separate database host | Removes resource contention and reduces blast radius | A second server |

**Note.** The WAL-archiving step is nearly free and is the single best availability improvement available within the current budget. We recommend it be adopted before the first regulated Tenant even if the host count stays at one.

---

### RISK-06 — Budget envelope may prove too tight in practice

| | |
|---|---|
| **Severity** | 🟡 Medium |
| **Status** | Managed by explicit constraints |

**The risk.** A monthly infrastructure and LLM budget under USD 100 constrains permutation counts, scan cadence, capture concurrency and agent coverage. If pilot detection quality proves insufficient, the fix is a purchase decision the Operator must make.

**Mitigation.** Every constraint is stated as configuration with a documented scaling order (`Architecture.md` §10), so relief is a budget decision rather than a rewrite. Detection quality is measured from M2 so the conversation is evidence-based.

**Specific constraints to watch:** permutation cap of 3,000 per brand term; effective minimum cadence of 6 hours (Enterprise hourly requires a host upgrade); capture concurrency of 2; agents on high and critical findings only.

---

### RISK-07 — Full Arabic localisation is a scope increase

| | |
|---|---|
| **Severity** | 🟡 Medium — schedule |
| **Status** | Accepted; displacement plan required |

**The risk.** The Proposal committed to *"UI localization-ready for Arabic"*. The delivery team chose full Arabic and English localisation of the console, portal and reports. This is roughly two to three weeks of additional effort, about 15% of delivery capacity, in a schedule with no slack.

**Mitigation.** i18n infrastructure and CSS logical properties from the first commit, which is the cheapest possible sequencing (ADR-012). Translation work is parallelisable and does not block other development.

**Displacement candidates**, if capacity proves insufficient. In our recommended order of sacrifice:

1. **Arabic UI translation deferred to post-handover**, retaining Arabic report rendering — because the Arabic report is the commercially valuable half, and the console is used by bilingual analysts.
2. Reduce EASM to CT-based subdomain discovery only, deferring passive DNS enrichment.
3. Defer campaign grouping (FR-CASE-06) to Phase 2.
4. Defer bulk case actions (FR-CASE-08).

The webhook and CEF integration (FR-API-05, FR-API-06) is **not** a displacement candidate: it is an explicit M3 Proposal deliverable.

**Decision point:** end of Sprint 6 (21 January 2027), when actual velocity is known.

---

### RISK-08 — Pilot test environment depends on third-party state

| | |
|---|---|
| **Severity** | 🟡 Medium — acceptance |
| **Status** | Mitigated by design |

**The risk.** The intention to validate detection against a real brand that already has impersonators in the wild is genuinely valuable for measuring precision and recall, but it cannot be the basis for milestone acceptance: real impersonating sites are taken down or change without notice, so a demonstration on 24 December may not reproduce. There is also an authorisation constraint — monitoring public data is one thing; filing a takedown on behalf of a brand we hold no authorisation for is not acceptable.

**Mitigation — a three-layer test strategy** (`System_Specification.md` §9, A-10):

| Layer | Use | Submission permitted |
|---|---|---|
| Recorded fixtures and mocks | Every CI run; fully deterministic | N/A |
| Real brand with existing impersonators | Precision and recall measurement | ❌ **Detection only. Dry run. No submission.** |
| Controlled typosquat domain of a test brand we own | Milestone demonstrations and end-to-end acceptance | ✅ Via provider sandbox (FR-TKD-15) |

**Takedown submission testing** uses the provider sandbox: the playbook routes to an Operator-controlled address, exercising drafting, attachment, sending, threading, reply parsing and state transition with no third-party impact. This satisfies SOW §19 literally.

**Cost:** approximately USD 15–30 one-off for test domain registration. **Owner:** us, week 3.

---

### RISK-09 — The project start date has passed

| | |
|---|---|
| **Severity** | 🟡 Medium — schedule |
| **Status** | Open; needs confirmation |

**The risk.** The Proposal assumes a 1 November 2026 start and states that *"dates shift one-for-one if it moves."* Today is 2 November 2026. M0 is due 12 November — ten days away — and three of its prerequisites (server, Meta application, scope sign-off) have not started.

**What we need.** Written confirmation of either (a) the schedule holds as published, with the week-1 items delivered immediately, or (b) a revised start date, with all milestone dates shifted one-for-one and reissued.

---

### RISK-10 — Takedown effectiveness depends on factors outside our control

| | |
|---|---|
| **Severity** | 🟡 Medium — expectation management |
| **Status** | Documented; no mitigation possible |

**The risk.** The platform's value to a Tenant is partly judged by how often abusive content is actually removed. That outcome is the provider's decision, not ours. SOW §17 excludes outcome guarantees, but a Tenant may still measure us by removal rate.

**Factors that materially affect removal rate and are not under our control:** whether the Operator holds a trusted-reporter relationship with a platform (A-07); email deliverability of the sending domain (FR-COM-09); the quality and completeness of the evidence package; each provider's internal policy and backlog.

**Mitigation available to us.** Correct, well-evidenced, provider-appropriate submissions; accurate tracking and re-verification; honest reporting of provider response times, which lets the Operator demonstrate diligence even where removal does not occur. Reporting should present **submission quality and timeliness** as the platform's metric and **removal rate** as the provider's.

---

## 2. Documented Deviations

Each of these departs from a governing document or from a normal expectation for a regulated client. Each needs Operator acknowledgement, and each is recorded here so it is visible rather than discovered.

### DEV-01 — Secrets management

| | |
|---|---|
| **Requirement** | SOW §14: *"Secrets management … via a dedicated secrets manager — never stored in application config files."* |
| **Delivered** | Environment variables plus application-layer envelope encryption. |
| **Reason** | Cost and operational capacity. A dedicated secrets manager is a further service to run, secure, back up and upgrade on a single constrained host with a three-person team. |
| **Compensating controls** | `System_Specification.md` §7.4 — envelope encryption with per-Tenant data encryption keys wrapped by an environment-held master key; a single audited accessor logging every secret read; a tested rotation procedure; secret scanning in CI; the accessor is an interface so adopting a manager later is one adapter. |
| **Residual gap** | No automated rotation; no cryptographic separation between the master key and the application process; access audit is application-level rather than external. |
| **Needed** | 🔴 **Operator GRC acknowledgement before any regulated Tenant.** |
| **Upgrade** | Add a self-hosted secrets manager as a container; one adapter, no call-site changes. |

### DEV-02 — Backup RPO and RTO

| | |
|---|---|
| **Requirement** | SOW §14 requires a defined backup, restore and DR procedure. The Proposal makes *"backup restore works"* an M3 acceptance condition. |
| **Delivered** | 6-hourly encrypted offsite dumps. **RPO 6 hours, RTO ≈ 4 hours.** No high availability. |
| **Reason** | Single-server deployment within the stated budget. |
| **Compensating controls** | Separate failure domain for backups; encryption before leaving the host; automated monthly restore test with a dated report retained as compliance evidence; documented runbook with a measured restore time. |
| **Residual gap** | Up to 6 hours of findings could be lost; up to 4 hours of outage on host failure. |
| **Needed** | 🟡 **Operator GRC acknowledgement before any regulated Tenant.** |
| **Upgrade** | Continuous WAL archiving brings RPO to minutes at no cost beyond disk — recommended regardless. A warm standby brings RTO to minutes at the cost of a second host. |

### DEV-03 — Social platform coverage

| | |
|---|---|
| **Requirement** | SOW §6: six platforms — Meta, X, LinkedIn, TikTok, Snapchat, YouTube. |
| **Delivered** | Meta only (Facebook, Instagram). |
| **Reason** | Proposal explicitly excludes the others from this phase. |
| **Compensating controls** | Connector plugin framework with health status, rate limits and retries, so each additional platform is a connector rather than a change to the platform. |
| **Needed** | 🔴 **Written scope amendment signed by the Operator sponsor.** |

### DEV-04 — Deferred modules

| | |
|---|---|
| **Requirement** | SOW §3 and §6: on-premise package, app store monitoring, dark web and paste-site monitoring, self-service tier. |
| **Delivered** | None of these in this engagement. Architecture-ready only. |
| **Reason** | Proposal explicitly excludes all of them from this phase. |
| **Compensating controls** | ADR-002 guarantees no managed-cloud dependency, so on-premise is packaging rather than re-architecture; the data model accommodates the self-service tier; the connector framework accommodates new source types. |
| **Needed** | 🔴 **Written scope amendment signed by the Operator sponsor.** |

### DEV-05 — Takedown web-form automation excluded

| | |
|---|---|
| **Requirement** | SOW §8: the agent *"prepares and submits abuse/removal requests through each provider's official channel."* |
| **Delivered** | Email submission and API submission are automated. For providers accepting only a web form, the system produces a complete, copy-ready submission for an analyst to lodge manually (approximately one minute of work). |
| **Reason** | Automated third-party form filling is fragile (forms change, CAPTCHAs appear) and may breach provider terms of service. The SOW itself requires submissions to be indistinguishable in quality from a human analyst's; a brittle automation that fails silently serves that goal worse than a prepared draft. |
| **Impact** | Minimal. The analyst work is paste-and-submit; all drafting, evidence assembly and tracking remain automated. |
| **Needed** | 🟡 Operator acknowledgement. |

### DEV-06 — Arabic localisation exceeds the Proposal

| | |
|---|---|
| **Requirement** | Proposal: *"UI localization-ready for Arabic."* |
| **Delivered** | Full Arabic and English localisation of console, portal and reports. |
| **Reason** | Delivery team decision; higher commercial value in the Saudi market. |
| **Impact** | Approximately 15% of delivery capacity. Displacement plan in RISK-07. |
| **Needed** | 🟡 Operator acknowledgement that this is a benefit accepted with a capacity cost, and awareness of the displacement candidates. |

---

## 3. Open Questions for the Operator

Answers are needed by the date shown. Where we have a working assumption, we proceed on it and will note it as an assumption in the affected deliverable.

| # | Question | Needed by | Working assumption |
|---|---|---|---|
| Q-01 | Which document governs the escalation timer (RISK-01)? | M0 | Proposal governs; default `hold_indefinitely` |
| Q-02 | Will you sign the Scope Reconciliation table as written? | M0 | Yes |
| Q-03 | Which Saudi data centre, and what are the server specifications? | Week 1 | Per `Architecture.md` §9.3 guidance |
| Q-04 | Microsoft 365 confirmed, and will you grant a Graph application registration constrained to four mailboxes? | Week 2 | Yes. Fallback: SMTP/IMAP with OAuth |
| Q-05 | Which LLM provider and model, and is a no-retention agreement in place? | M0 | Option B hybrid, provider per criteria in `AI_Options_Paper.md` §7 |
| Q-06 | Who is the pilot Tenant, which sector, and how many brands? | Week 2 | Financial institution, 3–5 brands |
| Q-07 | Is written brand-seed authorisation available for those brands? | Week 2 | Yes — **required before any takedown submission** |
| Q-08 | Do you hold a trusted-reporter or rights-owner relationship with any platform? It changes submission method and expected turnaround (A-07) | Week 4 | No |
| Q-09 | What is the monthly budget for domain-intelligence data feeds, if any? | Week 6 | Zero — free sources only, paid feeds reconsidered after the pilot |
| Q-10 | Report template, logos and brand assets? | Week 4 | Generic placeholder contract until supplied |
| Q-11 | Who are the escalation response contacts, and is there an on-call rotation? | Week 4 | Single contact group, no rotation |
| Q-12 | Which SIEM or ticketing tool? | Week 12 | Generic webhook + CEF covers all mainstream targets |
| Q-13 | Who performs the penetration test, and when? | Week 12 | Week 14–15, Operator-commissioned |
| Q-14 | Default data retention per Tenant? | Week 6 | 7 years |
| Q-15 | Is there a post-handover support or maintenance contract? It affects how much operational tooling we build for your team versus for ourselves | Week 8 | None assumed; documentation sized for an independent team |
| Q-16 | Will the admin console and reports be used by Arabic-only staff, or bilingual staff? It affects the RISK-07 displacement decision | Week 8 | Bilingual analysts, Arabic-reading management |
| Q-17 | Is an acceptable-use and authorisation policy in place for monitoring that may capture third-party personal data? | Week 6 | Operator's responsibility; we provide the RoPA and DPIA templates |

---

## 4. Open Technical Decisions

Ours to make, recorded so the reasoning is visible.

| # | Decision | Needed by | Current position |
|---|---|---|---|
| T-01 | **ADR-OPEN-001** — agent orchestration approach | Sprint 5, 27 Dec | **Answered in implementation: Option 1, no framework.** Built and tested ahead of the date; `AI_Build_State.md` §4 records the evidence. Awaiting signature in the ADR. |
| T-02 | CLIP model variant and whether CPU inference latency is acceptable at pilot volume | Sprint 3 | **Cannot be answered yet** — stage 2 of the ladder is not built (`AI_Build_State.md` G-4). pHash is in place and feeds scoring; nothing has been measured. |
| T-03 | Whether `pg_trgm` fuzzy matching is sufficient for feed matching or a dedicated index is needed | Sprint 2 | `pg_trgm` sufficient; benchmark against real CT volume |
| T-04 | Permutation generation priority order, so the 3,000 cap drops the least likely candidates | Sprint 2 | Weight by observed real-world abuse frequency per permutation class |
| T-05 | Whether to drop Redis in favour of a PostgreSQL-based queue | Post-M1 | Keep Redis — locks and rate-limit counters are wanted anyway (ADR-004) |
| T-06 | Evidence tiering thresholds and perceptual-hash difference threshold for retention | Sprint 3 | Local 90 days then offsite; threshold measured empirically |
| T-07 | Arabic font selection and licensing for PDF embedding | Before M2 | Open-licensed Arabic font; licence recorded in the SBOM |
| T-08 | Whether the Django Admin remains the Operator back office long-term or is progressively replaced by Next.js screens | Post-M1 | Keep for low-traffic configuration; build Next.js screens for high-traffic analyst workflows |
| T-09 | Whether to add continuous WAL archiving within the current budget | Before first regulated Tenant | **Recommend yes** — near-zero cost, largest availability gain (RISK-05) |
| T-10 | Golden dataset composition and size for the agent evaluation harness | Sprint 5 | Minimum 200 labelled findings including adversarial injection cases. **Nothing collected yet** (`AI_Build_State.md` G-3). Reviewer decisions are already recorded and are the natural source — start drawing from them now, because accumulating 200 takes calendar time. |
| T-11 | **Provider adapter approach** — how `LLMProvider` actually reaches a model | Before any real inference | **Recommend P-1:** one `HttpLLMProvider` against the OpenAI-compatible contract; add a vendor-native adapter behind the same Protocol later only if a measurement justifies it. Options and reasoning in `AI_Build_State.md` §5. |
| T-12 | **Presidio** — install it, or amend the stack document to describe the pattern-and-deny-list redaction that exists | Before the first regulated tenant | Either outcome is acceptable; the current mismatch is not (`AI_Build_State.md` G-2). Unstructured person names are the uncovered case. |

---

## 5. Assumption Register

Working assumptions carried into the specification. Each will be converted to a confirmed fact or a changed plan.

| # | Assumption | Source | Confirmed |
|---|---|---|---|
| A-01 | Greenfield; no inherited code or data | Observed | ✅ |
| A-02 | Operator pays infrastructure, feeds, API fees, LLM usage and penetration testing | Proposal | ✅ |
| A-03 | Saudi data-centre server procured in week 1 | Decision | ⬜ |
| A-04 | Monthly infrastructure and LLM budget under USD 100 | Decision | ✅ |
| A-05 | Microsoft 365 with a constrained Graph registration for four mailboxes | Decision | ⬜ |
| A-06 | Report template supplied by week 4 | Proposal | ⬜ |
| A-07 | Public abuse channels unless a trusted-reporter relationship is disclosed | SOW §16 | ⬜ |
| A-08 | Pilot Tenant and written brand authorisation by week 2 | Proposal | ⬜ |
| A-09 | Meta access sufficient for Facebook and Instagram by week 8 | Proposal | ⬜ |
| A-10 | We provision controlled test domains and test accounts | Decision | ⬜ |
| A-11 | Celery + Redis; filesystem evidence storage; error tracking + logs + uptime checks | Our assumption | ✅ |
| A-12 | Default retention 7 years | Our assumption | ⬜ |
| A-13 | No high availability required for the pilot | Decision | ⬜ |
| A-14 | Documentation in English | Decision | ✅ |
| A-15 | No post-handover support contract assumed | Our assumption | ⬜ |
| A-16 | Team of three; one primary backend developer | Decision | ✅ |
| A-17 | Free data sources only at the outset (CT logs, zone files, RDAP, DNS, free enrichment tiers) | Decision | ✅ |
| A-18 | Full Arabic and English localisation in scope | Decision | ✅ |

---

## 6. Decision Log

Decisions taken, for the record.

| # | Date | Decision | Decided by | Reference |
|---|---|---|---|---|
| D-01 | 2 Nov 2026 | Team of three; one primary backend developer | Operator delivery team | — |
| D-02 | 2 Nov 2026 | Backend: Django 5 + django-ninja | Development team | ADR-001 |
| D-03 | 2 Nov 2026 | Frontend: Next.js 15 + TypeScript + Tailwind + shadcn/ui | Development team | Stack summary |
| D-04 | 2 Nov 2026 | Hosting: single dedicated server in a Saudi data centre, Coolify-managed. No hyperscaler managed services | Operator delivery team | ADR-002, RISK-03 |
| D-05 | 2 Nov 2026 | Tenancy: shared schema with PostgreSQL row-level security | Development team | Architecture §5 |
| D-06 | 2 Nov 2026 | Authentication: Django auth with optional OIDC federation. Keycloak rejected on operational cost | Development team | ADR-006 |
| D-07 | 2 Nov 2026 | LLM access: OpenAI-compatible interface behind one provider abstraction | Development team | ADR-008 |
| D-08 | 2 Nov 2026 | Escalation timeout: configurable policy, default `hold_indefinitely` | Development team, pending Operator confirmation | RISK-01 |
| D-09 | 2 Nov 2026 | Data feeds: free sources first; paid feeds reconsidered after the pilot | Operator delivery team | A-17 |
| D-10 | 2 Nov 2026 | Report templates: HTML/Jinja2 edited in-app, rendered to PDF by Playwright | Development team | ADR-010 |
| D-11 | 2 Nov 2026 | Localisation: full Arabic and English in scope | Operator delivery team | ADR-012, RISK-07 |
| D-12 | 2 Nov 2026 | Takedown submission: email primary, API where available, web forms prepared for manual lodging | Development team | DEV-05 |
| D-13 | 2 Nov 2026 | Secrets: environment variables plus application-layer envelope encryption | Operator delivery team | DEV-01 |
| D-14 | 2 Nov 2026 | Scope conflicts recorded in an explicit Scope Reconciliation table | Operator delivery team | Specification §2 |
| D-15 | 2 Nov 2026 | Backup: 6-hourly encrypted offsite dumps with monthly restore test | Development team | DEV-02 |
| D-16 | 2 Nov 2026 | EASM scope: passive only — CT-based subdomain discovery, passive DNS, RDAP. No active scanning | Operator delivery team | FR-EASM |
| D-17 | 2 Nov 2026 | Integration: generic signed webhooks plus CEF syslog, satisfying the single-connector commitment | Operator delivery team | FR-API-05, FR-API-06 |
| D-18 | 2 Nov 2026 | Escalation alerting: email with a signed, single-use, time-limited mobile decision link | Operator delivery team | FR-ESC-02 |
| D-19 | 2 Nov 2026 | Visual similarity: three-stage ladder — pHash, then CLIP embeddings, then LLM vision | Operator delivery team | FR-SCORE-07 |
| D-20 | 2 Nov 2026 | Documentation in English | Operator delivery team | A-14 |

---

*End of Open Questions, Risks, Deviations and Decision Log v1.0.*
