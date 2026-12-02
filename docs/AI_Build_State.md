# AI Layer — Build State and the Orchestration Decision

| Field | Value |
|---|---|
| **Version** | 1.0 |
| **Date** | 30 November 2026 |
| **Status** | ADR-OPEN-001 answered in implementation — confirm and sign (§4). One new decision open: the provider adapter (§5). |
| **Companion documents** | `AI_Options_Paper.md` (hosting), `Tech_Stack_Decision.md` (ADR-008, ADR-009, ADR-OPEN-001), `Architecture.md` §7, `Open_Questions_and_Risks.md` (T-01, T-02, T-10), `Wiring_Status.md` |

---

## 1. Purpose

Two things that were not written down anywhere.

**What the AI layer actually is today**, as distinct from what the
specification describes. The orchestration is built and tested; the thing it
orchestrates is not. That distinction does not appear in any document, and
anyone reading `Architecture.md` §7 would reasonably conclude the layer is
finished.

**Whether to keep the hand-built orchestration or adopt a framework.**
`ADR-OPEN-001` framed this question in November and left it open for a Sprint 5
decision. Code has since been written. This document records what was built,
tests the original recommendation against it, and separates out the decision
that is genuinely still open — which is not the one the ADR asked.

`AI_Options_Paper.md` is unaffected. That paper decides *where inference
happens* (hosted, local, hybrid) and is a GRC deliverable. This document is
about *how we call it* and is an engineering decision.

---

## 2. What is built

Measured on 30 November 2026.

| Component | File | Lines | Satisfies |
|---|---|---|---|
| Orchestration pipeline | `apps/agents/services.py` | 944 | FR-AI-01…12 |
| Output schemas and validation | `apps/agents/schemas.py` | 284 | FR-AI-09 |
| Redaction and re-hydration | `apps/agents/redaction.py` | 237 | FR-AI-08 |
| Invocation, claim, spend and template models | `apps/agents/models.py` | 257 | FR-AI-06 |
| Review and metrics endpoints | `apps/agents/api.py` | 273 | FR-AI-12, AC-M4-05 |
| Provider interface and prompt assembler | `adapters/llm/base.py` | 167 | ADR-008, FR-AI-07 |
| Deterministic mock provider | `adapters/llm/mock.py` | 490 | — |
| Tests | `tests/test_agents.py` | 702 (36 cases) | — |

The pipeline is `Architecture.md` §7.1 in order, and each stage is enforced
where it cannot be skipped rather than where it is convenient:

- **Context by id.** `_evidence_blocks()` pulls named fields by evidence id
  and truncates each at 6,000 characters. A case is never dumped into a
  prompt.
- **Redaction before egress.** Applied inside `_invoke()`, the single path to
  any provider. There is no parameter that disables it.
- **The data boundary is structural.** `Prompt` has separate `instruction`
  and `data_blocks` fields, so a caller has nowhere to interpolate a captured
  page into the instruction even by mistake. `assemble()` fences each block
  with a per-invocation nonce and refuses to assemble if collected content
  contains that nonce.
- **Tenant binding.** The call runs inside `agent_context(tenant_id, …)`, so
  row-level security applies to anything a context builder might read
  (FR-RBAC-03).
- **Spend caps.** Checked before the call, recorded after it, per tenant and
  globally, with the cap pausing enrichment rather than detection.
- **Invalid output is not an answer.** Bounded retries inside the provider,
  then `valid=False`, a flagged finding and human review — never a stored
  proposal.
- **Citations are checked** against the evidence ids actually shown, so a
  fabricated reference fails validation. An *absent* citation does not fail;
  it is counted as an unsupported claim, which is a different measurement.
- **Full audit per invocation**: provider, model id, model version, prompt
  template id *and version*, input refs, raw output, parsed output, outcome,
  confidence, tokens in and out, latency, cost, retry count, redacted entity
  counts, reviewer decision, resulting action.

Five agents exist: triage, investigation, takedown drafting, reporting
summary, search assistant. All are reasoning-only per ADR-009.

---

## 3. What is not built

Four gaps. The first blocks everything; the rest are commitments that have
not been met and are not recorded anywhere else.

### G-1 — There is no real LLM provider

`LLM_PROVIDER` defaults to `adapters.llm.mock.MockLLMProvider`. The only
implementations are the mock and two deliberate-failure variants. There is no
HTTP client in the adapter package, and no HTTP or LLM library in
`pyproject.toml` at all. `LLM_BASE_URL` is read from the environment in
`config/settings/base.py` and used by nothing.

So: the agent layer is complete and exercised end to end against a model that
does not exist. Everything downstream of `provider.complete()` is real —
validation, audit, spend, review, metrics — and the completion itself is
synthetic. The mock is honest about this (it sets `synthetic=True`, which
surfaces in the console so a demo is never mistaken for model output), but no
document says the platform cannot presently call a model.

**This is the gap. §5 is about closing it.**

### G-2 — The redaction NER stage is a stub

`Tech_Stack_Decision.md` records the redaction engine as *"Microsoft Presidio
+ pattern rules + per-Tenant deny list"*. Presidio is not installed. What
exists is the pattern half and the deny-list half; `_ner_entities()` is a
named placeholder that returns nothing, and the module's own docstring says
so plainly.

The consequence is specific rather than general: **unstructured person names
are not redacted.** Credentials, card numbers, national identifiers, IBANs,
email addresses and phone numbers are, because those have patterns. A name
appearing in captured page text does not, unless it is on that tenant's deny
list.

This matters more under the hosted tier than the local one, which is the
argument `AI_Options_Paper.md` already makes — redaction is defence in depth
behind the choice of inference location, not the control. But the stack
document currently claims a capability the code does not have, and that is
the kind of difference a GRC reviewer is entitled to find in the document
rather than in the source.

### G-3 — The evaluation harness is not built

FR-AI-11 and `Architecture.md` §7.6 promise a golden dataset of labelled
findings, including adversarial injection cases, run in CI on every prompt or
model change, with a regression beyond threshold blocking release.

What exists is `quality_metrics()`, which computes precision, rejection rate
and unsupported-claim rate **from live reviewer decisions**. That is a real
and useful measurement, and it is deliberately not the same thing: it reports
what analysts did last month, not what a prompt change will do next week. It
cannot block a release, because it has nothing to compare against.

T-10 in `Open_Questions_and_Risks.md` sizes the dataset at a minimum of 200
labelled findings and is still open. Nothing has been collected.

### G-4 — The visual similarity ladder has one rung

`Tech_Stack_Decision.md` records a three-stage cost ladder for FR-SCORE-07:
`imagehash` (pHash/dHash) → CLIP ViT-B/32 on CPU → LLM vision. Stage 1 is
built and used — `detection/services.py` computes a perceptual hash and a
Hamming distance against reference logins, and that distance feeds the
scoring engine. Stages 2 and 3 do not exist: there is no embedding code, no
`pgvector` usage for image vectors, and no vision call.

Two consequences worth stating. The screening that `AI_Options_Paper.md` §8
relies on to keep vision calls down to "ten to thirty per day" is not in
place, so that cost control is currently untested rather than implemented.
And T-02 — whether CPU CLIP latency is acceptable at pilot volume — cannot be
answered, because nothing has been measured.

---

## 4. ADR-OPEN-001 — answered by the implementation

`ADR-OPEN-001` asked whether to orchestrate the agents with no framework
(Option 1), PydanticAI (2), LangGraph/LangChain (3) or DSPy (4), and
recommended `1 > 2 >> 3 > 4` with the firm part being the exclusion of 3 and
4. The code implements **Option 1**: a shared `_invoke()` helper, Pydantic and
JSON-schema output contracts, prompts as versioned rows and literal text, and
one narrow `LLMProvider` Protocol.

The decision has held up better than the ADR predicted, and the reason is
worth recording because it generalises.

The ADR estimated Option 1 at roughly 450 lines. The part a framework would
actually have replaced — assemble, call, validate, retry — is `_invoke()`
plus `assemble()`, about **300 lines**. The rest of the agent layer, around
**1,700 lines**, is compliance machinery that no framework supplies:

| Built | Would a framework have given it? |
|---|---|
| Redaction before egress, non-bypassable | No |
| Nonce-fenced data boundary that refuses forged delimiters | No |
| Per-tenant RLS binding for the duration of the call | No |
| Audit carrying prompt-template id *and version* alongside model version | Partially, as tracing — but to an external SaaS |
| Per-tenant and global spend caps that pause enrichment, not detection | No |
| Claim-level citation checking against shown evidence ids | No |
| Graceful degradation that flags a finding and continues | No |
| Reviewer decisions feeding a quality metric | No |

So the ratio is roughly 1:6 between the part a framework would have helped
with and the part it would not. Adopting one would have replaced 300 lines we
understand with a dependency we would have had to bend around all 1,700 — and
the bending is in exactly the places that are contractual.

**The original objection was also the right one.** The ADR rejected
LangGraph/LangChain primarily because it abstracts prompt construction, and
an auditor must be able to read the exact prompt that produced an output. In
the built system that commitment is met concretely: `input_refs`,
`prompt_template_id_text`, `prompt_version`, `raw_output` and the assembled
nonce structure are all recorded per invocation. A framework that assembles
prompts internally would have had to be made to surrender all of that.

> **Required:** move `ADR-OPEN-001` to Accepted, Option 1, in
> `Tech_Stack_Decision.md`, and close T-01 in `Open_Questions_and_Risks.md`.
> The signature block is in that ADR. The rationale above can be cited.

---

## 5. The decision that is open: the provider adapter

This is a narrower question than ADR-OPEN-001 and it is the one blocking
everything in §3.

**What it has to satisfy**, taken from the interface that already exists:

| Requirement | Source |
|---|---|
| Implement `complete(Prompt) -> LlmResult`, and nothing else | ADR-008 |
| Return tokens in and out, latency, cost, model version, retry count | FR-AI-06 |
| Retry invalid output a bounded number of times, then return `valid=False` | FR-AI-09 |
| Raise `AdapterUnavailable` only when the provider is unreachable | FR-AI-10 |
| Never raise on bad model output | FR-AI-09 |
| Work against a locally hosted model by changing `LLM_BASE_URL` alone | SOW §4.3, ADR-008 |
| No streaming, no tool calling, no vendor extensions | ADR-008, ADR-009 |
| Add as little as possible to the SBOM | NFR-SEC-09 |

### Options

**P-1 — Plain `httpx` against the OpenAI-compatible chat-completions contract.**
One adapter class, one POST, `response_format` with a JSON schema where the
endpoint supports it, token counts read from the response `usage` block, cost
computed from a small per-model price table in settings.

| | |
|---|---|
| Residency and on-prem | ✅ Best. vLLM, Ollama, llama.cpp, LM Studio and every hosted gateway serve this contract, so the on-premise commitment really is a `LLM_BASE_URL` change. |
| Dependency weight | One well-maintained HTTP library, already a transitive dependency of much of the stack. |
| Structured output | Provider JSON-schema mode where available; `validate_output()` remains the authority either way. |
| Cost accounting | Ours, explicit, from `usage`. A price table is a settings dict. |
| GRC / SBOM | Nothing new to assess. |
| Effort | ~200 lines plus tests. |
| Weakness | No native access to vendor-specific features — notably Anthropic-style prompt caching, which `AI_Options_Paper.md` §8 lists as a cost control. |

**P-2 — The `openai` SDK, pointed at `base_url`.**
Same contract, someone else's HTTP handling, retries and typing.

| | |
|---|---|
| Residency and on-prem | ✅ Works against any OpenAI-compatible endpoint. |
| Dependency weight | A vendor SDK and its tree for a contract we use perhaps 5% of. |
| Cost accounting | Still ours. |
| GRC / SBOM | A vendor-named dependency in the SBOM of an on-premise bundle that may be pointed at a local model invites exactly the question you do not want to answer twice. |
| Effort | ~120 lines. |
| Weakness | Couples the on-premise path's dependency list to one vendor's release cadence for no capability we need. |

**P-3 — `litellm`.** One call shape across a hundred providers, with native
Anthropic, Gemini and Bedrock paths as well as the OpenAI contract.

| | |
|---|---|
| Residency and on-prem | ✅ Capable, including local backends. |
| Dependency weight | ❌ Large and fast-moving; it carries provider SDKs transitively. |
| Cost accounting | Provided, and genuinely good — a maintained price table across providers. |
| GRC / SBOM | A substantial new surface in a regulated data path, and the price of it is paid again at every on-premise deployment. |
| Effort | ~80 lines. |
| Weakness | It duplicates the abstraction we already built and tested. `LLMProvider` *is* our litellm, with exactly the surface we need and no more. Adopting it would put two abstractions in series. |

**P-4 — Native vendor SDKs, one adapter class each.**
An Anthropic adapter, an OpenAI adapter, a local adapter, each implementing
the same Protocol.

| | |
|---|---|
| Residency and on-prem | ✅ The local adapter is unaffected by the others. |
| Capability | ✅ Best. Native prompt caching, native structured output, native cost fields. |
| Dependency weight | Two or three vendor SDKs, but each is isolated behind the Protocol and only the configured one loads. |
| Effort | ~200 lines each. |
| Weakness | More code and more prompt-portability risk: features used on one adapter are absent on another, and `AI_Options_Paper.md` risk 8 (local quality insufficient at Phase 2) gets worse the more the hosted path depends on hosted-only features. |

**P-5 — A self-hosted gateway (LiteLLM proxy, vLLM router, or similar) as a
separate service.** The application speaks OpenAI-compatible to a gateway we
run; the gateway speaks to whatever is behind it.

| | |
|---|---|
| Residency and on-prem | ✅ Strong, and it keeps vendor SDKs out of the application entirely. |
| Capability | Central key management, routing, failover, spend observability. |
| GRC | ⚠️ `AI_Options_Paper.md` §7 already flags this: *"a gateway inserts an additional processor into the data path, which must be assessed and contracted separately."* Self-hosting removes the contractual half of that objection but not the assessment half. |
| Effort | Application side is P-1. Operationally it is a new service to deploy, secure, monitor and back up. |
| Weakness | ❌ Against the budget and the deployment model. `Architecture.md` §9 is a single host under USD 100 per month and an on-premise bundle a client installs. A second service in the data path is the wrong shape for both. |

### Recommendation

> **P-1 now. P-4 later, and only if a measurement justifies it.**

Build one `HttpLLMProvider` against the OpenAI-compatible contract. It is the
contract the abstraction was designed around, it is the contract every local
inference server speaks, and it is the only option that adds nothing to the
on-premise bundle's dependency list.

If, after the provider is selected under `AI_Options_Paper.md` §7 and
measured, a vendor-native feature turns out to matter — prompt caching on the
shared instruction prefix is the realistic candidate, since §8 counts on it —
add a second adapter class implementing the same Protocol. **That is what the
Protocol is for**, and it is a decision to take with a measurement in hand
rather than in advance.

Two rules to carry into the build:

1. **`validate_output()` stays the authority.** Provider JSON-schema modes
   reduce retries; they do not remove the need to validate, because the
   citation check against shown evidence ids is ours and no provider knows
   about it.
2. **The price table lives in settings, versioned, with the date it was
   verified.** Prices change faster than this document, which is the same
   reason `AI_Options_Paper.md` §7 refuses to print them.

---

## 6. Should we adopt a framework after all?

Asked directly, and answered directly: **no.** The reasoning in §4 is not a
sunk-cost argument — it is that the work these frameworks exist to do is work
this system deliberately does not have.

| Framework family | What it is for | Why not here |
|---|---|---|
| **LangGraph / LangChain** | Multi-step graphs, tool loops, checkpointed human-in-the-loop state machines | We have no loops and no tools (ADR-009). Prompt construction is abstracted, which is the decisive objection against the audit commitment. Large dependency tree, frequent breaking changes, SaaS-hosted tracing. |
| **CrewAI, AutoGen / AG2** | Multiple agents delegating to each other and conversing | There is no delegation here. Five independent one-shot calls, each reviewed by a human. The abstraction has nothing to hold. |
| **LlamaIndex, Haystack** | Retrieval-augmented pipelines over document corpora | Our context is assembled by id from our own database with row-level security applied. A retrieval layer would sit between the agent and the tenant boundary, which is precisely where we do not want an abstraction. |
| **Semantic Kernel** | Plugin/skill orchestration, strongest in .NET | Same objections as LangGraph, with a smaller Python community. |
| **DSPy** | Declarative specification with automatic prompt optimisation | The final prompt is machine-generated — the hardest case for "an auditor must read the exact prompt". Still genuinely interesting once a labelled dataset exists (see §7); still not the orchestration layer. |
| **PydanticAI** | Typed, structured-output-first agent framework | The closest fit, and the ADR ranked it second for good reason. But its value is validation and bounded retry, which are built and tested, and its companion tracing is external SaaS. It would now be a migration, not a head start. |
| **Instructor, Outlines, BAML** | Structured output from LLMs, narrowly | Genuinely narrow and genuinely good. Worth considering *inside* the provider adapter if retry rates turn out to be high — a library for one stage, not a framework for the layer. |

**The one condition that would change this answer.** If a future requirement
gives an agent a tool, a loop, or authority to act without a human — if, say,
an investigation agent were allowed to request an additional capture and
reason over the result — then the orchestration becomes a state machine with
checkpoints and resumability, and hand-rolling that is a bad idea. That would
mean revisiting ADR-009 first, which is a contractual conversation and not an
engineering one. **Until ADR-009 changes, no framework earns its place.**

---

## 7. Sequenced plan

Ordered by what unblocks what.

| # | Work | Why it is in this position | Refs |
|---|---|---|---|
| 1 | **Decide the provider** under `AI_Options_Paper.md` §7, and complete that paper's §7 table with verified prices and terms | Every item below needs a real endpoint. It is also an unmet M0 deliverable. | §5, G-1 |
| 2 | **Build `HttpLLMProvider`** (P-1), with its tests, its price table and its retry policy | Closes G-1. The mock stays as the default for development, tests and demos. | §5 |
| 3 | **Start collecting the golden dataset** from review decisions already being recorded | It takes calendar time to accumulate 200 labelled findings. Starting it late is what makes an evaluation gate slip. | G-3, T-10 |
| 4 | **Build the evaluation harness and wire it into CI** as a release gate | This is a promised control (FR-AI-11) with a measurable definition already implemented in `quality_metrics()`. | G-3 |
| 5 | **Decide on Presidio**, and either install it or amend `Tech_Stack_Decision.md` to describe what is actually built | A document claiming a control that does not exist is worse than a documented limitation. Either outcome is acceptable; the current state is not. | G-2 |
| 6 | **Add CLIP screening**, then LLM vision behind it | Stage 2 is what makes stage 3 affordable, and T-02 cannot be answered until stage 2 is measured. | G-4, T-02 |

Items 1 and 2 are the engagement's critical path for anything AI-shaped.
Item 3 costs almost nothing today and a great deal if deferred.

---

## 8. Decision record

```
ADR-OPEN-001 (agent orchestration):   [ ] Accept Option 1 as implemented
                                      [ ] Other: ______________________

Provider adapter approach:            [ ] P-1  httpx, OpenAI-compatible  (recommended)
                                      [ ] P-2  openai SDK
                                      [ ] P-3  litellm
                                      [ ] P-4  native vendor SDKs
                                      [ ] P-5  self-hosted gateway

Presidio (G-2):                       [ ] Install    [ ] Amend the document

Decided by:      ________________________________  Date: __________
```

---

*End of AI Layer — Build State and the Orchestration Decision v1.0.*
