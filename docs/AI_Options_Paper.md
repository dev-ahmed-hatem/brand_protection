# AI / LLM Architecture Options Paper

| Field | Value |
|---|---|
| **Prepared for** | The Operator — project sponsor and GRC/legal function |
| **Prepared by** | Development team |
| **Version** | 1.0 — for approval |
| **Date** | 2 November 2026 |
| **Deliverable reference** | SOW §4.3 (*"the developer should submit, before implementation, a short options memo"*); Proposal milestone **M0 (12 November 2026)** — *"AI options paper"*; Proposal: *"The options paper is delivered at M0 for your approval before regulated data is processed."* |
| **Decision required by** | **12 November 2026** (M0 gate). Implementation of the agent layer begins in Sprint 5 (27 December 2026); a decision after that date carries rework cost. |
| **Classification** | Confidential |

---

> **Status note added 30 November 2026.** This paper decides *where
> inference happens* and remains unsigned — §10 is still blank, and no
> provider has been selected, so §7's verification table is still empty. The
> agent layer has since been built against a deterministic mock, which is why
> that gap has not blocked anything yet. It blocks everything the moment a
> real model is wanted. `AI_Build_State.md` records the build state and the
> separate engineering decision about *how* we call a provider once this
> paper is signed.

## 1. Purpose

The SOW deliberately left the LLM hosting model open to our technical proposal, subject to one hard constraint. This paper presents the options, recommends one, and asks for a recorded signature.

This paper must be approved **before any real regulated-client data is processed by an AI component**.

---

## 2. The Hard Constraint

Quoting SOW §4.3 directly:

> *"for on-premise deployments, no client data (PII, leaked credentials, internal asset names, unresolved case content) may leave the client's network to reach an external AI API."*

This is treated as absolute. Every option below is assessed first against this constraint and only then on quality, cost and maintainability.

A second constraint follows from the Personal Data Protection Law and is recorded here because it shapes the cloud option as well: cross-border transfer of personal data is restricted, and the Operator is the data controller for the SaaS tier. The platform must therefore minimise what is sent to any external service regardless of where it is hosted.

---

## 3. What the AI Actually Does

Understanding the workload is necessary to judge the options, because the quality requirement is narrower than "we need a good model".

| Agent | Milestone | Task | Quality sensitivity |
|---|---|---|---|
| **Triage** | M2 | Classify abuse type, propose severity, explain score factors, flag duplicates | **Low–medium.** Classification over a small, well-defined label set. A mid-sized model performs adequately. |
| **Investigation** | M2 | Summarise evidence, suggest related cases with confidence, propose next steps | **Medium.** Requires careful grounding and honest uncertainty, not deep reasoning. |
| **Search assistant** | M2 | Convert a natural-language question into a constrained filter expression | **Low.** Structured translation over a fixed grammar. |
| **Takedown drafting** | M3 | Write a provider-appropriate abuse report in natural prose | **High.** The output is read by a third party's abuse team. Poor writing directly reduces takedown success. This is the quality-critical workload. |
| **Reporting** | M3 | Write executive summaries separating confirmed from unconfirmed facts | **High.** The output reaches a regulated client's management. |

Three observations follow:

1. **The agents are reasoning-only.** They receive data and emit schema-validated structured output. They hold no tools, make no outbound calls of their own, and cause no effect. Application code performs every action, and every consequential action waits for a human Approver.
2. **The quality-critical work is writing, not reasoning.** Takedown drafting and report writing are where model quality converts to business outcome. Triage and search are comparatively undemanding.
3. **The AI layer is severable.** If no model is available, rule-based detection, scoring, case management and reporting all continue. The model is an enhancement, never the mechanism.

---

## 4. Options

### Option A — Fully local model

A self-hosted open-weight model (Llama-, Qwen- or Mistral-class) running inside the client's environment for on-premise deployments, and the same or a larger model on the Operator's infrastructure for the SaaS tier.

| | |
|---|---|
| **Data residency** | ✅ **Strongest possible.** No client data leaves the deployment boundary under any circumstance. The constraint in §2 is satisfied structurally, not procedurally. |
| **Quality** | Adequate for Triage and Search. **Weaker than frontier hosted models for takedown drafting and report writing** — the two workloads where quality matters most. |
| **Cost** | Shifts from per-token to fixed infrastructure. Running a usefully sized model with acceptable latency requires GPU capacity. **This exceeds the project's stated infrastructure budget of under USD 100 per month by a wide margin.** A CPU-only deployment of a small model is possible but produces noticeably weaker prose. |
| **Maintenance** | Ongoing: model updates, inference server upgrades, capacity management, and re-running the evaluation harness on every model change. This is a continuing operational burden on a small team. |
| **Operational risk** | We own availability. No third-party dependency, but also no third-party operations team. |
| **Code paths** | One. Simplest from a maintenance standpoint. |

### Option B — Hybrid: hosted for SaaS, local for on-premise

A hosted model under a no-retention agreement for the multi-tenant SaaS tier, where the Operator is the data controller and processing terms can be contracted. A self-hosted local model for on-premise deployments.

| | |
|---|---|
| **Data residency** | ✅ **Constraint satisfied.** On-premise uses a local model, so no client data leaves the client's network. SaaS uses a hosted model under a contracted no-retention agreement, with mandatory redaction before inference. |
| **Quality** | ✅ **Best where it matters.** Frontier-model quality for takedown drafting and report writing in the SaaS tier, which is where the pilot and the near-term commercial value sit. |
| **Cost** | ✅ **Fits the budget.** Per-token pricing with no GPU infrastructure for the SaaS tier. Controlled structurally: agents run only on high and critical findings, vision only on pre-screened candidates, per-Tenant and global spend caps, prompt caching. |
| **Maintenance** | The hosted provider handles model operations. The local path for on-premise is additional work — but **deferred to Phase 2 along with the on-premise package itself**, so it costs nothing in this engagement. |
| **Operational risk** | Dependent on an external provider's availability. Mitigated: rule-based detection continues unaffected, and the provider is an environment variable. |
| **Code paths** | **One, in practice.** Because both paths speak the same OpenAI-compatible interface, switching between hosted and local is a change of `LLM_BASE_URL` and `LLM_MODEL`. The SOW's concern about *"two code paths to maintain"* does not materialise under this design. |

### Option C — Gateway with strict redaction as the sole control

A single external model backend for all deployments, with a local pre-processing layer that strips or tokenises personal data and credentials before any prompt leaves the network, re-hydrating locally after the response returns.

| | |
|---|---|
| **Data residency** | ❌ **Does not satisfy §2 as a sole control.** Data still crosses the network boundary; only its content is transformed. The SOW itself states the position plainly: *"redaction pipelines are hard to make airtight and must be independently security-reviewed before use with regulated data — recommended only as a secondary option, not as the sole compliance control."* We agree with that assessment without reservation. |
| **Quality** | Frontier quality throughout. Note, however, that redaction removes context, which measurably degrades output quality — a report summary written about `[[PERSON_1]]` and `[[ORG_2]]` is weaker than one written with the real entities. |
| **Cost** | Lowest infrastructure cost of the three. |
| **Maintenance** | Lower model maintenance, **but materially higher assurance burden**: the redaction pipeline becomes a compliance control and therefore requires independent security review, ongoing testing against new data shapes, and incident handling for any leak. |
| **Operational risk** | **The highest of the three.** A redaction miss on a regulated client's data is a reportable personal-data incident, not a bug. |
| **Code paths** | One. |

**Position on Option C:** we do not recommend it as the compliance control. We do, however, recommend implementing the redaction pipeline itself — as **defence in depth behind** whichever option is chosen, not as the control. That is what Option B as specified below does.

---

## 5. Recommendation

> ### Recommended: **Option B — Hybrid**, with mandatory redaction as a secondary control.

Specifically:

| Element | Decision |
|---|---|
| **SaaS tier (this engagement)** | A hosted model reached through an OpenAI-compatible endpoint, under a written no-retention and no-training agreement, with mandatory redaction before every inference. |
| **On-premise tier (Phase 2)** | A self-hosted open-weight model behind the identical interface. Zero application code change — configuration only. |
| **Redaction** | Mandatory and non-bypassable in **both** tiers. Positioned as defence in depth, never as the primary control. |
| **Abstraction** | One narrow `LLMProvider` interface. Provider and model are environment variables. This is what makes the on-premise commitment credible and reduces the SOW's two-code-path concern to nothing. |
| **Severability** | The AI layer can be disabled entirely without affecting detection, scoring, case management or reporting. |

### Why this option

1. **It satisfies the hard constraint structurally.** On-premise client data never leaves the client's network, because the inference happens inside it. That is a property of the deployment, not a promise about a pipeline.
2. **It puts quality where quality converts to outcome.** Takedown drafting and report writing — the two workloads a third-party abuse team and a bank's management actually read — get frontier quality in the tier that matters commercially now.
3. **It fits the stated budget.** Option A's GPU requirement exceeds the project's infrastructure budget by a wide margin. Option B requires no inference hardware for the SaaS tier.
4. **The dual-path objection does not apply.** The SOW's stated downside of Option B was maintaining two code paths. Under the OpenAI-compatible abstraction there is one code path and two configurations.
5. **It defers correctly.** The local path is needed when on-premise is delivered. On-premise is Phase 2. Building the abstraction now and the local deployment then is the correct sequencing, and the abstraction costs almost nothing today.
6. **It aligns with what was already committed.** The Proposal states: *"Hosting (SOW 4.3, Option B): a hosted LLM for SaaS under a no-retention agreement, with personal data and credentials redacted before inference; a local model for on-premise later."* This paper confirms that commitment after analysis rather than merely restating it.

### What we are explicitly not claiming

- We are **not** claiming the redaction pipeline is airtight. It is not presented as the compliance control.
- We are **not** claiming the platform is certified. Certification applies to the Operator's management system and processes, not to this software (SOW §13 note).
- We are **not** claiming a cloud no-retention agreement removes the Operator's PDPL obligations as data controller. It is a necessary contractual term, not a transfer of responsibility.

---

## 6. Controls That Apply Regardless of the Option Chosen

These are implemented in all cases and are not contingent on the hosting decision.

| # | Control | Requirement reference |
|---|---|---|
| 1 | **Redaction before inference.** Person names, email addresses, telephone numbers, national identifiers, IBANs, card-like numbers, credential-shaped strings and Tenant-internal asset names are tokenised before any prompt leaves the process, and re-hydrated locally after the response returns. Non-bypassable by configuration. | FR-AI-08 |
| 2 | **Untrusted input isolation.** Collected pages, posts and documents are enclosed in nonce-delimited data blocks with a standing instruction that content within them is data only and must never be followed as an instruction. Collected content can never reach the instruction portion of a prompt. | FR-AI-07 |
| 3 | **Reasoning-only agents.** No tools, no outbound calls, no autonomous effect. Application code performs every action. | FR-AI-01…05, ADR-009 |
| 4 | **Human approval on consequential actions.** Takedowns and escalation actions always wait for an Approver. Four-eyes separation enforced server-side. | FR-TKD-08, FR-RBAC-01 |
| 5 | **Tenant scoping.** An agent invocation is scoped to one Tenant and cannot read across Tenants. Enforced by database row-level security, not by prompt construction. | FR-RBAC-03 |
| 6 | **Full audit per invocation.** Provider, model identifier, model version, prompt template id and version, input references (ids, not copies), raw output, parsed output, confidence, token counts, cost, latency, reviewer decision and resulting action. | FR-AI-06 |
| 7 | **Schema enforcement.** Output validated against a declared schema; invalid output retried a bounded number of times, then routed to human review and flagged. | FR-AI-09 |
| 8 | **Graceful fallback.** If the model or provider is unavailable, rule-based detection, scoring, case management and reporting continue. Affected cases are flagged as lacking agent enrichment and the gap is visible in the admin console. | FR-AI-10 |
| 9 | **Quality measurement before release.** Precision, recall, false-positive rate and unsupported-claim rate measured on a maintained golden dataset — including adversarial pages containing injection attempts — before any prompt or model change is released. | FR-AI-11 |
| 10 | **Explainability.** Severity is set by a weighted rule engine that records every contributing factor. The model explains; it never decides. | FR-SCORE-02, ADR-007 |
| 11 | **Spend caps.** Per-Tenant and global monthly spend limits. Breaching a cap pauses agent enrichment and raises an alert; detection is unaffected. | Architecture §7.5 |
| 12 | **No training on our data.** Required contractual term for any hosted provider, verified in writing before any Tenant data is processed. | §7 below |

---

## 7. Provider Selection Criteria

The architecture is deliberately provider-agnostic, so provider selection is a commercial and compliance decision rather than an architectural one. These are the criteria the Operator should apply, in priority order.

| Priority | Criterion | Why it matters here |
|---|---|---|
| 1 | **Written no-retention and no-training terms** | Without this, Tenant content could persist outside the Operator's control. Non-negotiable. |
| 2 | **Data Processing Agreement available** | The Operator is the data controller under PDPL and needs a processor agreement. |
| 3 | **Processing region, and whether it can be constrained** | A region inside or near the Kingdom materially simplifies the cross-border conversation with GRC. A provider that cannot constrain processing region is a harder case to make. |
| 4 | **Writing quality on the two critical workloads** | Takedown drafting and report writing. Evaluate on real examples, not benchmarks. |
| 5 | **OpenAI-compatible endpoint** | Required by the abstraction (ADR-008). Available either natively or through a compatible gateway. |
| 6 | **Vision capability** | Needed for the third stage of visual similarity (FR-SCORE-07). |
| 7 | **Structured-output reliability** | Agents depend on schema-valid JSON; weak adherence costs retries and therefore money. |
| 8 | **Price per million tokens, input and output** | Important, but it ranks below residency and quality because the controlled call volume keeps total spend modest under any mainstream provider. |
| 9 | **Rate limits and availability history** | |
| 10 | **An open-weight model of comparable family for the Phase 2 local path** | Reduces prompt-portability work later. |

### Candidate families

Named as families rather than specific versions, because specific model versions and prices change on a timescale shorter than this project:

| Category | Candidates | Notes |
|---|---|---|
| **Hosted frontier** | Anthropic Claude family; OpenAI GPT family; Google Gemini family | The Proposal names Claude as the example. Any of these meets the quality bar for drafting and reporting. Selection should turn on criteria 1–3 above. |
| **Hosted via aggregating gateway** | A gateway exposing multiple providers behind one OpenAI-compatible key | Convenient for side-by-side evaluation. **Note for GRC: a gateway inserts an additional processor into the data path, which must be assessed and contracted separately.** |
| **Open-weight, self-hosted (Phase 2)** | Qwen instruction-tuned models; Llama instruction-tuned models; Mistral instruction-tuned models | All serve an OpenAI-compatible endpoint through common inference servers (for example vLLM), so they drop into the existing abstraction. |

### To be completed before sign-off

Prices and limits must be verified against the providers' current published terms at the time of decision, not taken from this document. We will complete this table with verified figures and present it with the sign-off request.

| Provider | Model | Input price / 1M tokens | Output price / 1M tokens | Processing region options | No-retention terms | DPA available | Vision | Verified on |
|---|---|---|---|---|---|---|---|---|
| | | | | | | | | |
| | | | | | | | | |
| | | | | | | | | |

---

## 8. Cost Model

Spend is controlled structurally rather than by forecasting. The design holds total LLM cost low by **reducing call volume**, which is far more effective than choosing a cheaper model.

| Control | Effect on spend |
|---|---|
| Agents invoked only on `high` and `critical` findings | The long tail of informational and low findings is handled entirely by the rule engine at zero marginal cost. This is the single largest lever. |
| Vision invoked only after perceptual-hash **and** embedding screening both pass | Reduces vision calls from potentially thousands per day to an estimated ten to thirty. |
| Context assembled from specific fields by id, never by dumping a case | Keeps prompts small and predictable rather than growing with case history. |
| Prompt caching on the shared instruction prefix where the provider supports it | Reduces repeated input cost across invocations. |
| Takedown and report drafting are per-case and per-period events | Naturally low volume — these are the expensive calls but there are few of them. |
| Per-Tenant and global monthly spend caps | A hard ceiling. Breaching it pauses enrichment and alerts; it never silently overspends and never affects detection. |
| Every invocation records tokens, latency and cost | Spend is observable per Tenant, per agent and per model in the admin console, so drift is visible before it becomes a surprise. |

**Pilot expectation.** At the pilot scale defined in `Architecture.md` §10 — ten Tenants, agents on high and critical findings only, vision on pre-screened candidates — LLM spend is expected to be a modest fraction of the monthly operating budget. A verified figure will accompany the completed provider table in §7, calculated from that provider's published prices and our measured token volumes from the M1 build.

---

## 9. Risks and Mitigations

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | **Prompt injection** from a captured page or social post alters agent behaviour | Medium | Medium | Nonce-delimited data blocks; standing system constraint; reasoning-only agents with no tools, so a compromised output is a JSON document a human reviews rather than an action; adversarial cases in the evaluation set; human approval on every consequential action |
| 2 | **Redaction miss** sends personal data to an external provider | Low–medium | **High** (reportable incident) | Layered detection (entity recognition plus pattern rules plus per-Tenant deny list); redaction tested as a first-class test suite; **on-premise avoids external inference entirely**; no-retention contractual terms limit exposure; incident procedure documented |
| 3 | **Provider outage** | Medium | Low | Rule-based detection continues; affected cases flagged; provider is an environment variable, so failover is a configuration change |
| 4 | **Cost overrun** | Low | Medium | Per-Tenant and global caps that pause enrichment; cost recorded per invocation; volume controls in §8 |
| 5 | **Model deprecation or behaviour change** by the provider | Medium | Medium | Model pinned by identifier; evaluation harness re-run before any change; prompts versioned alongside the schemas |
| 6 | **Hallucinated or unsupported claims** reach a client report | Medium | **High** (credibility with a regulated client) | Every assertion must cite an evidence object id; inferences explicitly labelled; unsupported-claim rate measured as a release gate; human review before any report is issued |
| 7 | **GRC rejects the chosen hosting option** after work has begun | Low | **High** | This paper exists to obtain the decision at M0, before implementation in Sprint 5. The abstraction means a change of option is a configuration change rather than a rewrite — but the local path would need to be built earlier than planned, which is a schedule impact |
| 8 | **Local model quality is insufficient** for takedown drafting at Phase 2 | Medium | Medium | Evaluation harness measures it before release; drafting can remain a hosted-tier capability with on-premise deployments producing a simpler template-based draft for analyst completion. This trade-off must be disclosed to on-premise clients in advance |

---

## 10. Decision Record

This section must be completed and returned before the agent layer is implemented (Sprint 5, from 27 December 2026), and before any real regulated-client data is processed by an AI component.

```
Option selected:            [ ] A — Fully local
                            [ ] B — Hybrid  (recommended)
                            [ ] C — Gateway with redaction as sole control
                            [ ] Other: ______________________________

Provider selected (SaaS):   ________________________________________

Model selected (SaaS):      ________________________________________

Processing region:          ________________________________________

No-retention terms:         [ ] Confirmed in writing    Reference: __________

DPA executed:               [ ] Yes   [ ] Pending       Reference: __________

Conditions or limitations imposed by GRC:
____________________________________________________________________
____________________________________________________________________

Approved by (Operator sponsor):   __________________  Date: __________

Reviewed by (Operator GRC):       __________________  Date: __________
```

---

*End of AI / LLM Architecture Options Paper v1.0.*
