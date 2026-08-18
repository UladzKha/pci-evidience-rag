# pci-evidence-rag

A local, multi-agent RAG system that drafts answers to a PCI DSS SAQ A
questionnaire from a corpus of evidence documents — and tells the human
reviewer which of its answers can be trusted.

> **Not an attestation tool.** This system drafts and flags; a human
> compliance owner still signs. See `IDEA.md` §1 for the full framing.

## Status

Step 3 of 6 (workflow graph), in progress. See `HANDOFF.md` for the
detailed current state, open tech debt, and the immediate next task.

| Step                                           | Status                                                                          |
| ---------------------------------------------- | ------------------------------------------------------------------------------- |
| 1. Data (synthetic corpus + ground truth)      | done                                                                            |
| 2. Thin path (first measured number)           | done                                                                            |
| 3. Workflow (LlamaIndex Workflows graph)       | in progress — graph/ingestion/retrieval wired, `verify_gates()` not yet written |
| 4. Confidence (NLI, probe, traffic light)      | blocked on 3                                                                    |
| 5. UI (Streamlit)                              | blocked on 4                                                                    |
| 6. Measure (threshold sweep, failure analysis) | blocked on 5                                                                    |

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
IDEA.md                     — full spec, read this first
HANDOFF.md                  — current state, in detail, for picking up work
corpus/                     — 20 synthetic evidence documents (YAML front-matter)
ground_truth_template.csv   — 38 hand-labelled sub-claim verdicts
thin_path_saqa01.py         — Step 2: first measured number (retrieve → check → compare)
thin_path_findings.md       — Step 2 findings log
step3_workflow/             — Step 3: LlamaIndex Workflow graph
├── events.py                 typed events for the pipeline
├── workflow.py                the graph itself (fan-out/fan-in per sub-claim)
├── ingestion.py                Docling + HybridChunker, front-matter validation
├── retrieval.py                 hybrid BM25 + dense + RRF fusion + rerank
├── verifier.py                   deterministic gates — hand-authored only, see below
├── stubs.py                       mock components for smoke-testing the graph
├── migrate_corpus.py               one-off: added front-matter to the real corpus
└── run_demo.py                     smoke test entry point
```

## Core design principle

> The pipeline is a deterministic state machine. LLMs are called _inside_
> steps. They never decide the route.

Concretely: the orchestrator is code, not an LLM router. Any LLM output
that fails a deterministic gate is downgraded, never retried into
acceptance. Every claim shown to a reviewer traces back to a chunk ID that
exists in the index — chunk IDs come from the model, text comes from the
index, never the reverse.

## Boundaries (non-negotiable, see IDEA.md §12)

Two things in this repo are **hand-authored by Ulad only**, never by a
coding agent:

- **The deterministic verification layer** (`step3_workflow/verifier.py::verify_gates()`).
  This is the safety mechanism the whole project is defended on.
  Currently an unimplemented interface by design — see the module
  docstring for the five gates it needs to enforce.
- **Ground-truth verdict labels** (`ground_truth_template.csv`). Already
  hand-labelled (Step 1). Model-generated labels would make every
  downstream metric meaningless.

No real company data ever goes in this repository — synthetic corpus only
("Fictitious Goods Inc.").

## Quickstart

No project-level venv exists yet (tracked as tech debt in `HANDOFF.md`).
Once one is set up:

```bash
pip install -r requirements.txt
python3 -m step3_workflow.run_demo
```

Expected result: the workflow graph runs decompose → retrieve → check for
a sample question's sub-claims in parallel, then stops at the `verify`
step with a `NotImplementedError` pointing at `verify_gates()` — that's
the intended handoff boundary, not a bug.

Retrieval and the checker LLM call out to Ollama; embeddings/reranking
need models pulled locally. See `HANDOFF.md` for current host/GPU
specifics.

## Tooling

Parsing: Docling + HybridChunker · Vector store: ChromaDB · Retrieval:
LlamaIndex `QueryFusionRetriever` (RRF) + BM25 · Reranker:
`bge-reranker-v2-m3` · Orchestration: LlamaIndex Workflows · Results:
SQLite (planned) · UI: Streamlit (planned). Full list in `IDEA.md` §9.
