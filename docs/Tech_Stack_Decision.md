# Brand Protection Platform — Technology Stack and Architecture Decision Records

| Field | Value |
|---|---|
| **Version** | 1.0 |
| **Date** | 2 November 2026 |
| **Status** | Decided. ADR-OPEN-001 answered in implementation on 30 November 2026 — see `AI_Build_State.md` §4; awaiting signature. |
| **Companion documents** | `System_Specification.md`, `Architecture.md`, `AI_Options_Paper.md`, `Open_Questions_and_Risks.md` |

---

## 1. Decision Summary

| Layer | Selected | Primary reason |
|---|---|---|
| **Backend framework** | Django 5 + `django-ninja` | Django's batteries (admin, ORM, migrations, auth, audit libraries) materially reduce a four-month build; `django-ninja` supplies the Pydantic/async/OpenAPI layer that plain Django lacks |
| **Language** | Python 3.12 | Strongest ecosystem for OSINT, cryptography, image similarity and LLM work |
| **API style** | Versioned REST, `/api/v1/`, auto-generated OpenAPI | Proposal: *"Versioned REST API and webhooks"* |
| **Database** | PostgreSQL 16 | Row-level security, full-text search, `pg_trgm`, `pgvector`, JSONB, partitioning — one component covering five needs |
| **Vector search** | `pgvector` extension | Avoids a separate vector database; satisfies the on-premise single-stack constraint |
| **Queue / jobs** | Celery + Redis | Per-Tenant queues, mature Django integration, database-backed schedules via `django-celery-beat` |
| **Scheduler** | `django-celery-beat` | Per-Tenant, per-asset cadence editable from the admin console with no deployment (FR-SCH-04) |
| **Frontend** | Next.js 15 + TypeScript + Tailwind + shadcn/ui + TanStack Query | Data-dense dashboards, first-class i18n and RTL, large component head start |
| **Browser automation** | Playwright (Python) | Best reliability and artefact capture; also the PDF renderer, removing a component |
| **PDF rendering** | Playwright / Chromium | Full CSS support, which is what makes Arabic RTL reports feasible |
| **Report templates** | HTML + Jinja2, edited in-app, versioned | FR-REP-04: Operator edits templates without a developer |
| **Image similarity** | `imagehash` (pHash/dHash) → CLIP ViT-B/32 on CPU → LLM vision. **Stage 1 only is built** — `AI_Build_State.md` G-4 | Three-stage cost ladder (FR-SCORE-07) |
| **Authentication** | Django auth + `mozilla-django-oidc` | Works identically cloud and on-premise; no extra service to operate |
| **Audit trail** | `django-pghistory` + append-only triggers + hash chain | Database-enforced immutability (FR-AUD-02) |
| **Object storage** | Host filesystem via `django-storages` abstraction | Budget and on-premise; S3-compatible backend swappable without code change |
| **Secrets** | Environment variables + application-layer envelope encryption | Operator decision; compensating controls in `System_Specification.md` §7.4 |
| **Field encryption** | Fernet (per-Tenant DEK wrapped by a master key) | Crypto-shredding for PDPL erasure (FR-FDB-08) |
| **Redaction** | Pattern rules + per-Tenant deny list. **Presidio NER not installed** — `AI_Build_State.md` G-2 | FR-AI-08 |
| **LLM access** | OpenAI-compatible chat-completions interface behind one `LLMProvider`. **No real provider implemented — mock only** — `AI_Build_State.md` G-1 | Provider-agnostic; local model is a configuration change |
| **AI orchestration** | Option 1 — no framework: narrow provider Protocol + Pydantic/JSON-schema contracts + one shared `_invoke()` | Built as specified; see ADR-OPEN-001 below and `AI_Build_State.md` §4 |
| **Mail** | Microsoft Graph (cloud) / SMTP+IMAP (on-premise) behind one interface | FR-COM-01 |
| **Deployment** | Docker images, Coolify-managed, single Saudi host | Budget plus on-premise portability |
| **Local dev** | Docker Compose | Also serves as the on-premise bundle baseline |
| **CI** | GitHub Actions: `ruff`, `mypy`, `pytest`, `playwright` e2e, `trivy`, `gitleaks`, SBOM | NFR-SEC-08, NFR-SEC-09 |
| **Observability** | Error-tracking SaaS + structured JSON logs + Uptime Kuma | Deliberately minimal (Architecture §11) |
| **i18n** | Django translations + `next-intl` + CSS logical properties | FR-I18N-01…06 |

---

## ADR-001 — Django 5 + django-ninja rather than FastAPI or plain DRF

**Status:** Accepted
**Date:** 2 November 2026

### Context

The team is most productive in Django. The project has a hard four-month timeline, a three-person team, roughly fifty database tables, a large volume of back-office CRUD screens, and a contractual immutable-audit requirement. It also needs Pydantic-shaped structured output for LLM work, and async for I/O-heavy scanning.

### Decision

Use **Django 5** as the application framework and **`django-ninja`** as the API layer.

### Rationale

| Requirement | Django's contribution |
|---|---|
| Immutable audit log across every table (SOW §14 — *"the evidentiary backbone"*) | `django-pghistory` generates database-level history with triggers from a short declaration. In FastAPI this is written from scratch. |
| Dozens of Operator CRUD screens (playbooks, quotas, templates, escalation contacts, suppression lists, scoring rules) | Django Admin provides a usable back office on day one, letting the Next.js effort concentrate on the screens the Tenant and analysts actually see. On a three-person team this is weeks recovered. |
| ~50 tables with continuous schema change | `makemigrations` autogenerates and sequences migrations. Alembic is capable but materially more manual. |
| Seven roles with fine-grained permissions | Django's auth, groups and permissions already exist and are battle-tested. |
| Per-Tenant, per-asset schedules editable from the console | `django-celery-beat` stores schedules in the database — exactly FR-SCH-04. |
| Storage abstraction for cloud and on-premise | `django-storages` switches backend by setting. |
| Pydantic structured output for agents | `django-ninja` is Pydantic-native: the same schema serves the API response and the LLM output contract, removing a duplicate definition. |
| Async for scanning | The I/O-heavy work lives in Celery workers, where `asyncio` is used freely inside tasks. The web tier is CRUD and reads at ten-Tenant scale; synchronous Django with several workers is comfortably sufficient. |

`django-ninja` was chosen over Django REST Framework because DRF's serializers are a second, parallel schema language. Pydantic is already needed for the agents, and having one schema system rather than two removes a category of duplication and drift.

### Consequences

- The ORM is Django's, so the most exotic PostgreSQL features are reached through raw SQL in migrations. This is already the case for RLS policies and append-only triggers, and is appropriate there.
- Django Admin must be access-restricted to `super_admin` and `operator_admin`, MFA-gated, and never exposed to Tenant users. It is an internal tool, not a product surface.
- Fully async request handling is not used in the web tier. Accepted: it is not a bottleneck at the specified scale.

### Alternatives rejected

| Alternative | Why not |
|---|---|
| **FastAPI + SQLAlchemy + Alembic** | Would require hand-building the audit history, the admin CRUD, the permission system and the schedule store — the four things most responsible for Django's advantage here. The async benefit lands mostly in the layer that is not the bottleneck. |
| **Node.js / NestJS** | One language across front and back is a genuine benefit, but the OSINT, cryptography, image-similarity and redaction ecosystems are materially weaker, meaning more code we must write and maintain ourselves. |
| **Go** | Excellent for the scanners, poor fit for the large CRUD and reporting surface, weak AI tooling, and slower feature delivery under a hard deadline. |
| **Django + DRF** | Workable, but introduces a second schema language alongside the Pydantic we need for agents. |

---

## ADR-002 — No managed cloud services

**Status:** Accepted

### Context

The Proposal commits to containerising all components so that an on-premise deployment can follow, and the SOW requires that on-premise deployments carry *"no mandatory outbound dependency on the operator's cloud."* The Operator will run a single dedicated server managed with Coolify rather than a hyperscaler account.

### Decision

Every stateful and infrastructural component must be one we can run as a container we control. No application code may call a cloud-provider API.

| Need | Chosen | Explicitly rejected |
|---|---|---|
| Relational database | PostgreSQL container | RDS, Azure Database, Cloud SQL |
| Cache / broker | Redis container | ElastiCache, Azure Cache |
| Object storage | Host filesystem behind `django-storages` (S3-compatible backend available without code change) | Direct S3/Blob SDK calls |
| Secrets | Environment plus application-layer encryption | Secrets Manager, Key Vault |
| Identity | Django auth, optional OIDC federation | Cognito, Entra-only |
| Scheduler | `django-celery-beat` | EventBridge, Azure Scheduler |
| Mail | Graph **behind an interface** with an SMTP/IMAP adapter | SES/Graph as the only path |
| Queue | Celery/Redis | SQS, Service Bus |

### Consequences

- The on-premise package becomes a packaging exercise rather than a re-architecture. This is the single largest risk removed from the project.
- We operate the database, cache and backups ourselves. Accepted deliberately, with the backup design in `Architecture.md` §12.
- No managed-service autoscaling. Accepted at the specified scale.
- Two external SaaS dependencies remain in the cloud deployment — the LLM provider and Microsoft Graph — and **both sit behind interfaces with self-hostable or local alternatives**, which is what keeps the on-premise promise intact.

---

## ADR-003 — PostgreSQL as the single data engine

**Status:** Accepted

### Decision

Use PostgreSQL 16 for relational data, full-text search, fuzzy matching, vector similarity, JSON documents and time-series partitioning.

| Capability | PostgreSQL feature | Component avoided |
|---|---|---|
| Tenant isolation | Row-level security | Application-only enforcement |
| Audit immutability | Triggers + privilege revocation | Append-only log service |
| Case and finding search | Full-text search + `pg_trgm` | Elasticsearch / OpenSearch |
| Domain fuzzy matching | `pg_trgm` similarity | Dedicated fuzzy index |
| Image/text embeddings | `pgvector` | Pinecone, Qdrant, Weaviate |
| Flexible documents (playbook rules, agent output, evidence metadata) | JSONB | Document store |
| High-volume history | Declarative range partitioning | Time-series database |

### Rationale

Under the budget constraint, each additional stateful component costs RAM we do not have, and under the on-premise constraint each one costs a client's security team another thing to approve, patch and back up. PostgreSQL covers every one of these needs at the specified scale with a single backup path and a single failure domain.

### Consequences

- At very large scale `pgvector` and PostgreSQL full-text search would be outperformed by specialised engines. Not a concern at ten Tenants; migration behind a repository interface remains possible.
- Database tuning matters more, since one engine serves several workloads. Partitioning from day one is part of this decision, not a later optimisation.

---

## ADR-004 — Celery with Redis for jobs and scheduling

**Status:** Accepted

### Decision

Celery for task execution, Redis as broker, `django-celery-beat` for database-backed periodic schedules, per-Tenant queues with round-robin consumption and Redis-counter concurrency caps.

### Rationale

- Per-Tenant queues are a direct requirement (Proposal: *"per-tenant storage and job queues"*; FR-SCH-05).
- `django-celery-beat` keeps schedules in the database, which is precisely what makes cadence editable from the admin console without a deployment (FR-SCH-04).
- Redis additionally serves distributed locks (preventing duplicate scans of the same asset) and rate-limit counters (FR-SCH-06) — one component, three jobs.
- The team's familiarity is a genuine schedule factor.

### Alternatives rejected

| Alternative | Why not |
|---|---|
| **ARQ / Dramatiq** | Lighter and pleasant, but weaker Django integration and no database-backed beat equivalent. |
| **`procrastinate`** (PostgreSQL-based queue) | Genuinely attractive — removes Redis entirely. Rejected because Redis is wanted anyway for locks, caching and rate-limit counters, and because queue load on the same database as the findings store is an avoidable coupling under tight resources. Worth revisiting if Redis is later dropped. |
| **Managed queue** | Violates ADR-002. |

---

## ADR-005 — Playwright for capture and for PDF rendering

**Status:** Accepted

### Decision

Playwright (Python) for page capture and for HTML-to-PDF rendering.

### Rationale

- Most reliable modern automation with first-class artefact capture: full-page screenshots, DOM, HAR, trace.
- Handles JavaScript-rendered phishing pages, which simple fetching cannot — and most credible phishing kits render client-side.
- **Serves double duty as the PDF renderer**, removing a separate rendering component. Under the budget constraint this matters.
- Chromium's complete CSS support, including logical properties and modern text shaping, is what makes Arabic RTL report rendering practical. `wkhtmltopdf` and WeasyPrint are both materially weaker here, and Arabic reports are in scope (FR-REP-08).

### Consequences

- Chromium is the largest memory consumer on the host; concurrency is capped and the capture container is resource-limited.
- Playwright browser binaries must be baked into the image, which increases image size. Accepted.
- The capture container requires its own hardened configuration (`Architecture.md` §8).

---

## ADR-006 — Django authentication with optional OIDC federation

**Status:** Accepted

### Decision

Django's authentication as the identity source, with `mozilla-django-oidc` for federation where a Tenant or the Operator has an identity provider. No separate identity service.

### Rationale

- Works identically in the cloud and on-premise deployments with no second code path — the central requirement.
- No additional service to run, patch, back up or secure on a three-person team under a tight budget.
- MFA, session policy and role management are available within Django.
- OIDC federation covers the realistic Tenant SSO need. Full SAML, if a Tenant insists, can be bridged by an identity provider on their side rather than by a component on ours.

### Alternatives rejected

| Alternative | Why not |
|---|---|
| **Keycloak** | Technically the strongest answer — SAML, OIDC, MFA and per-Tenant identity providers out of the box, and portable. Rejected on operational cost: it is a substantial service to run, upgrade and secure, and it would consume RAM the single host does not have spare. Reconsider if a Tenant contractually requires SAML. |
| **Entra ID as the primary identity source** | Best cloud integration, but creates exactly the dual code path ADR-002 exists to prevent. |
| **Auth0 / Clerk** | Managed, violates ADR-002, and not available on-premise. |

---

## ADR-007 — Explainable rule engine for scoring, with AI as explainer only

**Status:** Accepted

### Decision

Severity is set by a weighted, data-driven rule engine. Every score carries its contributing factors with individual weights. The LLM may describe, summarise and explain, but never sets or overrides a severity.

### Rationale

- The Proposal commits to *"explainable rules"* and to agents that *"assist analysts, cite evidence"*.
- A regulated Tenant and their auditor will ask why a finding was rated critical. "The model said so" is not an answer; a factor list with weights is.
- Rules are cheap, deterministic, testable and work when the LLM provider is unavailable (FR-AI-10).
- Rules and weights live in the database and are editable by `super_admin`, so tuning is configuration rather than a release.

### Consequences

- Rule tuning is ongoing operational work. The false-positive and suppression mechanisms (FR-AST-03, FR-AST-04) exist partly to make that work manageable.
- Some genuinely novel abuse patterns will be missed by rules until a rule is added. Accepted; the Investigation agent's related-case suggestions help surface them.

---

## ADR-008 — OpenAI-compatible interface as the LLM abstraction

**Status:** Accepted

### Decision

A single `LLMProvider` interface whose wire contract is the OpenAI-compatible chat-completions shape. Provider selection is by environment variable (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`).

### Rationale

- The OpenAI-compatible shape is spoken by hosted providers, aggregating gateways, and self-hosted inference servers alike. One client reaches all of them.
- This makes the SOW §4.3 on-premise local-model requirement a **configuration change rather than a second code path** — the single most valuable property available here.
- The interface is deliberately narrow (`complete(messages, schema, limits) -> ValidatedOutput`) so nothing we depend on is unavailable on a locally hosted model.
- A provider-native adapter can be added for a specific model family if its quality justifies it, without disturbing call sites.

### Consequences

- Provider-specific advanced features are not used. Accepted: portability is worth more here than any single feature.
- Model-specific prompt behaviour differs between providers, so the evaluation harness (FR-AI-11) must be re-run when the provider or model changes. This is already required.

---

## ADR-009 — Reasoning-only agents; application code performs all actions

**Status:** Accepted

### Decision

Agents consume data and emit schema-validated structured output. They have no tools, no network access of their own, and no ability to cause an effect. The application performs every action.

### Rationale

- The Proposal commits that *"every agent action is checked server-side against the user's role and tenant"* and that consequential actions *"always wait for an Approver"*. An agent that cannot act cannot violate either commitment.
- Full auditability (FR-AI-06) is straightforward when an invocation is one request and one validated response.
- Cost is predictable: no unbounded tool loop.
- Prompt injection has a far smaller blast radius when the compromised output is a JSON document that a human reviews, rather than a tool call.

### Consequences

- Multi-step autonomous investigation is not available. Not required by either governing document.
- Determinism and testability improve substantially, which is what makes the evaluation harness meaningful.

---

## ADR-010 — HTML/Jinja2 templates, edited in-app, rendered to PDF

**Status:** Accepted

### Decision

Report templates are HTML with Jinja2 placeholders, edited in the admin console with live preview, versioned, and rendered to PDF by Playwright.

### Rationale

- FR-REP-04 requires that the Operator edit templates *"without requiring developer code changes for routine template edits."* An in-app HTML editor with a documented placeholder set and a preview satisfies this directly.
- Reuses the Playwright component already present.
- Chromium's CSS support is what makes correct Arabic RTL report layout achievable.
- Template versioning falls out naturally and is required by FR-REP-01 (a report records the template version used).

### Alternatives rejected

| Alternative | Why not |
|---|---|
| **DOCX templates** | Genuinely more comfortable for a non-technical Operator team editing in Word, and familiar in the financial sector. Rejected because PDF conversion requires a LibreOffice container (a significant resource cost on this host), charts are awkward, and Arabic RTL fidelity through the conversion chain is unreliable. Reconsider if the Operator pushes back strongly after seeing the HTML editor. |
| **Typst / LaTeX** | Excellent typography, but the Operator cannot realistically edit it — it defeats the requirement. |
| **Both HTML and DOCX** | Duplicated work and a second rendering component, not justified in four months. |

### Consequences

- Operator template authors need basic HTML comfort. Mitigated by a documented placeholder set, a starting template, live preview, and the fact that routine edits are text and layout rather than structure.
- Template HTML is user-supplied input rendered by our engine, so it is sandboxed: Jinja2 runs with a restricted environment, no arbitrary attribute access and no filesystem access, and the rendering browser has no network egress.

---

## ADR-011 — Filesystem evidence storage behind a storage abstraction

**Status:** Accepted

### Decision

Store evidence and report artefacts on the host filesystem, accessed exclusively through `django-storages`. No MinIO container in the initial deployment.

### Rationale

- Saves roughly a gigabyte of RAM on a constrained host for no functional loss at this scale.
- The filesystem is in fact the most portable choice for on-premise: every client has one, and no client needs to approve a new storage service.
- Because access is through the abstraction, switching to an S3-compatible backend (MinIO on-premise, or object storage in a larger deployment) is a settings change with no call-site changes.

### Consequences

- Evidence lives on the same host as the database, so the host is a single failure domain for both. Addressed by encrypted offsite backup of both (`Architecture.md` §12), and this is already a known and documented limitation (RISK-05).
- Path-based tenant namespacing must be enforced in code, since the filesystem offers no equivalent of RLS. Covered by storage-path traversal tests in the isolation suite.

---

## ADR-012 — Full Arabic and English from the start

**Status:** Accepted (scope increase over the Proposal, accepted by the delivery team)

### Decision

Build i18n infrastructure and RTL-capable layout from the first commit; deliver complete Arabic and English translation of the console, portal and reports within the engagement.

### Rationale

- The Operator's delivery team chose full localisation over the Proposal's narrower *"localization-ready"* commitment.
- Retrofitting RTL into a built interface costs several times what building with logical properties from the start costs. Deciding this at commit one rather than in February is the only sensible sequencing.
- Arabic report output is the higher-value half commercially: it is the artefact a bank's management actually reads.

### Consequences

- Approximately two to three weeks of additional effort, roughly 15% of delivery capacity. The displacement plan is recorded as RISK-07.
- Every component must use CSS logical properties rather than directional ones; this is a review checklist item from sprint 1.
- Arabic font licensing and embedding must be settled before M2 report work.
- Severity labels, abuse types, case states and email templates are all translatable content, not only interface chrome (FR-I18N-06).

---

## ADR-OPEN-001 — AI agent orchestration approach

**Status:** ✅ **Answered in implementation (30 November 2026) — Option 1. Awaiting signature.**
**Decision owner:** development team

The agent layer was built ahead of the Sprint 5 date and implements **Option 1**:
a narrow `LLMProvider` Protocol, Pydantic and JSON-schema output contracts,
prompts as versioned database rows, and one shared `_invoke()` carrying
redaction, the data boundary, tenant binding, spend caps, validation and audit.

`AI_Build_State.md` §4 records what was built, measures it against the
estimate in this ADR, and tests the original reasoning against the result.
The short version: the part a framework would have replaced is about 300
lines; the compliance machinery around it, which no framework supplies, is
about 1,700. The exclusion of Options 3 and 4 was the firm part of the
recommendation and it was correct.

The options and criteria below are retained unchanged, as the record of how
the decision was reached.

### Context

Five agents are required (Triage, Investigation, Search assistant, Takedown, Reporting). Per ADR-009 all are **reasoning-only**: data in, schema-validated structured output out, no tools, no loops, no autonomous action.

The contractual guardrails are what constrain this choice:

> *"each output logs model and version, input references, output, confidence, reviewer decision and resulting action"* — an auditor must be able to see the exact prompt that produced an output.
> *"collected pages, posts and documents are treated as data, never as instructions"* — we must control prompt assembly precisely.
> *"if a model or API is unavailable, rule-based detection continues"* — the agent layer must be cleanly severable.

The shape of every agent is therefore identical and simple:

```
case data (by id) → redact → assemble prompt → call → validate schema → persist + audit
```

### Option 1 — No framework: provider SDK + Pydantic

Direct HTTP/SDK call, Pydantic models for output contracts, one shared `call_agent()` helper handling retry, validation, timing and audit writing.

```python
class TriageResult(BaseModel):
    abuse_type: Literal["phishing", "impersonation", "lookalike_domain", "other"]
    severity: Literal["informational", "low", "medium", "high", "critical"]
    score_factors: list[str]
    duplicate_of_case_id: int | None
    confidence: float = Field(ge=0, le=1)
    evidence_refs: list[str]
```

| Pros | Cons |
|---|---|
| The prompt is literal, versioned text in the repository — directly satisfies the audit commitment | Retry, backoff and token accounting written by us (~150 lines, once) |
| Zero framework dependencies to break or churn | No ready-made tracing interface |
| Complete cost visibility and control | No tool-calling helpers (not needed under ADR-009) |
| Simplest possible debugging; nothing hidden | Loops would have to be written if ever needed |
| Runs on-premise with no change | |
| Any developer understands it in an hour | |

**Estimated size:** ~150 lines shared + ~60 lines per agent ≈ 450 lines total.

### Option 2 — PydanticAI

A lightweight framework from the Pydantic team, built around structured output as the primary concept.

| Pros | Cons |
|---|---|
| Validation, bounded retry and typed outputs provided and well-tested | Comparatively young; API still evolving |
| Same Pydantic already used by `django-ninja` — one schema system end to end | A layer between prompt assembly and the call, requiring care to keep prompts auditable |
| Multi-provider support aligns with ADR-008 | Its companion tracing service is external SaaS — unsuitable as a dependency for on-premise or residency |
| Less code than Option 1 | A new API to learn in a schedule-constrained project |

### Option 3 — LangGraph / LangChain

The most widely adopted framework; LangGraph models agents as graphs and state machines.

| Pros | Cons |
|---|---|
| Strongest option if multi-step loops or checkpointed human-in-the-loop flows were needed | **Abstracts prompt construction**, which works against the auditability commitment — this is the decisive objection, not a stylistic one |
| Large community and abundant examples | Frequent breaking changes, a poor fit for a hard February deadline |
| Built-in persistence and checkpointing | Its tracing service is external SaaS — residency and on-premise problem |
| | Large dependency tree: more supply-chain surface and a noisier SBOM (NFR-SEC-09) |
| | Pays complexity for loop and tool management that ADR-009 removed |

**Assessment:** not recommended. It solves a problem this project does not have, at the cost of a requirement this project does have.

### Option 4 — DSPy

Declarative specification with automatic prompt optimisation against training data.

| Pros | Cons |
|---|---|
| Principled approach to the precision/recall targets we must measure (FR-AI-11) | The final prompt is machine-generated — the hardest possible case for auditability and for explaining behaviour to GRC |
| Strong research foundation | Steep learning curve |
| | Requires a substantial labelled dataset, which does not yet exist |
| | Unjustified risk in a four-month build with a three-person team |

**Assessment:** not recommended now. Genuinely worth revisiting once six months of labelled production data exist and precision tuning becomes the main lever.

### Decision criteria

| Question | Answer for this project | Implies |
|---|---|---|
| Do the agents need loops, tools or multi-step autonomy? | **No** (ADR-009) | Option 1 or 2 |
| Must an auditor read the exact prompt that produced an output? | **Yes** (contractual) | Option 1 or 2; rules out 3 and 4 |
| Can any tracing dependency be an external SaaS? | **No** for on-premise and residency | Favours 1; constrains 2 |
| Is there schedule room to learn a new framework? | **Limited** | Favours 1 |

**Recommended ordering:** `1 > 2 >> 3 > 4`.

**Note for the decision-maker:** the choice between Options 1 and 2 is low-stakes and reversible. Both are Pydantic-based, so the output schemas — the part that touches the rest of the system — are identical either way, and migrating between them is a few hours of work. The consequential part of this decision is **excluding Options 3 and 4**, which is a firm recommendation.

### Required of the decision

Record the choice below, then move this ADR to Accepted.

```
Decision:        ________________________________________
Decided by:      ________________________________________
Date:            ________________________________________
Rationale:       ________________________________________
```

---

## 2. Dependency Inventory

Principal dependencies, for review and for the SBOM.

| Purpose | Package |
|---|---|
| Framework | `django`, `django-ninja`, `pydantic` |
| Database | `psycopg[binary]`, `pgvector`, `django-pghistory` |
| Jobs | `celery`, `redis`, `django-celery-beat`, `django-celery-results` |
| HTTP | `httpx` |
| Domain intelligence | `dnspython`, `cryptography` (certificate parsing), `idna`, `tldextract`, `publicsuffix2`. **RDAP is spoken directly over `httpx`** against IANA's bootstrap registry — `whoisit` was planned and not adopted: the client half is one GET and the value is in parsing jCard entities and redaction markers, which a library does not do for us. WHOIS fallback (FR-DOM-06) is still unbuilt |
| Capture and PDF | `playwright` |
| Images | `pillow`, `imagehash`, `open-clip-torch` or `sentence-transformers` (CPU), `numpy` |
| Redaction | `presidio-analyzer`, `presidio-anonymizer` |
| Templates | `jinja2` |
| Export | `openpyxl` |
| Storage | `django-storages` |
| Crypto | `cryptography` (Fernet) |
| Identity | `mozilla-django-oidc` |
| Mail | `msgraph-sdk` or direct Graph REST via `httpx`; `aiosmtplib` / `imapclient` for the SMTP adapter |
| Observability | `sentry-sdk`, `structlog` |
| Quality | `ruff`, `mypy`, `pytest`, `pytest-django`, `pytest-cov`, `factory-boy`, `respx` |
| Security scanning | `trivy`, `gitleaks`, `pip-audit` (CI) |
| Frontend | `next`, `react`, `typescript`, `tailwindcss`, `shadcn/ui`, `@tanstack/react-query`, `next-intl`, `recharts` or `visx` |

**Policy:** exact versions pinned with a lockfile; dependency updates reviewed, not automatic; `pip-audit` and `trivy` run in CI with a critical finding failing the build; every library introduced must have an acceptable licence recorded in the SBOM.

---

## 3. Repository Structure

```
brand-protection/
├── backend/
│   ├── config/                  # settings (base/local/staging/prod), celery, urls, wsgi
│   ├── apps/
│   │   ├── tenancy/             # tenants, packages, quotas, overrides, keys
│   │   ├── accounts/            # users, roles, permissions, OIDC
│   │   ├── assets/              # monitored assets, allowlist, suppression
│   │   ├── detection/           # permutations, feed adapters, candidates
│   │   ├── capture/             # capture orchestration, sandbox client
│   │   ├── evidence/            # evidence objects, hashing, hash chain, integrity
│   │   ├── scoring/             # rule engine, factors, similarity
│   │   ├── cases/               # cases, state machine, events, campaigns, comments
│   │   ├── agents/              # llm provider, redaction, prompts, schemas, invocations
│   │   ├── escalation/          # escalations, hold timer, decisions, policy
│   │   ├── takedown/            # playbooks, drafts, approvals, submissions, tracking
│   │   ├── reporting/           # templates, versions, instances, renderers, exports
│   │   ├── comms/               # mail providers, mailboxes, threading, parsing, CC lists
│   │   ├── integrations/        # REST API surface, webhooks, CEF syslog
│   │   └── audit/              # audit events, append-only enforcement, verification
│   ├── migrations_sql/          # raw SQL: RLS policies, append-only triggers, partitions
│   └── tests/
│       ├── isolation/           # tenant isolation suite — runs from sprint 2
│       ├── security/            # injection, SSRF, authz, path traversal
│       └── evals/               # agent golden dataset and evaluation harness
├── frontend/
│   ├── app/                     # console and portal routes
│   ├── components/
│   ├── messages/                # en.json, ar.json
│   └── lib/
├── capture-sandbox/             # hardened Playwright image
├── deploy/
│   ├── docker-compose.yml       # local dev; baseline for the on-premise bundle
│   ├── docker-compose.prod.yml
│   └── runbooks/                # backup, restore, DR, key rotation, incident
├── docs/                        # the documents in this folder
└── .github/workflows/
```

**Module rule:** an app may import another app's `services.py` and `schemas.py`, and nothing else. Cross-app model imports are rejected in review. This is what keeps the monolith modular and preserves the seam for any future extraction.

---

## 4. Testing Strategy

| Layer | Scope | Gate |
|---|---|---|
| Unit | Permutation generation, scoring rules, state machines, redaction, hashing, quota resolution | Every commit |
| **Tenant isolation** | Cross-Tenant access attempted on every endpoint; raw query with no context asserts zero rows; mismatched write asserts rejection; storage path traversal | **Every commit from sprint 2** |
| Integration | Feed adapters against recorded fixtures; capture against a controlled local target; mail against a test mailbox | Every commit |
| Security | Prompt injection, SSRF through capture egress, authorisation bypass, append-only violation attempts | Every commit |
| End-to-end | Detection → evidence → case → report; draft → approval → submission (sandbox); escalation both timeout paths | Nightly and before each milestone |
| Agent evaluation | Golden dataset: precision, recall, false positives, unsupported claims | On prompt or model change |
| Load | Scan throughput, capture backlog, findings list at 100k rows | Before M4 |
| Restore | Automated restore to a clean target with a dated report | Monthly |

**Coverage target:** 70% overall, with the domain logic — scoring, state machines, quota resolution, isolation, redaction — held materially higher. Coverage percentage is a signal, not the goal; the isolation and security suites are the ones that must never be allowed to fail.

---

*End of Technology Stack and Decision Records v1.0.*
