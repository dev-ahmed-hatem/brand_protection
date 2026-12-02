# Documentation index

Nine documents, each authoritative for one thing. Where two appear to
disagree, the one named here as authoritative wins and the other is stale.

| Document | Authoritative for | Status |
|---|---|---|
| `System_Specification.md` | What the platform must do. Requirement ids (`FR-*`, `NFR-*`, `AC-*`) referenced from everywhere else | Signed scope pending (§2 reconciliation table) |
| `Architecture.md` | How it is put together — components, tenancy enforcement, evidence integrity, AI pipeline, deployment, capacity | Current. §7 carries a build-state note |
| `Tech_Stack_Decision.md` | Why each technology was chosen. ADR-001 onwards | All ADRs decided; ADR-OPEN-001 answered in implementation, signature outstanding |
| `AI_Options_Paper.md` | **Where inference happens** — hosted, local or hybrid. A GRC deliverable requiring a signature | ⚠️ Unsigned. §10 blank, §7 provider table empty. Overdue since M0 |
| `AI_Build_State.md` | **What the AI layer actually is today**, the gaps, and how we call a provider once the paper above is signed | Current as of 30 November 2026 |
| `Wiring_Status.md` | What is connected between the frontend and the API, and the conventions anything new must follow | Current. Regenerate counts with `python docs/wiring_audit.py` |
| `Open_Questions_and_Risks.md` | Everything unresolved: risks, deviations, open questions, open technical decisions, assumptions | Current. §0 is the action list to read first |
| `Platform_Guide.md` | How to operate the platform — for the Operator's own staff | — |
| `Client_Meeting_Script.md` | What to say in the client meeting | — |

## Reading order, cold

1. `Open_Questions_and_Risks.md` §0 — what is blocked and on whom.
2. `Wiring_Status.md` — what is connected and the conventions to follow.
3. `AI_Build_State.md` — what the AI layer is, as opposed to what it is
   specified to be. These differ materially.
4. `Architecture.md` for the shape, `System_Specification.md` for the
   requirement behind any particular behaviour.

## The two documents that disagree with the code, on purpose

`System_Specification.md` and `Architecture.md` describe the platform as
specified. Where the build has not caught up, the difference is recorded in
`Wiring_Status.md` (frontend to API) or `AI_Build_State.md` (the AI layer),
and a pointer is left at the place in the specification that is ahead of the
code. Those pointers are the contract: a specification that silently
describes something unbuilt is how a demo becomes a claim nobody can keep.

## Building the PDFs

```bash
python docs/build_pdf.py <doc>.md
```

Markdown → HTML → PDF through headless Chrome, with mermaid diagrams
preserved. Output lands in `docs/brand_protection_sys_spec/`.
