# ADR-001: Structure-aware, access-scoped, labelled retrieval for software delivery questions

Status: Accepted (synthetic-data demo)
Date: 2026-12-26

## Context

Engineers ask questions that cross code, OpenAPI contracts, CI workflows, runbooks and
production telemetry, for example "why does POST /v1/orders return 5xx since the last
deploy?". A plain text RAG baseline (split files into text windows, embed, retrieve, answer)
can find code text but cannot tell which function a line belongs to, which API version a
document describes, which deployment a trace belongs to, or whether a question is allowed
for the caller. It also tends to present correlation as cause.

## Decision

1. Index by structure, not by text windows alone. Python uses `ast` for symbols, call names
   and route decorators; OpenAPI and GitHub Actions use PyYAML; Markdown uses headings. Go and
   other languages fall back to 40-line windows and are labelled `coverage: fallback`
   (confidence 0.5) so the answer discloses the gap.
2. Store the structured facts in PostgreSQL 17 with pgvector: chunks with line ranges,
   `data.api_operations` with spec versions, `data.graph_edges`, `data.telemetry_evidence`.
   Retrieval fuses vector and lexical rankings with reciprocal rank fusion.
3. Scope every question through the control plane. The control plane issues a signed
   `PolicyDecision` envelope (HMAC-SHA256, kid `pdp-hmac-2026-12`, subject-bound, short expiry).
   The data plane verifies the envelope and only searches the allowed repos, signals and
   environments. Denials are returned with a reason code (for example
   `ENVIRONMENT_NOT_ENTITLED`, `REPO_NOT_GRANTED`, `TENANT_DISABLED`). Decisions are not cached.
4. Scan for secrets before indexing. Private-key files are blocked, assignment secrets are
   redacted, and only SHA-256 fingerprints are stored. Vendored and generated paths are excluded
   unless configured.
5. Label every claim. `verified` requires resolvable evidence. Deployment-to-spike alignment is
   `verified` only when a failing trace or log of the same deployment names a changed,
   reachable function; otherwise it is a `hypothesis` with confidence capped at 0.6. Missing
   evidence (for example 10% trace sampling) is stated as missing, not hidden.
6. Verify citations after generation. A citation verifier resolves every code, doc, CI, API and
   telemetry reference and downgrades unresolved verified claims to `missing`.
7. Record each question in an append-only audit table (question stored as SHA-256).

## Alternatives considered

- Text-only RAG baseline: simpler, and it still answers "where is reserve_stock defined"
  (code recall@5 was 1.0 on this fixture set). It cannot support version pins, symbol-level
  citations, access scoping or hypothesis labels. Measured in `docs/evaluation/eval-report.md`.
- LLM-only answering with a hosted model: rejected for the default path. The deterministic
  answerer produces the claims; the Azure chat answerer is behind `FF_AZURE_CHAT_ENABLED`
  and only rewrites the summary sentence.
- A cross-encoder reranker: deferred. The fixture corpus is small enough that RRF is measured
  sufficient; revisit with a larger corpus.

## Consequences

- Positive: answers are checkable (citations resolve), scoped (denials are visible), and calibrated
  (hypotheses are labelled).
- Negative: structure parsers are per-language work; the fallback path is weaker; name-based
  call-graph reachability can over-approximate; the offline hashing embedder is lexical, not
  semantic, so real Azure embeddings are needed for paraphrase recall.
- Operational: incremental indexing re-stamps unchanged chunks and deletes stale ones; the stale
  reference check must report 0 after each run.
