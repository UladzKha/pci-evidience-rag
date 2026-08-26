"""STUB implementations of the swappable pipeline components.

These are NOT the real Decomposer / Retriever / Compliance Checker /
Confidence Estimator. They exist only so the LlamaIndex Workflow graph
(workflow.py) can be exercised end-to-end without the local GPU/Ollama
stack, which this sandbox has no access to.

Replace, roughly in this order, per the Step 3 handoff:
  - decompose_question()         → real decomposer (LLM call, structured output)
  - retrieve_for_subclaim()      → ChromaDB + BM25 + QueryFusionRetriever
                                    (RRF) + SentenceTransformerRerank
                                    (bge-reranker-v2-m3)
  - check_subclaim()             → HF transformers checker, outlines-
                                    constrained JSON, temperature 0
  - compute_confidence_signals() → HHEM-2.1-open NLI + linear probe (Step 4)
  - FAKE_CHUNK_META               → retrieval.build_chunk_metadata(nodes)
                                    over the ingested corpus

verify_gates() in verifier.py is NOT a stub and never becomes one:
gates 1-4 are hand-written and hand-reviewed per IDEA.md §12. See that
file's docstring.
"""

from __future__ import annotations

import random

from step3_workflow.events import SubClaim, Verdict

_FAKE_CHUNK_POOL = [f"CHUNK-{i:03d}" for i in range(1, 21)]

# STUB stand-in for retrieval.build_chunk_metadata() over a real corpus:
# metadata for every chunk in _FAKE_CHUNK_POOL, in the shape
# ingestion.chunk_document() produces. Values are invented; the shape and
# the key set are not — they match the front-matter schema so verify_gates()
# can be exercised locally (run_demo.py) before there is a real index.
#
# Deliberately not uniform: a quarter of the pool is dated 2019 (outside any
# plausible date window, gate §4.2 #3) and every fifth chunk is `stale`, so
# the gates have something to actually fire on. Chunk IDs here look like
# CHUNK-001, NOT the real ACCESS-POL-009::000 form — this pool only pairs
# with stubs.retrieve_for_subclaim(), never with the real retriever.
FAKE_CHUNK_META: dict[str, dict] = {
    c: {
        "chunk_id": c,
        "doc_id": f"FAKE-DOC-{i:03d}",
        "business_unit": "ecommerce",
        "doc_type": "policy",
        "document_date": "2026-03-01" if i % 4 else "2019-01-01",
        "status": "approved" if i % 5 else "stale",
        "title": f"Fake Policy {i}",
        "section_path": "Fake Policy > Section",
    }
    for i, c in enumerate(_FAKE_CHUNK_POOL, start=1)
}


def decompose_question(question_id: str, question_text: str) -> list[SubClaim]:
    """STUB. Real version: LLM call, structured output, ~3-4 sub-claims/question."""
    return [
        SubClaim(
            sub_claim_id=f"{question_id}-sc{i}",
            text=f"[stub] sub-claim {i} of: {question_text}",
        )
        for i in range(1, 4)
    ]


def retrieve_for_subclaim(
    sub_claim: SubClaim, business_unit: str
) -> tuple[list[str], dict[str, float]]:
    """STUB. Real version: hybrid dense+sparse retrieval, RRF-fused, reranked."""
    picked = random.sample(_FAKE_CHUNK_POOL, k=2)
    scores = {c: round(random.uniform(0.5, 0.95), 3) for c in picked}
    return picked, scores


def check_subclaim(
    sub_claim: SubClaim, retrieved_chunk_ids: list[str]
) -> tuple[Verdict, list[str]]:
    """STUB. Real version: HF transformers checker, outlines grammar, temp=0.

    Returns chunk IDs only, never quoted text — the application substitutes
    text from the index (§4.2: fabricated citations structurally impossible).
    """
    if not retrieved_chunk_ids:
        return "NOT_MET", []
    verdict = random.choice(["MET", "NOT_MET", "NEEDS_HUMAN"])
    cited = retrieved_chunk_ids[:1] if verdict == "MET" else retrieved_chunk_ids
    return verdict, cited


def compute_confidence_signals(
    entailment_needed: bool = True,
) -> tuple[float | None, float | None]:
    """STUB. Real version: HHEM-2.1-open NLI + linear probe (Step 4, §5-6)."""
    return None, None  # (entailment_score, probe_score) — not wired in yet
