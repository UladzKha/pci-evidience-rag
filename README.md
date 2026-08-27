# pci-evidence-rag

A local, multi-agent RAG system that drafts answers to a PCI DSS SAQ A
questionnaire from a corpus of evidence documents — and tells the human
reviewer which of its answers can be trusted.

> **Not an attestation tool.** This system drafts and flags; a human
> compliance owner still signs. See `IDEA.md` §1 for the full framing.

## Status

Step 3 of 6 complete. The pipeline runs end-to-end on the real corpus and
has produced its second measured number. See `HANDOFF.md` for detailed
state, open decisions, and tech debt.

| Step                                           | Status                                            |
| ---------------------------------------------- | ------------------------------------------------- |
| 1. Data (synthetic corpus + ground truth)      | done                                              |
| 2. Thin path (first measured number)           | done — 26/38 exact match, false-green 2/38        |
| 3. Workflow (LlamaIndex Workflows graph)       | done — 27/38 exact match, false-green 3/38        |
| 4. Confidence (NLI, probe, traffic light)      | next                                              |
| 5. UI (Streamlit)                              | blocked on 4                                      |
| 6. Measure (threshold sweep, failure analysis) | blocked on 5                                      |

## Results so far

38 hand-labelled sub-claims, run through the full graph
(`python -m step3_workflow.run_batch --fresh`):

| Label category  | Correct |
| --------------- | ------- |
| MET             | 15/15   |
| NOT_MET         | 10/10   |
| NOT_APPLICABLE  | 2/8     |
| NEEDS_HUMAN     | 0/5     |

**Read this honestly.** 71% overall is carried entirely by the easy
categories — 25/25 where the answer is obvious, 2/13 where it isn't.
Against the thin path's 68%, the architecture bought one sub-claim out of
38 while false-green went *up* (2 → 3). On the headline metric of
`IDEA.md` §11, Step 3 is worse than the dumbest possible baseline.

Two further findings that matter more than the percentage:

- **The checker never produced `NEEDS_HUMAN` — not once in 38
  sub-claims.** Every yellow in the output came from a deterministic
  gate. The signal branch doesn't need calibrating; it doesn't exist.
- **The gates' net contribution on this corpus is negative.** They caught
  zero false-greens and corrupted two correct answers (both
  `NOT_APPLICABLE`, downgraded on a date check that the verdict makes
  irrelevant). Without gates the score would be 29/38.

Both are written up in `step3_findings.md`. Findings like these are the
point — `IDEA.md` §11 asks for a failure analysis, not a leaderboard.

## Why this exists

Filling a PCI DSS questionnaire isn't hard because the answers are
unknown — it's hard because someone has to locate the current supporting
evidence for every requirement, across many documents, and personally
attest it's true. This system automates the mechanical search for the
~70% of items with clear evidence, and surfaces the remaining ~30% as an
explicit, exportable gap list — rather than pretending to answer
everything.

Two purposes: a personal deep-dive into PCI DSS + RAG architecture, and a
working demo for an AI-practitioners meetup group (turning a verbally
floated idea into a working prototype).

## Project structure

```
IDEA.md                        — full spec, read this first
HANDOFF.md                     — current state, in detail, for picking up work
data/corpus/                   — 20 synthetic evidence documents (YAML front-matter)
labels/                        — 38 hand-labelled sub-claim verdicts
runs/                          — per-sub-claim batch results (gitignored)
thin_path_findings.md          — Step 2 findings log
step3_findings.md              — Step 3 findings log
tests/test_verifier.py         — 10 tests over the gates
step3_workflow/                — Step 3: LlamaIndex Workflow graph
├── events.py                    typed events for the pipeline
├── workflow.py                   the graph itself (fan-out/fan-in per sub-claim)
├── config.py                      AS_OF_DATE — run-level configuration
├── ingestion.py                    Docling + HybridChunker, front-matter validation
├── retrieval.py                     hybrid BM25 + dense + RRF fusion + rerank
├── checker.py                        Compliance Checker — Ollama, schema-constrained JSON
├── verifier.py                        deterministic gates — hand-authored only, see below
├── stubs.py                            mock components for smoke-testing the graph
├── migrate_corpus.py                    one-off: added front-matter to the real corpus
├── run_demo.py                           single question, real or stubbed
└── run_batch.py                           all 38 sub-claims, scored against ground truth
```

## Core design principle

> The pipeline is a deterministic state machine. LLMs are called _inside_
> steps. They never decide the route.

Concretely: the orchestrator is code, not an LLM router. Any LLM output
that fails a deterministic gate is downgraded, never retried into
acceptance. Every claim shown to a reviewer traces back to a chunk ID that
exists in the index — chunk IDs come from the model, text comes from the
index, never the reverse.

The checker's pre-gate verdict is carried through to the output alongside
the gated one, so that every downgrade is attributable to the gate that
caused it. Without that, "gates override scores" is an architectural claim
with no evidence behind it.

## Boundaries (non-negotiable, see IDEA.md §12)

Two things in this repo are **hand-authored by Ulad only**, never by a
coding agent:

- **The deterministic verification layer**
  (`step3_workflow/verifier.py::verify_gates()`). This is the safety
  mechanism the whole project is defended on. Implemented: four gates,
  hand-written, covered by tests. Any future gate is hand-written too.
- **Ground-truth verdict labels** (`labels/ground_truth_template.csv`).
  Already hand-labelled (Step 1). Model-generated labels would make every
  downstream metric meaningless.

No real company data ever goes in this repository — synthetic corpus only
("Fictitious Goods Inc.").

## Quickstart

Requires a running Ollama on `localhost:11434` with `bge-m3:latest` and
the checker model pulled, plus a local GPU for the reranker.

```bash
uv venv --python 3.12 .venv312 && source .venv312/bin/activate
pip install -r requirements.txt

python -m step3_workflow.run_demo --stubs    # graph shape only, no GPU, no corpus
python -m step3_workflow.run_demo --fresh    # one question, real pipeline
python -m step3_workflow.run_batch --fresh   # all 38 sub-claims, scored
python -m pytest -v                          # gate tests (python -m is required)
```

`--fresh` deletes `./chroma_db` before indexing. It is not cosmetic: the
index build inserts nodes unconditionally, so re-running against a
persisted collection duplicates the corpus and silently changes retrieval
results.

`--stubs` is worth keeping around — it's the only way to check the graph
after an edit without loading two models.

## Tooling

Parsing: Docling + HybridChunker · Vector store: ChromaDB · Retrieval:
LlamaIndex `QueryFusionRetriever` (RRF) + BM25 · Reranker:
`bge-reranker-v2-m3` · Checker: Ollama, JSON-schema-constrained decoding
(migrating to HF transformers + `outlines` before Step 6, which needs
hidden states) · Orchestration: LlamaIndex Workflows · Results: SQLite
(planned) · UI: Streamlit (planned). Full list in `IDEA.md` §9.
