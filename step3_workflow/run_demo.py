"""Smoke test for the Step 3 workflow skeleton.

Exercises the graph shape (fan-out over sub-claims at ingest_and_decompose,
fan-in at aggregate) end-to-end using the STUB components in stubs.py.

Expected behaviour: the graph runs decompose → retrieve → check →
verify → estimate_confidence for all sub-claims in parallel, fans in
at aggregate, and returns a QuestionResult with a traffic light.
Gates 1-4 are real; everything else is a stub, so the verdicts mean
nothing — this proves the graph shape, not the answers.

stubs.FAKE_CHUNK_META carries dates chosen relative to
config.AS_OF_DATE so that gate 3 fires on some sub-claims and not
others. If it fired on all of them the smoke test would stop
distinguishing states.

Run with:
    cd pci-evidence-rag && python -m step3_workflow.run_demo
"""

from __future__ import annotations

import asyncio

from step3_workflow import stubs
from step3_workflow.config import AS_OF_DATE
from step3_workflow.events import SAQAQuestionStart
from step3_workflow.workflow import PCIEvidenceWorkflow

async def main() -> None:
    wf = PCIEvidenceWorkflow(timeout=30, verbose=True)
    # No retrieval_stack (no corpus/Ollama/reranker here), so the graph runs
    # on stubs.retrieve_for_subclaim() and its CHUNK-0xx pool. verify() needs
    # matching chunk metadata or it refuses to run — hand it the stub pool's.
    # Real runs use retrieval.build_chunk_metadata(nodes) instead.
    wf.chunk_meta = stubs.FAKE_CHUNK_META
    wf.as_of_date = AS_OF_DATE
    result = await wf.run(
        start_event=SAQAQuestionStart(
            question_id="SAQA-01",
            question_text="Is a formal security policy documented and approved?",
            business_unit="ecommerce",
        )
    )
    print("\n=== RESULT ===")
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
