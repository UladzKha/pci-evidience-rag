"""Step 3 run driver — real corpus, real retrieval, real checker.

Default mode is a REAL run: ingests data/corpus/, builds the hybrid
retrieval stack (Ollama bge-m3 → Chroma, BM25, bge-reranker-v2-m3), and
runs one SAQ A question through the graph with the Ollama-backed
Compliance Checker. Requires the PC: Ollama on localhost:11434 and both
GPUs.

`--stubs` keeps the old graph-shape smoke test, which needs none of that.
Do not delete it — it is the only way to check the graph after an edit
without loading two models.

Still stubbed even in a real run: the decomposer (stubs.decompose_question)
and the confidence signals (Step 4). So the sub-claims are placeholder text
and the verdicts answer placeholder claims. What a real run does prove:
ingestion → retrieval → checker → gates → aggregate holds together on real
documents, and it produces the first Step 3 numbers for the checker itself.

Run with:
    python -m step3_workflow.run_demo --fresh
    python -m step3_workflow.run_demo --stubs
"""

from __future__ import annotations

import argparse
import asyncio
import shutil
from pathlib import Path

from step3_workflow import stubs
from step3_workflow.config import AS_OF_DATE
from step3_workflow.events import SAQAQuestionStart
from step3_workflow.workflow import PCIEvidenceWorkflow

CORPUS_DIR = Path("data/corpus")
CHROMA_DIR = "./chroma_db"

DEFAULT_QUESTION_ID = "SAQA-01"
DEFAULT_QUESTION_TEXT = (
    "Is a formal security policy documented and approved?"
)


def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--stubs",
        action="store_true",
        help="graph-shape smoke test only: no corpus, no Ollama, no GPU",
    )
    p.add_argument(
        "--fresh",
        action="store_true",
        help=(
            "delete ./chroma_db before indexing. build_retrieval_stack() "
            "inserts nodes unconditionally, so re-running against a "
            "persisted collection duplicates every chunk and quietly "
            "changes retrieval results"
        ),
    )
    p.add_argument("--question-id", default=DEFAULT_QUESTION_ID)
    p.add_argument(
        "--question-text",
        default=DEFAULT_QUESTION_TEXT,
        help="paste the real SAQ A wording from labels/ground_truth_template.csv",
    )
    p.add_argument("--business-unit", default="ecommerce")
    p.add_argument("--timeout", type=int, default=900)
    return p.parse_args()


async def run_stubs(args: argparse.Namespace) -> None:
    """Graph shape only. Gates 1-4 are real; every component is a stub, so
    the verdicts mean nothing. stubs.FAKE_CHUNK_META carries dates chosen
    relative to config.AS_OF_DATE so gate 3 fires on some sub-claims and
    not others — if it fired on all of them this would stop distinguishing
    states."""
    wf = PCIEvidenceWorkflow(timeout=30, verbose=True)
    wf.chunk_meta = stubs.FAKE_CHUNK_META
    wf.as_of_date = AS_OF_DATE
    result = await wf.run(
        start_event=SAQAQuestionStart(
            question_id=args.question_id,
            question_text=args.question_text,
            business_unit=args.business_unit,
        )
    )
    _report(result, checker=None)


async def run_real(args: argparse.Namespace) -> None:
    # Imported here, not at module top: these pull in torch, chromadb and
    # the sentence-transformers stack, and --stubs must stay runnable on a
    # machine where none of that is installed.
    from step3_workflow.checker import ComplianceChecker, build_chunk_text
    from step3_workflow.ingestion import load_corpus_nodes
    from step3_workflow.retrieval import build_chunk_metadata, build_retrieval_stack

    if args.fresh and Path(CHROMA_DIR).exists():
        print(f"[setup] removing {CHROMA_DIR}")
        shutil.rmtree(CHROMA_DIR)

    print(f"[setup] ingesting {CORPUS_DIR}")
    nodes = load_corpus_nodes(CORPUS_DIR)
    print(f"[setup] {len(nodes)} nodes")

    # All three built from the same node list. This is what keeps the
    # retriever, the gates and the checker from disagreeing about what is
    # indexed — see build_chunk_metadata()'s docstring.
    stack = build_retrieval_stack(nodes, chroma_persist_dir=CHROMA_DIR)
    chunk_meta = build_chunk_metadata(nodes)
    chunk_text = build_chunk_text(nodes)
    print(f"[setup] retrieval stack ready, {len(chunk_meta)} chunks indexed")

    checker = ComplianceChecker(chunk_text=chunk_text, chunk_meta=chunk_meta)

    wf = PCIEvidenceWorkflow(timeout=args.timeout, verbose=True)
    wf.retrieval_stack = stack
    wf.chunk_meta = chunk_meta
    wf.checker = checker
    wf.as_of_date = AS_OF_DATE

    result = await wf.run(
        start_event=SAQAQuestionStart(
            question_id=args.question_id,
            question_text=args.question_text,
            business_unit=args.business_unit,
        )
    )
    _report(result, checker=checker)


def _report(result, checker) -> None:
    print("\n=== RESULT ===")
    print(f"question:      {result.question_id}")
    print(f"traffic light: {result.traffic_light} — {result.traffic_light_reason}")
    for r in sorted(result.sub_claim_results, key=lambda r: r.sub_claim.sub_claim_id):
        # Only when a gate changed it — printing "(checker said MET)" on
        # every ungated line would be noise.
        origin = f" (checker said {r.raw_verdict})" if r.raw_verdict != r.verdict else ""
        print(f"\n  {r.sub_claim.sub_claim_id}: {r.verdict}{origin}")
        print(f"    claim:    {r.sub_claim.text}")
        print(f"    cited:    {r.cited_chunk_ids or '(none)'}")
        print(f"    coverage: {r.coverage}")
        if r.gate_failures:
            for f in r.gate_failures:
                print(f"    GATE:     {f}")
    if checker is not None and checker.parse_failures:
        print(
            f"\n[warn] checker parse/transport failures on "
            f"{len(checker.parse_failures)} sub-claim(s): "
            f"{checker.parse_failures} — these are NEEDS_HUMAN for a "
            f"mechanical reason, not a judged one"
        )


def main() -> None:
    args = _parse_args()
    asyncio.run(run_stubs(args) if args.stubs else run_real(args))


if __name__ == "__main__":
    main()
