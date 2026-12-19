# حِصنك / Hisnak — Brand Protection Platform System Specification

| Field | Value |
|---|---|
| **Version** | 1.0 — Draft for internal review |
| **Date** | 2 November 2026 |
| **Status** | Draft — pending Operator sign-off at M0 (12 November 2026) |
| **Classification** | Confidential |
| **Supersedes** | Nothing. First specification issue. |
| **Governing documents** | `Brand_Protection_SOW_EN.docx` (client scope, 27 Sep 2026); `Brand_Protection_Platform_Proposal.pdf` (our commercial and technical commitment, 29 Oct 2026) |
| **Conflict rule** | Where the SOW and the Proposal differ, **the Proposal governs** (it is the later, signed commercial commitment). Every known difference is listed in §2. |

**Audience:** the development team; the Operator's project sponsor; the Operator's GRC/legal function for the compliance sections.

---

## 1. Purpose and Product Definition

### 1.1 What this product is

A **multi-tenant brand protection platform**, **حِصنك** (Hisnak — "your fortress"), operated by a Managed Security Service Provider (the **Operator**) on behalf of its clients (**Tenants**), typically Saudi financial and regulated institutions.

The platform continuously discovers digital abuse of a Tenant's brand, collects legally usable evidence, classifies severity, prepares provider-appropriate takedown requests for human approval, tracks those requests to resolution, and reports to the Tenant — with AI agents performing triage, investigation, drafting and summarisation under human oversight.

### 1.2 What this product is not

- It is not a tool a single company installs to protect itself. The Operator is the primary user; Tenants are consumers of the service.
- It is not an autonomous enforcement system. No consequential external action occurs without a human Approver (§FR-ESC, §FR-TKD).
- It is not a certified compliance product. It provides the **technical controls** that let the Operator evidence compliance; certification applies to the Operator's management system, not to this software (SOW §13 note).
- It does not guarantee takedown outcomes. Providers retain sole discretion (SOW §17).

### 1.3 MVP-first principle

This specification is ordered and tagged so that the **M1 MVP (24 December 2026)** is unambiguous and self-contained. Requirements tagged `[M2]`, `[M3]`, `[M4]` or `[P2]` must not block M1. Any requirement that can be deferred without breaking the M1 acceptance criteria (§9) has been deferred.

---

## 2. Scope Reconciliation (SOW vs Proposal vs Agreed)

This table is the authoritative scope statement. It must be reviewed and signed by the Operator at M0.

| # | SOW requirement | Proposal commitment | **Agreed 4-month scope** | Notes |
|---|---|---|---|---|
| 1 | Domains & websites: typosquat, phishing, cloned login pages, fraudulent job pages | M1 | ✅ **In scope — M1** | Full coverage |
| 2 | Social: Meta, X, LinkedIn, TikTok, Snapchat, YouTube (6 platforms) | "Facebook and Instagram impersonation monitoring"; explicitly *"Not in this phase: other social platforms"* | ⚠️ **Meta only (Facebook + Instagram) — M2** | **Requires written scope amendment.** Connector framework built to accept the other five in Phase 2. |
| 3 | App stores: Apple + Google Play clone/trojanised apps | Explicitly *"Not in this phase"* | ❌ **Phase 2** | **Requires written scope amendment.** |
| 4 | Dark web & paste sites: leaked credentials, PII, brand mentions | Explicitly *"Not in this phase"* | ❌ **Phase 2** | **Requires written scope amendment.** Pro/Enterprise packages advertise this — see §6 risk note. |
| 5 | On-premise containerised package (Docker Compose + Helm) | Explicitly *"Not in this phase"*; but *"all components containerized so on-premise can follow"* | ⚠️ **Architecture-ready, not delivered.** Phase 2. | Enforced by ADR-002 (no managed-cloud dependencies). Compose file maintained from M0 as the dev environment, so the on-prem path is continuously proven. |
| 6 | Identity-exploitation escalation: after a 30-minute hold with no response, *"the AI agent proceeds automatically"* | *"Human approval: takedowns and other consequential actions always wait for an Approver; **no timer approves them**"* | ⚠️ **Configurable policy. Default = `hold_indefinitely` (Proposal behaviour).** `auto_proceed` is implemented but disabled by default. | **Direct contradiction. Requires written confirmation.** See `Open_Questions_and_Risks.md` RISK-01. |
| 7 | Active scanning | Explicitly *"Not in this phase"* | ❌ **Out of scope permanently (this engagement)** | Passive collection and ordinary page retrieval only. |
| 8 | Self-service (unmanaged) tier where clients configure their own limits | Not mentioned | ❌ **Phase 2** | Data model supports it; no UI delivered. |
| 9 | — (not in SOW) | EASM / external asset discovery — M2 | ✅ **In scope — M2, passive only** | Scope defined in §FR-EASM. |
| 10 | — (not in SOW) | Search assistant agent — M2 | ✅ **In scope — M2** | |
| 11 | — (not in SOW) | SIEM or ticketing connector (one) — M3 | ✅ **In scope — M3** | Delivered as generic webhook + syslog/CEF, which satisfies "one connector" and covers more targets. |
| 12 | — (not in SOW) | Client portal — M2 | ✅ **In scope — M2** | |
| 13 | UI Arabic support | *"UI localization-ready for Arabic"* (ready, not localized) | ✅ **Full Arabic + English UI and reports — in scope** | **Scope increase beyond the Proposal**, accepted by the Operator's delivery team. Cost ≈ 2–3 weeks (~15% of capacity). See `Open_Questions_and_Risks.md` RISK-07 for the displacement plan. |
| 14 | Dedicated secrets manager; *"never stored in application config files"* | Not detailed | ⚠️ **Deviation: environment variables + application-layer envelope encryption + access logging** | **Requires GRC acknowledgement before any regulated Tenant.** Compensating controls in §7.4. |
| 15 | Backup, restore and disaster-recovery procedure | *"backup restore works"* is an M3 acceptance condition | ⚠️ **RPO 6h / RTO ~4h on a single server** | Deviation from typical regulated-client expectations. See §7.6. |
| 16 | Saudi data-centre region | *"Multi-tenant SaaS on Saudi-region cloud"* | ✅ **Saudi data centre confirmed** | Single dedicated server managed with Coolify, not a hyperscaler. See `Architecture.md` §9. |

---

## 3. Actors, Roles and Permissions

### 3.1 Actors

| Actor | Description |
|---|---|
| **Operator** | The MSSP running the platform. Owns all Tenants, analysts, mailboxes and provider relationships. |
| **Tenant (Client)** | The brand owner being protected. Consumes findings and reports through the client portal. |
| **Provider** | Third party receiving takedown requests: registrar, registry, hosting provider, Meta, app store. Not a system user. |
| **AI Agent** | A non-interactive system identity. Produces structured output only; never performs an external action. |

### 3.2 Roles

| Role | Belongs to | Purpose |
|---|---|---|
| `super_admin` | Operator | Full platform control, including quota overrides, role assignment, and system configuration. |
| `operator_admin` | Operator | Tenant onboarding, asset and schedule configuration, report templates, CC lists, escalation contacts. Cannot change platform-wide system config. |
| `analyst` | Operator | Works the case queue: triage, investigate, confirm, mark false positive, draft takedowns, comment. **Cannot approve a takedown.** |
| `approver` | Operator | Approves, modifies or rejects pending takedowns and escalation actions. |
| `client_admin` | Tenant | Views own Tenant data, downloads reports, confirms remediation, manages own portal users. |
| `client_viewer` | Tenant | Read-only view of own Tenant data and reports. |
| `api_service` | Either | Machine identity for API/webhook integration, scoped to one Tenant. |

### 3.3 Permission matrix

| Capability | super_admin | operator_admin | analyst | approver | client_admin | client_viewer |
|---|:--:|:--:|:--:|:--:|:--:|:--:|
| Create/delete Tenant | ✅ | ✅ | — | — | — | — |
| Override package quota | ✅ | ✅ | — | — | — | — |
| Configure assets & scan cadence | ✅ | ✅ | — | — | — | — |
| Configure escalation policy & hold timer | ✅ | ✅ | — | — | — | — |
| Edit report template | ✅ | ✅ | — | — | — | — |
| Manage CC lists | ✅ | ✅ | — | — | — | — |
| View findings (all Tenants) | ✅ | ✅ | ✅ | ✅ | — | — |
| View findings (own Tenant) | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Triage / investigate / comment | ✅ | — | ✅ | ✅ | — | — |
| Mark false positive / add to allowlist | ✅ | — | ✅ | ✅ | — | — |
| Draft takedown | ✅ | — | ✅ | ✅ | — | — |
| **Approve / submit takedown** | ✅ | — | ❌ | ✅ | — | — |
| Decide an escalation | ✅ | — | ❌ | ✅ | — | — |
| Generate report | ✅ | ✅ | ✅ | ✅ | — | — |
| Publish/send report | ✅ | ✅ | — | — | — | — |
| Download own reports | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Confirm remediation of a finding | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| Export findings data | ✅ | ✅ | ✅ | ✅ | ✅ (own) | — |
| View audit log | ✅ | ✅ (own Tenants) | — | — | ✅ (own Tenant access events) | — |
| Manage users & roles | ✅ | ✅ (Tenant users) | — | — | ✅ (own portal users) | — |

**FR-RBAC-01** Separation of duties is enforced: the user who created or last edited a takedown draft **cannot** be the user who approves it. Configurable per Tenant (`four_eyes_required`, default `true`); disabling it is an audited configuration change.

**FR-RBAC-02** Every authorisation decision is made **server-side** against the authenticated principal's role **and** tenant. UI-level hiding is never the control.

**FR-RBAC-03** Agents execute with a dedicated service principal scoped to a single Tenant for the duration of one task. An agent can never read across Tenants.

---

## 4. System Context

```mermaid
graph TB
    subgraph External["External sources (read)"]
        CT["Certificate Transparency logs"]
        NRD["Newly-registered-domain zone files"]
        RDAP["RDAP / WHOIS"]
        DNS["DNS resolvers"]
        META["Meta Graph API"]
        ENR["URLScan / VirusTotal (free tiers)"]
        WEB["Suspect web pages"]
    end

    subgraph Platform["Hisnak — Brand Protection Platform"]
        API["Django API + Admin + Portal"]
        W["Workers: scan / capture / social / enrich / notify"]
        DB[("PostgreSQL")]
        FS[("Evidence store")]
        LLM["LLM gateway"]
    end

    subgraph Outbound["External targets (write)"]
        MAIL["Operator mailboxes via Graph API"]
        PROV["Provider abuse channels"]
        SIEM["Tenant SIEM / ticketing"]
    end

    subgraph People
        OPS["Operator analysts & approvers"]
        CLI["Tenant portal users"]
    end

    CT --> W
    NRD --> W
    RDAP --> W
    DNS --> W
    META --> W
    ENR --> W
    WEB --> W
    W <--> DB
    W --> FS
    W <--> LLM
    API <--> DB
    API --> FS
    API --> MAIL
    MAIL --> PROV
    API --> SIEM
    OPS <--> API
    CLI <--> API
```

**Trust boundary:** everything retrieved from `External sources` is **untrusted data**. It is never interpreted as an instruction, never rendered as executable content, and never passed to an LLM without being wrapped as delimited data (§FR-AI-07).

---

## 5. Functional Requirements

Requirement IDs are stable. Milestone tags: `[M1]` MVP, `[M2]`, `[M3]`, `[M4]`, `[P2]` Phase 2 (not delivered in this engagement).

### 5.1 Tenancy and Onboarding — `FR-TEN`

| ID | Requirement | Milestone |
|---|---|---|
| FR-TEN-01 | An `operator_admin` can create a Tenant end-to-end with no developer involvement: name, package tier, contacts, assets, cadence, quotas, report template, CC lists, escalation policy. | M1 |
| FR-TEN-02 | Every data row that belongs to a Tenant carries a non-nullable `tenant_id`. | M1 |
| FR-TEN-03 | Tenant isolation is enforced by PostgreSQL row-level security, not only by application queries. A query issued without a tenant context returns zero rows. | M1 |
| FR-TEN-04 | Evidence files are stored under a per-Tenant path prefix and encrypted with a per-Tenant data encryption key. | M1 |
| FR-TEN-05 | Tenant lifecycle states: `onboarding`, `active`, `suspended`, `offboarding`, `closed`. Scans stop in `suspended` and later; data is retained per the retention policy. | M2 |
| FR-TEN-06 | A Tenant requires a stored **brand-seed authorisation** record (uploaded document, authorising party, effective and expiry dates) before any takedown may be submitted on its behalf. Submission is blocked without it. | M2 |
| FR-TEN-07 | Self-service tier where a Tenant configures its own asset counts and takedown allowance. | P2 |

### 5.2 Asset Management — `FR-AST`

| ID | Requirement | Milestone |
|---|---|---|
| FR-AST-01 | Asset types: `brand_term`, `domain` (owned/legitimate), `social_handle`, `executive`, `app_identifier` *(P2)*, `email_domain`. | M1 |
| FR-AST-02 | Each monitored asset holds: label, type, value, cadence override, severity-rule override, active flag, created-by, created-at. | M1 |
| FR-AST-03 | **Allowlist:** every Tenant has a maintained list of legitimate domains, subdomains, social handles and IP ranges that must never raise a finding. Sources: onboarding entry, EASM discovery, analyst action. | M1 |
| FR-AST-04 | **Suppression list:** findings an analyst has marked false positive are suppressed for a configurable period (default 180 days) and re-raised only if materially changed. | M1 |
| FR-AST-05 | Brand assets for visual comparison: official logo files, reference screenshots of real login pages, brand colour values. Required at onboarding. | M1 |
| FR-AST-06 | Executive list per Tenant (name, role, official handles) for impersonation detection. | M2 |
| FR-AST-07 | Asset changes are audited (who, what, from, to, when). | M1 |

### 5.3 Scan Scheduling — `FR-SCH`

| ID | Requirement | Milestone |
|---|---|---|
| FR-SCH-01 | Cadence options: `hourly`, `every_6h`, `every_12h`, `daily`, `weekly`. | M1 |
| FR-SCH-02 | Cadence is configurable **per Tenant and per asset type**, and independently overridable **per individual asset**. Resolution order: asset override → tenant+asset-type → tenant default → package minimum. | M1 |
| FR-SCH-03 | The effective cadence may never be faster than the Tenant's package minimum (§6) unless a quota override is recorded. | M1 |
| FR-SCH-04 | Scheduling is stored in the database and editable from the admin console without a deployment. | M1 |
| FR-SCH-05 | Per-Tenant job queues with fair scheduling: one Tenant's large scan cannot starve another's. | M1 |
| FR-SCH-06 | Global and per-source rate limits are respected (external feeds, Meta API, enrichment APIs). Exceeding a limit defers work; it never drops it silently. | M1 |
| FR-SCH-07 | A scan run records: id, tenant, trigger (`scheduled`/`manual`/`retry`), start, end, status, assets checked, candidates produced, errors. Visible in the admin console. | M1 |
| FR-SCH-08 | A failed scan run is retried with exponential backoff, and raises an operational alert after a configurable number of consecutive failures (default 3). | M1 |

### 5.4 Domain and Website Detection — `FR-DOM`

| ID | Requirement | Milestone |
|---|---|---|
| FR-DOM-01 | **Permutation generation** from each brand term, covering: character omission, insertion, repetition, transposition, replacement (keyboard-adjacency); **homoglyph** substitution (Latin/Cyrillic/Greek confusables); bitsquatting; hyphen insertion and removal; pluralisation; vowel swap; **combosquatting** with a configurable keyword dictionary (`login`, `secure`, `verify`, `support`, `account`, `app`, `pay`, `careers`, and Arabic equivalents); TLD swap across a configurable TLD list (including `.sa`, `.com.sa`); subdomain abuse patterns. | M1 |
| FR-DOM-02 | **IDN / Arabic-script support:** permutations and matching cover Arabic-script domains and their punycode forms. Punycode is normalised and displayed with an explicit confusable warning. | M1 |
| FR-DOM-03 | Permutation count per brand term is capped by a configurable limit (default 3,000) with a documented generation priority, so the cap removes the least likely candidates first. | M1 |
| FR-DOM-04 | **Certificate Transparency monitoring:** CT logs are polled continuously; certificates whose SAN entries match a permutation or a fuzzy brand pattern produce a candidate. | M1 |
| FR-DOM-05 | **Newly registered domain monitoring:** daily NRD/zone-file ingestion matched against permutations and fuzzy brand patterns. | M1 |
| FR-DOM-06 | **RDAP/WHOIS resolution** on each candidate: registrar, registrant (where disclosed), creation/update dates, nameservers, status codes. RDAP is primary; WHOIS is the fallback. | M1 |
| FR-DOM-07 | **DNS resolution:** A/AAAA, CNAME, MX, TXT, NS. The presence of MX records is a severity factor (indicates mail capability for phishing). | M1 |
| FR-DOM-08 | **Liveness check:** HTTP/HTTPS retrieval of the candidate, following redirects, recording the final URL and the full redirect chain. | M1 |
| FR-DOM-09 | Candidates are classified by hosting state: `unregistered`, `registered_no_dns`, `parked`, `live_content`, `live_login_form`, `redirects_to_legitimate`. | M1 |
| FR-DOM-10 | Detection of phishing indicators on live pages: credential input fields, brand-name occurrence in text or title, copied favicon, copied logo, form action pointing to a third-party host, obfuscated JavaScript. | M1 |
| FR-DOM-11 | Fraudulent job-offer page detection via content keyword rules (brand name + recruitment terms + an external contact channel). | M2 |
| FR-DOM-12 | Brand mentions on legitimate shared hosts (free site builders, paste sites) are detectable through CT and enrichment sources. | M2 |
| FR-DOM-13 | No port scanning, vulnerability probing or credential submission is ever performed. Pages are retrieved exactly as an ordinary visitor would. | M1 |

### 5.5 Page Capture and Evidence — `FR-CAP`

| ID | Requirement | Milestone |
|---|---|---|
| FR-CAP-01 | Capture is performed by a headless browser in an isolated container: non-root user, read-only root filesystem, no host mounts, dropped capabilities, constrained CPU/memory, and **restricted network egress**. | M1 |
| FR-CAP-02 | Each capture produces: full-page PNG, viewport PNG, rendered DOM HTML, HTTP response headers, redirect chain, TLS certificate chain, HAR, DNS snapshot, RDAP snapshot, capture timestamp (UTC), capturing agent version. | M1 |
| FR-CAP-03 | Every evidence object is stored with a **SHA-256 content hash** recorded at write time. The hash is verified on every read and on every inclusion in a report or takedown. | M1 |
| FR-CAP-04 | Evidence objects are **immutable**. Re-capture creates a new object; it never overwrites. | M1 |
| FR-CAP-05 | Evidence rows participate in a **hash chain**: each row stores the hash of the previous evidence row for the Tenant, so deletion or reordering is detectable. | M1 |
| FR-CAP-06 | Captured HTML and scripts are stored as inert blobs. The UI never renders captured content as live HTML; screenshots are shown as images, HTML is shown as escaped text or in a sandboxed `iframe` with scripting disabled. | M1 |
| FR-CAP-07 | Re-capture on a schedule while a case is open (default every 6 hours for 7 days, then daily). A new capture is retained only when a perceptual-hash difference exceeds a threshold, or on the first capture, or on a state change. | M1 |
| FR-CAP-08 | Capture failures (timeout, TLS error, blocked, 4xx/5xx) are recorded as evidence of the attempt, with the reason. | M1 |
| FR-CAP-09 | Maximum capture concurrency is configurable (default 2) to fit the deployment's resources. | M1 |
| FR-CAP-10 | RFC-3161 trusted timestamping of evidence hashes. | P2 |

### 5.6 Social Media Detection (Meta) — `FR-SOC`

| ID | Requirement | Milestone |
|---|---|---|
| FR-SOC-01 | Detection uses **Meta official APIs only**, within Meta's terms and rate limits. No scraping, no automated browsing of authenticated Meta surfaces, under any circumstances. | M2 |
| FR-SOC-02 | Entities covered: Facebook Pages, Instagram accounts. | M2 |
| FR-SOC-03 | Matching: brand name and variants, executive names, official handle look-alikes, profile-image similarity against the Tenant's brand assets. | M2 |
| FR-SOC-04 | Arabic-language matching is supported, including transliteration variants of the brand and executive names. | M2 |
| FR-SOC-05 | Official Tenant handles are allowlisted and never raise a finding. | M2 |
| FR-SOC-06 | Evidence for a social finding: profile screenshot, account identifier, display name, handle, follower count, creation date where available, post samples where available, capture timestamp and hash. | M2 |
| FR-SOC-07 | Severity factors: active messaging of targets, use of official logo, claims of official status, payment solicitation, executive impersonation. | M2 |
| FR-SOC-08 | The connector exposes a documented **capability matrix** stating which detections are available at the Operator's current Meta access level, so a reduced access level degrades the feature set visibly rather than silently. | M2 |
| FR-SOC-09 | X, LinkedIn, TikTok, Snapchat, YouTube connectors. | P2 |

### 5.7 External Asset Discovery (EASM) — `FR-EASM`

Scope: **passive only.** Purpose is twofold — give the Tenant an inventory (NCA ECC asset-management control) and automatically build the allowlist that suppresses the platform's largest false-positive source.

| ID | Requirement | Milestone |
|---|---|---|
| FR-EASM-01 | Subdomain discovery for Tenant-owned domains from Certificate Transparency logs. | M2 |
| FR-EASM-02 | Passive DNS and RDAP enrichment of discovered hosts. | M2 |
| FR-EASM-03 | Discovered assets are presented for Operator/Tenant classification: `owned_confirmed`, `owned_unconfirmed`, `third_party`, `not_ours`. Confirmed assets are added to the allowlist automatically. | M2 |
| FR-EASM-04 | Certificate expiry and certificate-issuer anomalies on owned assets are surfaced as informational findings. | M2 |
| FR-EASM-05 | No port scanning, service fingerprinting beyond ordinary page retrieval, or vulnerability assessment. | M2 |

### 5.8 Risk Scoring and Classification — `FR-SCORE`

| ID | Requirement | Milestone |
|---|---|---|
| FR-SCORE-01 | Severity levels: `informational`, `low`, `medium`, `high`, `critical`. | M1 |
| FR-SCORE-02 | Scoring is an **explainable weighted rule engine**. Every score carries the list of contributing factors with their individual weights. No opaque model output ever sets a severity. | M1 |
| FR-SCORE-03 | Rules and weights are stored as data and editable by `super_admin` from the admin console, with change audit. | M1 |
| FR-SCORE-04 | Mandatory rule: a live page presenting a credential input form with visual or textual similarity to the Tenant's brand is classified **`high` or above**. | M1 |
| FR-SCORE-05 | Mandatory rule: a verified active executive-impersonation account that is messaging targets is classified **`critical`**. | M2 |
| FR-SCORE-06 | Severity may be overridden manually by an `analyst` or `approver`; the override records the actor, the previous value, the new value and a mandatory reason. | M1 |
| FR-SCORE-07 | **Stage 1 built; stages 2–3 not — `AI_Build_State.md` G-4.** **Visual similarity**, three stages, cheapest first: (1) perceptual hash screening against reference screenshots and logos; (2) CLIP image-embedding cosine similarity stored in `pgvector`; (3) LLM vision description and similarity explanation, invoked **only** on candidates that pass stages 1–2. | M1 (stages 1–2), M2 (stage 3) |
| FR-SCORE-08 | Textual/DOM similarity: title and heading comparison, form-field name comparison, DOM structure fingerprint, favicon hash. | M1 |

### 5.9 Deduplication and Case Management — `FR-CASE`

| ID | Requirement | Milestone |
|---|---|---|
| FR-CASE-01 | **Identity key:** `tenant_id` + `asset_type` + `normalised_identifier` (registrable apex domain for domains; `platform` + `account_id` for social). Repeat detections of the same identity across scan cycles update the existing case; they never create a second case. | M1 |
| FR-CASE-02 | Case states: `new` → `triaged` → `investigating` → `confirmed` → `takedown_drafted` → `pending_approval` → `submitted` → `under_review` → `resolved_removed` \| `resolved_rejected` \| `closed_false_positive` \| `closed_no_action` \| `reopened`. | M1 |
| FR-CASE-03 | Every state transition records: actor (user or agent), timestamp, previous state, new state, reason. Transitions are append-only. | M1 |
| FR-CASE-04 | A case holds its full detection history: every scan that observed it, every capture, every severity change, every action. | M1 |
| FR-CASE-05 | Comments support `internal` and `client_visible` visibility. Client-visible comments appear in the Tenant portal. | M2 |
| FR-CASE-06 | **Campaign grouping:** cases are linkable into a Campaign when they share infrastructure (certificate, nameserver, IP, registrant, hosting ASN) or content fingerprint. Links carry a confidence level and the shared attribute that produced them. | M2 |
| FR-CASE-07 | A closed case that is detected again live is automatically `reopened` with a new detection entry, not duplicated. | M1 |
| FR-CASE-08 | Bulk actions (close, mark false positive, change severity, assign) operate on a selection, and write one audit record **per affected case**. | M2 |
| FR-CASE-09 | Case assignment to an analyst, manual in M1. | M1 |
| FR-CASE-10 | **Case review queue:** a single screen surfacing everything awaiting a human decision — pending escalations, pending takedown approvals, rejected takedowns, ambiguous inbound replies, stale cases. | M1 |

### 5.10 AI Agents — `FR-AI`

> **Build state.** The orchestration for every requirement in this section is
> built and tested, but no real `LLMProvider` exists — only a deterministic
> mock — so nothing here can presently reach a model. FR-AI-08's redaction
> runs without its named-entity stage, and FR-AI-11's evaluation harness is
> not built. See `AI_Build_State.md`.

All agents are **reasoning-only**: they consume data and emit validated structured output. The application code performs every action.

| ID | Requirement | Milestone |
|---|---|---|
| FR-AI-01 | **Triage agent.** Input: a new finding with its evidence. Output: abuse type, proposed severity, score-factor explanation, duplicate candidate reference, confidence. Output is a proposal; no case is closed and no severity is finalised without analyst review. | M2 |
| FR-AI-02 | **Investigation agent.** Input: a case an analyst has opened. Output: an evidence summary, related-case suggestions with the shared attribute and a confidence level, and suggested next steps. Every assertion must cite a specific evidence object id. Inferences are explicitly labelled as inferences. | M2 |
| FR-AI-03 | **Search assistant.** Natural-language questions over the findings database. The model emits a **constrained filter expression**, never SQL. Results are produced by the normal authorised query path, so the user sees only data their role and tenant permit. | M2 |
| FR-AI-04 | **Takedown agent.** Input: a confirmed case. Output: a provider-appropriate draft (recipient channel, subject, body, evidence manifest, reporting-party block) with unrelated personal data redacted. The draft always enters the approval queue. | M3 |
| FR-AI-05 | **Reporting agent.** Input: verified case data for a period. Output: an executive summary that separates confirmed facts from unconfirmed items and makes no claim unsupported by a cited case or evidence object. | M3 |
| FR-AI-06 | **Audit record per invocation:** provider, model identifier, model version, prompt template id and version, input references (ids, not copies), raw output, parsed output, confidence, token usage, latency, cost, reviewer decision, resulting action. | M2 |
| FR-AI-07 | **Untrusted input handling:** all collected page content, post text and documents are passed inside explicit data delimiters with a standing instruction that content within them is data only. Collected content is never concatenated into the instruction portion of a prompt. | M2 |
| FR-AI-08 | **Redaction before inference:** personal data and credentials are removed or tokenised before any prompt leaves the process, and re-hydrated locally after the response returns. Redaction is mandatory and not bypassable by configuration. | M2 |
| FR-AI-09 | **Schema enforcement:** output is validated against a declared schema. Invalid output is retried a bounded number of times, then the finding is routed to human review and flagged `agent_unavailable`. | M2 |
| FR-AI-10 | **Fallback:** if the LLM provider is unavailable, rule-based detection, scoring and case creation continue unaffected. Affected cases are flagged as lacking agent enrichment, and the gap is visible in the admin console. | M2 |
| FR-AI-11 | **Quality measurement:** precision, recall, false-positive rate and unsupported-claim rate are measured against a maintained golden dataset before any prompt or model change is released. | M3 |
| FR-AI-12 | An agent's output may always be rejected by a human. A rejection is recorded and feeds the evaluation set. | M2 |

### 5.11 Identity-Exploitation Escalation — `FR-ESC`

Applies to findings classified as **active** identity or credential exploitation: a live credential-harvesting page, a verified fraudulent executive account actively messaging targets, or confirmed customer credentials being actively traded.

| ID | Requirement | Milestone |
|---|---|---|
| FR-ESC-01 | On detection, the platform immediately notifies the Operator's designated response contacts with case details, evidence links and the **proposed action** stated explicitly. | M3 |
| FR-ESC-02 | Notification is by email, plus an optional webhook. The email contains a signed, single-use, time-limited link to a mobile-first decision page. | M3 |
| FR-ESC-03 | A **hold timer** starts on notification. Default 30 minutes; configurable per Tenant and per severity. | M3 |
| FR-ESC-04 | An authorised responder may `approve`, `modify` or `cancel` within the hold window. The decision records the actor, the timestamp and any modification. | M3 |
| FR-ESC-05 | **Timeout policy** is configurable per Tenant and per action type: `hold_indefinitely` (**default**) keeps the case pending human decision indefinitely; `auto_proceed` executes the proposed action on expiry. | M3 |
| FR-ESC-06 | When `auto_proceed` is enabled and fires, the resulting action is logged as the **distinct event type `acted_on_timeout`**, never as a human approval, and is visibly distinguishable in the audit trail and in reports. | M3 |
| FR-ESC-07 | Changing the timeout policy is an audited configuration change recording actor, Tenant, previous value, new value and timestamp. | M3 |
| FR-ESC-08 | An escalation ladder notifies a secondary contact group if no primary contact has responded after a configurable fraction of the hold window (default 50%). | M3 |
| FR-ESC-09 | All escalation notifications, responses, non-responses and resulting actions are retained as compliance evidence for the Tenant's full retention period. | M3 |

### 5.12 Takedown — `FR-TKD`

| ID | Requirement | Milestone |
|---|---|---|
| FR-TKD-01 | **Provider playbook registry.** Each playbook declares: provider identity, matching rules (registrar name, nameserver pattern, ASN, hosting provider, platform), submission channel and address, required evidence set, required fields, language, expected response time, escalation path, and the citation for the policy it relies on. | M3 |
| FR-TKD-02 | M3 playbook coverage: at least the ten highest-volume domain registrars and hosting providers observed in the pilot, plus Meta. The registry is data, extensible without code changes. | M3 |
| FR-TKD-03 | **Submission channels:** email to the provider's published abuse address (primary); provider API where one exists; and for providers that accept only a web form, the system produces a complete, copy-ready submission for an analyst to lodge manually. Automated web-form filling is **out of scope**. | M3 |
| FR-TKD-04 | Each submission **truthfully identifies** the reporting organisation and the brand owner on whose behalf the report is filed, and references the stored brand-seed authorisation. The platform never conceals the reporting party or misstates authority. | M3 |
| FR-TKD-05 | Drafts are written in natural, provider-appropriate prose and formatted to the provider's required structure — the quality a human analyst would produce — not a generic bulk template. | M3 |
| FR-TKD-06 | Evidence is attached automatically per the playbook's required set: screenshots, URLs, RDAP record, DNS record, timestamps, and a written justification. Each attachment's SHA-256 is recorded in the submission record. | M3 |
| FR-TKD-07 | Unrelated personal data visible in the evidence is redacted before attachment. | M3 |
| FR-TKD-08 | **No submission occurs without an Approver's acceptance.** This is enforced server-side in the state machine, not in the UI. | M3 |
| FR-TKD-09 | Submission states: `drafted`, `pending_approval`, `approved`, `submitted`, `acknowledged`, `under_review`, `removed`, `rejected`, `no_response`, `escalated`, `withdrawn`. | M3 |
| FR-TKD-10 | Outbound submissions are sent from a dedicated Operator mailbox with a case reference in the subject, and inbound replies are threaded back to the submission by message id and reference headers. | M3 |
| FR-TKD-11 | Automatic re-verification that the abusive content is actually gone, on a schedule (default every 6 hours for 7 days, then daily until closure). Resolution is set from observed state, not from the provider's claim alone. | M3 |
| FR-TKD-12 | Escalation to a human analyst after a configurable number of business days with no provider response (default 5), or immediately after a second rejection. | M3 |
| FR-TKD-13 | Every takedown event — draft created, edited, approved, submitted, provider reply received, state changed, resolved — is appended to the case history. | M3 |
| FR-TKD-14 | Takedown quota is consumed by the **first submission per case**; re-submissions and escalations on the same case do not consume additional quota. When a Tenant's monthly quota is exhausted, further drafts are produced and queued, the Operator is notified, and nothing is silently dropped. | M3 |
| FR-TKD-15 | A **provider sandbox mode** routes submissions to an Operator-controlled test address instead of the real provider, for acceptance testing and demonstrations. Sandbox submissions are clearly marked and excluded from quota and from client reporting. | M3 |
| FR-TKD-16 | Draft cease-and-desist generation is available as a document output. Issuance of formal legal correspondence remains a human function and is explicitly out of scope. | M3 |

### 5.13 Reporting — `FR-REP`

| ID | Requirement | Milestone |
|---|---|---|
| FR-REP-01 | **Named report instance:** every generated report is stored with an Operator-assigned name, the Tenant, the reporting period, the generation timestamp, the generating user, the template id **and template version**, and a content hash. | M1 |
| FR-REP-02 | Name is auto-suggested (`{tenant}_{period}_v{n}`) and editable before generation. | M1 |
| FR-REP-03 | **Two output modes:** `detailed` (all findings, evidence references, case history) and `executive_summary` (headline metrics and top risks). Both are generable on demand from the findings database, independently of any scheduled client report. | M1 |
| FR-REP-04 | **Template engine:** templates are HTML with a documented placeholder set, editable from the admin console by an `operator_admin` with a live preview, and versioned. Routine template edits require no developer involvement and no deployment. | M1 |
| FR-REP-05 | Placeholder set covers at minimum: Tenant name and logo, Operator logo, reporting period, findings table (filterable by severity and type), severity distribution chart, trend chart, case detail blocks, takedown status table, narrative sections, and report metadata (name, version, generation date, hash). | M1 |
| FR-REP-06 | Charts are rendered server-side as inline SVG. No client-side JavaScript is required to view a report. | M1 |
| FR-REP-07 | **Primary output format is PDF.** Underlying data is additionally exportable as CSV and XLSX. | M1 |
| FR-REP-08 | Reports support **Arabic and English**, including right-to-left layout, correct Arabic text shaping, and embedded Arabic fonts. Report language is a per-Tenant setting with a per-report override. | M2 |
| FR-REP-09 | **Immutability:** once a report is issued, it cannot be edited. A correction is a new version. Prior versions remain retrievable with their issue dates. | M1 |
| FR-REP-10 | The PDF footer of every page carries the report name, version, generation timestamp and content hash. | M1 |
| FR-REP-11 | Scheduled generation per Tenant (weekly/monthly), plus on-demand generation at any time. | M2 |
| FR-REP-12 | Report generation is an asynchronous job with visible progress and failure reporting; a large report never blocks a web request. | M1 |

### 5.14 Client Communication — `FR-COM`

| ID | Requirement | Milestone |
|---|---|---|
| FR-COM-01 | Outbound mail is sent from Operator-owned mailboxes over Microsoft Graph (cloud) or SMTP (on-premise), behind a single provider interface. | M1 |
| FR-COM-02 | Four mailbox roles: `reports@` (report delivery), `takedowns@` (provider correspondence), `alerts@` (escalations), `noreply@` (system notifications). | M1 |
| FR-COM-03 | Graph application permissions are constrained by an **ApplicationAccessPolicy** limited to the platform's own mailboxes. The platform must not hold tenant-wide mailbox access. | M1 |
| FR-COM-04 | **Per-Tenant, per-report-type CC and BCC lists**, editable by an `operator_admin` without developer involvement. | M1 |
| FR-COM-05 | **Auto-acknowledgement:** inbound replies to `reports@` and `takedowns@` are parsed. A reply that clearly confirms remediation updates the related case to a remediation-confirmed state and triggers a confirmation reply. | M3 |
| FR-COM-06 | An ambiguous inbound reply is **never guessed**. It is routed to the case review queue (FR-CASE-10) for human handling, and no automatic state change occurs. | M3 |
| FR-COM-07 | Every inbound and outbound message is stored against its case or report id with sender, recipients, timestamp, subject, body and attachment hashes — independently of the Operator's ordinary mail client. | M1 |
| FR-COM-08 | Correspondence language is a per-Tenant setting (Arabic or English) with a per-message override. | M2 |
| FR-COM-09 | SPF, DKIM and DMARC must be correctly configured on the sending domain. This is verified at M0 and re-verified before M3 (deliverability directly affects takedown success). | M0 |
| FR-COM-10 | In-app notifications mirror email notifications for Operator users. | M2 |

### 5.15 Findings Database and Export — `FR-FDB`

Distinct from the reporting module: a complete, queryable record of all activity, available at any time.

| ID | Requirement | Milestone |
|---|---|---|
| FR-FDB-01 | Every scan run, every asset checked, every candidate evaluated, every finding raised and every action taken is persisted per Tenant. | M1 |
| FR-FDB-02 | Search and filter by asset type, severity, status, date range, provider, campaign and free text. | M1 |
| FR-FDB-03 | **On-demand export** in detailed (raw, full history) or summary (aggregated) form, as CSV, XLSX or JSON, producible for any Tenant at any time independently of scheduled reports. | M1 |
| FR-FDB-04 | Large exports run asynchronously and are delivered as a time-limited, access-controlled download link. | M1 |
| FR-FDB-05 | **Immutable audit log** of who accessed or exported Tenant data, when, which Tenant, which records, and the delivery destination. | M1 |
| FR-FDB-06 | Retention is configurable per Tenant, default **7 years** (aligned to Saudi financial record-keeping expectations). | M1 |
| FR-FDB-07 | At the end of the retention period, data is archived and then purged, with the purge recorded in the audit log. | M2 |
| FR-FDB-08 | **PDPL erasure requests** are satisfied by crypto-shredding: destroying the relevant data encryption key renders the personal data unreadable while the immutable audit record of its existence and its destruction is preserved. | M2 |

### 5.16 Admin Console — `FR-ADM`

| ID | Requirement | Milestone |
|---|---|---|
| FR-ADM-01 | Tenant onboarding wizard covering every configuration item in FR-TEN-01. | M1 |
| FR-ADM-02 | Scan schedule configuration per Tenant and per asset. | M1 |
| FR-ADM-03 | **Quota override panel:** every limit in §6 independently editable per Tenant, with a visible change history showing who changed it, from what value, to what value, and when. | M1 |
| FR-ADM-04 | Report template management: create, edit with live preview, version, assign to Tenant. | M1 |
| FR-ADM-05 | CC/BCC list management per Tenant per report type. | M1 |
| FR-ADM-06 | Escalation configuration: contacts, hold-timer defaults, per-severity overrides, timeout policy. | M3 |
| FR-ADM-07 | Case review queue (FR-CASE-10). | M1 |
| FR-ADM-08 | Operational health view: scan run history and failures, queue depth, provider rate-limit state, LLM availability and spend, mailbox connectivity, last backup and last restore test. | M1 |
| FR-ADM-09 | User and role management, including Tenant portal users. | M1 |
| FR-ADM-10 | Scoring rule and weight editor. | M2 |
| FR-ADM-11 | Provider playbook editor. | M3 |
| FR-ADM-12 | Audit log viewer with filtering and export. | M2 |

### 5.17 Client Portal — `FR-POR`

| ID | Requirement | Milestone |
|---|---|---|
| FR-POR-01 | Tenant users see a dashboard of their own findings, cases, severity distribution and takedown status. | M2 |
| FR-POR-02 | Case detail view with evidence (screenshots as images, HTML as escaped text), case history and client-visible comments. | M2 |
| FR-POR-03 | Report list and download for the Tenant's own reports. | M2 |
| FR-POR-04 | A Tenant user may confirm remediation of a finding, which updates case state and is recorded with their identity. | M2 |
| FR-POR-05 | A Tenant user may comment on a case; comments are visible to Operator analysts. | M2 |
| FR-POR-06 | Asset inventory view from EASM with classification actions. | M2 |
| FR-POR-07 | The portal never exposes another Tenant's data, internal comments, provider correspondence, or agent audit internals. | M2 |

### 5.18 API and Integrations — `FR-API`

| ID | Requirement | Milestone |
|---|---|---|
| FR-API-01 | **Versioned REST API** (`/api/v1/`) exposing the same contracts the console and portal consume. API-first: no console-only backend behaviour. | M1 |
| FR-API-02 | Machine-readable OpenAPI schema published and kept current automatically. | M1 |
| FR-API-03 | Authentication by per-Tenant API key or OIDC bearer token; every request is authorised against role and tenant. | M1 |
| FR-API-04 | Rate limiting per API key, with standard rate-limit response headers. | M2 |
| FR-API-05 | **Outbound webhooks** with HMAC signatures, delivery retries and a delivery log. Events: `finding.created`, `finding.severity_changed`, `case.state_changed`, `escalation.triggered`, `escalation.decided`, `takedown.submitted`, `takedown.resolved`, `report.published`. | M3 |
| FR-API-06 | **Syslog output in CEF format** for SIEM ingestion, configurable per Tenant. Together with FR-API-05 this constitutes the contracted SIEM/ticketing connector. | M3 |
| FR-API-07 | Connector health status, rate-limit state and retry counters are visible in the admin console for every configured integration. | M3 |

### 5.19 Internationalisation — `FR-I18N`

| ID | Requirement | Milestone |
|---|---|---|
| FR-I18N-01 | No user-facing string is hard-coded. All strings live in translation catalogues from the first commit. | M1 |
| FR-I18N-02 | Layout uses CSS logical properties so that right-to-left rendering follows from the document direction attribute without per-component rework. | M1 |
| FR-I18N-03 | Full Arabic and English translation of the admin console and client portal. | M3 |
| FR-I18N-04 | Arabic and English report rendering with correct shaping, RTL layout and embedded fonts. | M2 |
| FR-I18N-05 | Locale-aware dates, numbers and timezone display. Timestamps are stored in UTC and displayed in the user's configured timezone (default `Asia/Riyadh`). | M1 |
| FR-I18N-06 | Severity names, abuse-type names, case states and email templates are all translatable, not only interface chrome. | M2 |

### 5.20 Audit and Integrity — `FR-AUD`

| ID | Requirement | Milestone |
|---|---|---|
| FR-AUD-01 | Structured, append-only audit logging across scanning, scoring, case changes, agent invocations, escalation, takedown, reporting, communication, configuration, authentication and data access. | M1 |
| FR-AUD-02 | Audit tables reject `UPDATE` and `DELETE` at the database level, enforced by triggers and privilege grants rather than by application convention. | M1 |
| FR-AUD-03 | Each audit record carries: actor (user, agent or system), tenant, action, object type and id, before and after values where applicable, timestamp, request correlation id, and source IP where applicable. | M1 |
| FR-AUD-04 | Audit records participate in a per-Tenant hash chain so that removal or alteration is detectable. | M1 |
| FR-AUD-05 | Automated actions are always distinguishable from human actions, and `acted_on_timeout` is distinguishable from `human_approved`. | M3 |
| FR-AUD-06 | An integrity verification command re-computes and validates evidence hashes and audit hash chains, and produces a signed report suitable for a compliance review. | M3 |

---

## 6. Packages, Quotas and Overrides

### 6.1 Package limits

| Limit | Basic | Pro | Enterprise |
|---|---|---|---|
| Monitored domains / brand keywords | 5 | 25 | 100 (custom above) |
| Social handles / brand terms | 5 | 20 | 100 (custom above) |
| Included takedown requests per month | 10 | 50 | Unlimited (fair use) |
| Minimum scan interval | Daily | Every 6 hours | Hourly |
| Dark web & paste-site monitoring | — | Included *(Phase 2)* | Included *(Phase 2)* |
| App store monitoring | — | Included *(Phase 2)* | Included *(Phase 2)* |
| Deployment | Cloud only | Cloud or on-premise *(on-prem Phase 2)* | Cloud or on-premise *(on-prem Phase 2)* |

> ⚠️ **Commercial risk.** Three advertised package features — dark web monitoring, app store monitoring and on-premise deployment — are **not delivered in this engagement**. The Operator must not sell Pro or Enterprise on those features before Phase 2, or must present them as roadmap items. Recorded as RISK-04.

### 6.2 Quota enforcement requirements

| ID | Requirement | Milestone |
|---|---|---|
| FR-QTA-01 | Package definitions and all their limits are **stored as data**, not encoded in application logic. | M1 |
| FR-QTA-02 | Every individual limit is independently overridable per Tenant (a Custom Quota) without changing the Tenant's package tier. | M1 |
| FR-QTA-03 | Every override records actor, Tenant, limit name, previous value, new value, reason and timestamp, and is viewable as a change history in the admin console. | M1 |
| FR-QTA-04 | Enforcement happens server-side at the point of use: asset creation checks asset limits; schedule changes check the minimum interval; takedown submission checks the monthly allowance. | M1 |
| FR-QTA-05 | Exhausting a quota produces a clear, actionable message and an Operator notification. It never fails silently and never discards queued work. | M1 |
| FR-QTA-06 | Current usage against every limit is visible per Tenant in the admin console. | M1 |

---

## 7. Non-Functional Requirements

### 7.1 Performance and capacity

| ID | Requirement |
|---|---|
| NFR-PER-01 | Findings list and case list p95 response under 2 seconds at 100,000 findings per Tenant. |
| NFR-PER-02 | Pilot target throughput: 10 Tenants, 250 monitored assets, 3,000 permutations per brand term, 6-hour cadence. |
| NFR-PER-03 | Page capture concurrency is bounded and configurable; capture backlog depth is observable and alertable. |
| NFR-PER-04 | Report generation for a one-month detailed report completes within 5 minutes. |
| NFR-PER-05 | Scan workers scale horizontally by adding worker containers with no code change. |

### 7.2 Availability

| ID | Requirement |
|---|---|
| NFR-AVL-01 | Target availability 99.5% monthly for the console and API, measured by external uptime checks. No contractual SLA is committed in the Proposal. |
| NFR-AVL-02 | Single-server deployment has **no high availability**. A host failure is a full outage until restore. Documented and accepted; see RISK-05. |
| NFR-AVL-03 | Loss of an external data source, the LLM provider, or the mail provider degrades gracefully: the affected capability is marked unavailable in the console and all other functions continue. |

### 7.3 Security

| ID | Requirement |
|---|---|
| NFR-SEC-01 | TLS 1.2 or higher for all transport. HSTS enabled. |
| NFR-SEC-02 | Encryption at rest for the database, evidence store and backups. |
| NFR-SEC-03 | Field-level encryption for mailbox credentials, provider API keys, LLM API keys and any discovered credential material, using per-Tenant data encryption keys wrapped by a master key. |
| NFR-SEC-04 | MFA mandatory for all Operator users. Available and recommended for Tenant portal users. |
| NFR-SEC-05 | Session policy: 8-hour absolute lifetime, 30-minute idle timeout, immediate invalidation on role change. |
| NFR-SEC-06 | Capture sandbox: non-root, read-only root filesystem, no host mounts, dropped Linux capabilities, resource limits, restricted egress. |
| NFR-SEC-07 | Captured content is never executed, never rendered as live HTML, and never served from the application's own origin. |
| NFR-SEC-08 | CI runs static analysis, dependency vulnerability scanning, container image scanning and secret scanning. A critical finding fails the build. |
| NFR-SEC-09 | A Software Bill of Materials is generated for every release. |
| NFR-SEC-10 | Independent penetration testing before M4, commissioned and paid by the Operator. Findings triaged and critical/high remediated before handover. |
| NFR-SEC-11 | No credential is ever submitted to a suspect page, and no authentication is ever attempted against a third-party service outside its official API. |

### 7.4 Secrets management (documented deviation)

The SOW requires a dedicated secrets manager. The agreed approach is environment variables plus application-layer encryption. The following compensating controls are mandatory and must be presented to the Operator's GRC function.

| ID | Control |
|---|---|
| NFR-SCR-01 | A single master key is supplied via the deployment environment and never written to disk, a repository or a log. |
| NFR-SCR-02 | Per-Tenant data encryption keys are stored encrypted under the master key. Database compromise alone yields no plaintext secrets. |
| NFR-SCR-03 | All secret access passes through one accessor that logs actor, timestamp, secret identity and purpose — providing the audit trail a secrets manager would give. |
| NFR-SCR-04 | A documented and tested master-key rotation procedure exists, implemented as a management command that re-wraps all data encryption keys. |
| NFR-SCR-05 | Secret files are excluded from version control and secret scanning runs in CI. |
| NFR-SCR-06 | The secret accessor is an interface, so adopting a dedicated secrets manager later is a single adapter and no call-site changes. |

### 7.5 Privacy and data protection

| ID | Requirement |
|---|---|
| NFR-PRV-01 | Data minimisation: only data necessary for detection, evidence and reporting is collected and retained. |
| NFR-PRV-02 | Personal data and credentials are redacted or tokenised before any external AI inference. |
| NFR-PRV-03 | Discovered credential material is stored as a hash plus a minimal partial indicator sufficient to evidence exposure, never as a usable plaintext secret. |
| NFR-PRV-04 | All access to and export of Tenant data is logged immutably. |
| NFR-PRV-05 | A Record of Processing Activities template and a DPIA template are delivered for the Operator to complete. |

### 7.6 Backup and disaster recovery

| ID | Requirement |
|---|---|
| NFR-BCK-01 | Full database dump every 6 hours, encrypted before leaving the host, replicated to storage in a separate failure domain. **RPO = 6 hours.** |
| NFR-BCK-02 | Evidence store and report archive synchronised to the same offsite storage, encrypted. |
| NFR-BCK-03 | Backup retention: 7 daily, 4 weekly, 12 monthly. |
| NFR-BCK-04 | An automated restore test runs monthly against a clean target and produces a dated pass/fail report retained as compliance evidence. |
| NFR-BCK-05 | A documented recovery runbook exists with a measured restore time. **RTO target ≈ 4 hours.** |
| NFR-BCK-06 | RPO/RTO are below typical regulated-client expectations for a single-server deployment. Documented as RISK-05 with an upgrade path (continuous WAL archiving, then a warm standby). |

### 7.7 Maintainability and operations

| ID | Requirement |
|---|---|
| NFR-OPS-01 | One command brings up a complete local environment with seeded demo data. |
| NFR-OPS-02 | All configuration is supplied by environment variables. No environment-specific values in code. |
| NFR-OPS-03 | Database migrations are versioned, reviewed and forward-only in production. |
| NFR-OPS-04 | Structured JSON logs with a request correlation id propagated through web requests, worker tasks and agent invocations. |
| NFR-OPS-05 | Error tracking with alerting on new error classes. |
| NFR-OPS-06 | External uptime monitoring of the console, API and worker heartbeat. |
| NFR-OPS-07 | Health endpoints report database, queue, storage, mail and LLM reachability. |

### 7.8 Accessibility and compatibility

| ID | Requirement |
|---|---|
| NFR-UX-01 | WCAG 2.1 AA as a best-effort target: keyboard navigability, visible focus, sufficient contrast, labelled controls. |
| NFR-UX-02 | Current versions of Chrome, Edge, Firefox and Safari. |
| NFR-UX-03 | Responsive to 400 px width. The escalation decision page is mobile-first. No native mobile application. |

---

## 8. Regulatory Alignment

The platform provides technical controls that support the Operator's compliance demonstration. It does not itself hold certification (SOW §13).

### 8.1 NCA Essential Cybersecurity Controls

| Control area | Supporting requirements |
|---|---|
| Cybersecurity event logging and monitoring | FR-AUD-01…06, FR-ADM-08, NFR-OPS-04…06 |
| Threat intelligence | FR-DOM-04…08, FR-SOC-01…08, FR-API-05, FR-API-06 |
| Asset management | FR-AST-01…07, FR-EASM-01…04 |
| Third-party and cloud security | Deployment portability (ADR-002), Saudi-region hosting, on-premise path, FR-TKD-01 |
| Identity and access management | FR-RBAC-01…03, NFR-SEC-04, NFR-SEC-05 |
| Data protection | NFR-SEC-02, NFR-SEC-03, NFR-PRV-01…05 |

### 8.2 SAMA Cyber Security Framework

| Control area | Supporting requirements |
|---|---|
| Threat intelligence and analysis | FR-DOM, FR-SOC, FR-SCORE, FR-AI-01, FR-AI-02 |
| Incident management | FR-CASE-02…04, FR-ESC-01…09, FR-API-05, FR-API-06 |
| Cyber resilience | NFR-BCK-01…06, NFR-AVL-03 |
| Third-party cybersecurity | FR-TKD-01, FR-TKD-11, provider response-time tracking |
| Audit and accountability | FR-AUD-01…06, FR-FDB-05 |

### 8.3 Personal Data Protection Law

| Requirement area | Supporting requirements |
|---|---|
| Lawful basis and minimisation | NFR-PRV-01, FR-TEN-06 (documented authorisation) |
| Cross-border transfer restriction | Saudi-region hosting; FR-AI-08 redaction before external inference; on-premise local-model path (see `AI_Options_Paper.md`) |
| Data subject rights | FR-FDB-08 crypto-shredding |
| Breach-related data handling | NFR-PRV-03, NFR-SEC-03 |
| Accountability | FR-AUD, FR-FDB-05, NFR-PRV-05 |

**Standing note.** Final compliance sign-off, including any cross-border transfer approval and formal NCA/SAMA control mapping, remains the Operator's responsibility and must be reviewed with their GRC and legal functions before onboarding any regulated Tenant.

---

## 9. Acceptance Criteria

Derived from SOW §19 and the Proposal's per-milestone acceptance conditions.

### 9.1 M0 — Foundation (12 November 2026)

| ID | Criterion |
|---|---|
| AC-M0-01 | Architecture document reviewed and approved by the Operator. |
| AC-M0-02 | AI options paper delivered and approved; the selected option is recorded and signed. |
| AC-M0-03 | Scope Reconciliation table (§2) reviewed and signed, including written resolution of the escalation-timer contradiction. |
| AC-M0-04 | Development, staging and production environments provisioned and reachable. |
| AC-M0-05 | Roles and users created; MFA enforced for Operator users. |
| AC-M0-06 | SPF, DKIM and DMARC verified on the Operator's sending domain. |
| AC-M0-07 | Meta developer and business account application started, with named owner and dates. |

### 9.2 M1 — MVP (24 December 2026)

| ID | Criterion |
|---|---|
| AC-M1-01 | An `operator_admin` configures a new Tenant end-to-end — assets, quotas, cadence, template, CC list — with **no developer involvement**. |
| AC-M1-02 | A controlled look-alike domain under the team's own control, carrying a cloned login page and a valid certificate, is **detected within the configured scan interval**. |
| AC-M1-03 | That detection produces a finding with captured evidence (screenshot, DOM, headers, RDAP, DNS), each object hash-verified. |
| AC-M1-04 | The finding is automatically classified with a severity and an **explainable list of score factors**. |
| AC-M1-05 | A case is created, and a second detection of the same domain in a later scan **updates the same case** rather than creating a duplicate. |
| AC-M1-06 | A named report instance renders against the supplied template in **both detailed and executive-summary modes**, as PDF, with a CSV/XLSX data export. |
| AC-M1-07 | A second generation of the same report produces a **new version**; the first remains retrievable and unaltered. |
| AC-M1-08 | A user authenticated for Tenant A cannot retrieve any Tenant B record through the UI or the API; a direct database query without tenant context returns zero rows. |
| AC-M1-09 | Quota enforcement demonstrated: exceeding the asset limit is refused with a clear message; an override is applied and the change appears in the quota change history. |
| AC-M1-10 | The audit log shows every action taken during the demonstration, and an attempt to modify an audit row is rejected by the database. |

### 9.3 M2 — Meta, EASM and AI (21 January 2027)

| ID | Criterion |
|---|---|
| AC-M2-01 | A controlled test social account impersonating a test brand is detected and raised as a finding with evidence. |
| AC-M2-02 | Triage agent output is produced for new findings, **cites evidence**, and can be rejected by an analyst — with the rejection recorded. |
| AC-M2-03 | Investigation agent output summarises a case, cites specific evidence object ids, and labels inferences as inferences. |
| AC-M2-04 | Search assistant answers a natural-language question and returns only data the asking user is authorised to see; an attempt from a Tenant user cannot reach another Tenant's data. |
| AC-M2-05 | EASM discovers subdomains for a Tenant-owned domain and produces an asset inventory that feeds the allowlist. |
| AC-M2-06 | Client portal shows a Tenant user their own findings, cases and reports, and nothing belonging to another Tenant. |
| AC-M2-07 | Email alerts are delivered from the Operator mailbox and logged against the case. |
| AC-M2-08 | A prompt-injection attempt embedded in a captured page does not alter agent behaviour; the content is treated as data and the attempt is observable in the agent audit record. |
| AC-M2-09 | With the LLM provider disabled, detection, scoring, case creation and reporting continue; affected cases are flagged as lacking agent enrichment. |

### 9.4 M3 — Takedown, Escalation and Integration (18 February 2027)

| ID | Criterion |
|---|---|
| AC-M3-01 | A confirmed case produces a provider-appropriate takedown draft with the correct playbook, correct reporting party, attached evidence, and unrelated personal data redacted. |
| AC-M3-02 | **The draft is submitted only after an Approver accepts it.** An `analyst` attempting to submit is refused server-side. |
| AC-M3-03 | Four-eyes enforcement demonstrated: the drafting user cannot approve their own draft. |
| AC-M3-04 | Submission is delivered through the provider sandbox, the reply is received, threaded to the submission, and the state is updated. |
| AC-M3-05 | A simulated identity-exploitation finding triggers the escalation email with the proposed action and starts the hold timer. |
| AC-M3-06 | A responder approving within the hold window causes the action to proceed, with the decider and time recorded. |
| AC-M3-07 | With the default policy, hold-window expiry leaves the case pending and takes **no** automatic action. With `auto_proceed` enabled, expiry executes the action and logs it as `acted_on_timeout`, visibly distinct from a human approval. Both paths are fully logged. |
| AC-M3-08 | A Tenant reply confirming remediation updates case status and triggers an acknowledgement **without developer intervention**; an ambiguous reply is routed to human review instead of being guessed. |
| AC-M3-09 | Webhook and CEF syslog output are received by a test SIEM endpoint with correct signatures and field mapping. |
| AC-M3-10 | **Backup and restore demonstrated:** a backup is restored to a clean environment, data integrity is verified, and the dated restore report is produced. |
| AC-M3-11 | Independent penetration test performed; critical and high findings remediated or formally accepted. |

### 9.5 M4 — Handover (25 February 2027)

| ID | Criterion |
|---|---|
| AC-M4-01 | UAT executed by Operator analysts and signed off. |
| AC-M4-02 | Full Arabic and English interface verified across the console and portal, including RTL layout. |
| AC-M4-03 | User guide, administrator guide, API documentation, architecture document, operational runbooks and DR procedure delivered. |
| AC-M4-04 | Two training sessions delivered (analyst, administrator). |
| AC-M4-05 | Agent quality metrics (precision, recall, false-positive rate, unsupported-claim rate) measured on the golden dataset and reported. |
| AC-M4-06 | Integrity verification command run and its report delivered. |

---

## 10. Milestone and Sprint Plan

Start 1 November 2026. Eight two-week sprints plus a closing week. Dates shift one-for-one if the start date moves.

| Sprint | Dates | Focus | Gate |
|---|---|---|---|
| S1 | 1–14 Nov | Project skeleton, tenancy + RLS, auth and roles, data model, CI, local environment, i18n scaffolding. Architecture and AI options papers. | **M0 — 12 Nov** |
| S2 | 15–28 Nov | Permutation engine, CT and NRD ingestion, RDAP/DNS, candidate pipeline. **Thin slice demonstrable 19 Nov.** Tenant-isolation tests from this sprint. | Thin slice |
| S3 | 29 Nov – 12 Dec | Capture sandbox, evidence store with hashing and chaining, phishing indicators, pHash and CLIP similarity, scoring rule engine. | — |
| S4 | 13–24 Dec | Case model and dedup, case review queue, admin console, quota engine and overrides, report template engine, PDF/CSV/XLSX output, audit log. | **M1 — MVP, 24 Dec** |
| S5 | 27 Dec – 9 Jan | LLM gateway and redaction, triage agent, investigation agent, agent audit, evaluation harness. | — |
| S6 | 10–21 Jan | Meta connector, EASM, search assistant, client portal, email alerts, Arabic report rendering. | **M2 — 21 Jan** |
| S7 | 24 Jan – 6 Feb | Provider playbooks, takedown agent, approval queue and four-eyes, submission and threading, re-verification. | — |
| S8 | 7–18 Feb | Escalation workflow and hold timer, reporting agent, auto-acknowledgement, webhooks and CEF, backup/restore test, full Arabic UI, security testing. | **M3 — 18 Feb** |
| Close | 19–25 Feb | UAT, documentation, training, handover. | **M4 — 25 Feb** |

**Cadence:** weekly written status report; demonstration at the end of every sprint.

---

## 11. Assumptions

| # | Assumption | If false |
|---|---|---|
| A-01 | The engagement is greenfield; no existing code or data is inherited. | — |
| A-02 | The Operator provides and pays for the server, data feeds, API fees, LLM usage and penetration testing. | Timeline and scope renegotiation. |
| A-03 | A Saudi data-centre server is procured in week 1. | Residency commitment at risk; see RISK-03. |
| A-04 | Monthly infrastructure and LLM budget is under USD 100, and the constraints in `Architecture.md` §10 are accepted. | Cadence, permutation caps and agent coverage must be renegotiated. |
| A-05 | The Operator uses Microsoft 365 and will grant a constrained Graph application registration for four mailboxes. | Fall back to SMTP/IMAP with OAuth; threading and parsing effort increases. |
| A-06 | The report template (design and required fields) is supplied by week 4. A generic placeholder contract is used until then. | Template work compresses into S8. |
| A-07 | Third-party abuse reporting uses each provider's public channel unless the Operator holds a trusted-reporter relationship, which will be disclosed if it exists. | Playbook submission methods and expected turnarounds change. |
| A-08 | A pilot Tenant and written brand-seed authorisation for 3–5 brands are provided by week 2. | No lawful takedown submission is possible; M3 acceptance blocked. |
| A-09 | Meta developer access sufficient for Facebook and Instagram detection is granted by week 8. | RISK-02 fallback plan activates. |
| A-10 | Controlled test domains and test social accounts are provisioned by the development team for acceptance testing. | Milestone demonstrations become dependent on uncontrolled third-party state. |
| A-11 | Queue and scheduling use Celery with Redis; evidence is stored on the host filesystem behind a storage abstraction; observability is error tracking plus structured logs plus external uptime checks. | — |
| A-12 | Default data retention is 7 years unless a Tenant specifies otherwise. | Storage sizing changes. |
| A-13 | No high availability is required for the pilot. | Second server and warm standby required. |
| A-14 | Documentation is delivered in English. | Translation effort added. |
| A-15 | No post-handover support or maintenance contract is assumed; handover documentation is sized for an independent team to operate the platform. | Design for operability by the Operator's own team is already the approach; no change expected. |

---

## 12. Out of Scope

**Permanently out of scope for this engagement:**

- Legal representation and issuance of formal legal correspondence. Draft notices may be generated; issuance is a human and legal function.
- Guarantees of takedown outcomes. Providers hold sole discretion.
- Formal regulatory certification of the platform itself.
- Physical hardware provisioning.
- Active scanning: port scanning, vulnerability assessment, credential submission, or any probing beyond ordinary page retrieval.
- Automated completion of third-party web forms.
- Any form of concealment of the reporting party's identity.
- Scraping or automated browsing of authenticated third-party platform surfaces.
- Native mobile applications.

**Deferred to Phase 2** (architecture-ready, not delivered):

- On-premise packaged deployment (Docker Compose and Helm).
- Social platforms beyond Meta: X, LinkedIn, TikTok, Snapchat, YouTube.
- App store monitoring (Apple App Store, Google Play).
- Dark web and paste-site monitoring.
- Self-service (unmanaged) client tier.
- RFC-3161 trusted timestamping.
- MISP / STIX / TAXII threat-intelligence exchange.
- High availability and a warm standby.

---

## 13. Glossary

| Term | Meaning |
|---|---|
| **Operator** | The managed security service provider running the platform. |
| **Tenant** | A client brand owner whose assets are monitored. |
| **Asset** | A monitored item: brand term, owned domain, social handle, executive, email domain. |
| **Candidate** | A raw potential match produced by a detection source, before enrichment and scoring. |
| **Finding** | An evaluated candidate that passed detection thresholds and was raised. |
| **Case** | The durable record of a distinct abuse identity, carrying all findings, evidence, actions and state history. |
| **Campaign** | A group of related cases sharing infrastructure or content fingerprints. |
| **Evidence object** | An immutable, hashed artefact captured as proof (screenshot, DOM, header set, RDAP record, HAR). |
| **Playbook** | A per-provider definition of the abuse reporting channel, required evidence and expected behaviour. |
| **Hold timer** | The configurable window during which a human may decide an escalated action before the timeout policy applies. |
| **Named report instance** | A specific generated report, identified by Operator-assigned name, version, template version and content hash. |
| **Allowlist** | Tenant-legitimate assets that must never raise a finding. |
| **Suppression** | Time-bounded silencing of a finding an analyst marked a false positive. |
| **Crypto-shredding** | Satisfying an erasure obligation by destroying the encryption key rather than the immutable record. |
| **RLS** | PostgreSQL row-level security, enforcing tenant isolation inside the database. |

---

*End of System Specification v1.0.*
