# Evaluation report

Source: `docs/evaluation/eval-results.json`, produced by `python3 scripts/run_eval.py --repeat 3`
against the running compose stack (18 queries in `backend/data/fixtures/eval_queries.json`, 3 samples
each, 54 latency samples). All data is synthetic. Numbers below are from that single run on
2026-12-26; they are not a benchmark of a production system.

## Structured pipeline (live)

| Metric | Result | Basis |
|---|---|---|
| Evidence recall@5 | 1.00 | 10 queries with expected evidence |
| Citation correctness | 1.00 | 26 code citations checked against the indexed file and line range |
| Version alignment | 1.00 | pinned API questions cite only the pinned spec version |
| Groundedness | 0.982 | labelled (verified or hypothesis) claims with at least one citation |
| Denial accuracy | 1.00 | 3 denial queries return the expected reason code |
| Hypothesis calibration | 1.00 | hypotheses carry confidence at or below 0.6 |
| Secret leaks | 0 | fixture secret value absent from all responses |
| Excluded-path leaks | 0 | vendor and generated paths absent from all responses |
| Extraction uncertainty disclosed | 1.00 | blocked and fallback files are listed |

Groundedness is below 1.0. The eval script counts a claim as grounded when it has a non-empty citation
list. One or more labelled claims in this run had no citation. I did not trace which query produced that
claim, so the cause is not known. Treat it as an open item.

## Text-only baseline (same fixtures)

| Capability | Result |
|---|---|
| Code recall@5 | 1.00 |
| Version alignment | 0.00 |
| Symbol-level citations | not supported (text windows carry no symbol or spec version) |
| Access control | not applicable (text index has no scope) |
| Hypothesis labels | not supported (no trace or log linkage) |

The baseline finds the right code text, so retrieval alone is not the gap. The gap is in what the
answer can say and prove.

## Latency (local compose, single user)

p50 11.7 ms, p95 25.2 ms over 54 samples. These are server-side timings from the query response, not
end-to-end browser timings, and they exclude the Azure models (not used in this run).

## Limits of this evaluation

- 18 hand-written queries over one small synthetic corpus. Recall and calibration numbers will move with
  a different corpus.
- Embeddings are the offline hashing embedder (lexical). Semantic paraphrase recall was not measured.
- Telemetry is a synthetic 10% trace sample; alignment is a lower bound by design.
- The Azure chat and embedding paths were not exercised (no Azure resources).
