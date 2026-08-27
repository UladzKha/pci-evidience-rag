"""Step 3 batch run — all labelled sub-claims through the real graph.

Reads labels/ground_truth_template.csv and runs every question through the
workflow using ITS OWN sub-claims, not the decomposer's.

WHY THE DECOMPOSER IS BYPASSED, NOT JUST STUBBED
------------------------------------------------
The 38 labels are attached to Ulad's hand-authored decomposition. Feeding
an LLM decomposer here would measure decomposer+retriever+checker against
labels that assume a different split, and the resulting number would not
be interpretable — a mismatch could come from any of the three. Bypassing
the decomposer isolates retrieval+checker+gates, which is what Step 3 is.

The decomposer gets measured separately and later, on its own question:
does its split agree with the hand-authored one.

WHAT THIS PRODUCES
------------------
The Step 3 counterpart to thin_path_findings.md's 26/38 and 2/38:
exact-match rate, a verdict confusion matrix, false-green count, citation
precision, and gate firing counts — plus a per-sub-claim CSV for the
failure analysis §11 asks for.

False-green is counted at SUB-CLAIM level (predicted MET, label not MET),
matching the thin path's 2/38 so the two numbers are comparable. The
question-level count (§7's actual definition: light GREEN, some sub-claim
wrong) is reported alongside but is currently distorted by the known
branch-order defect in aggregate().

Run with:
    python -m step3_workflow.run_batch --fresh
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from step3_workflow.config import AS_OF_DATE
from step3_workflow.events import SAQAQuestionStart, SubClaim
from step3_workflow.workflow import PCIEvidenceWorkflow

CORPUS_DIR = Path("data/corpus")
LABELS_CSV = Path("labels/ground_truth_template.csv")
CHROMA_DIR = "./chroma_db"
RUNS_DIR = Path("runs")

VERDICTS = ["MET", "NOT_MET", "NOT_APPLICABLE", "NEEDS_HUMAN"]


def _doc_id(chunk_id: str) -> str:
    """chunk_id -> doc_id. Labels cite documents (SEC-POL-001); the pipeline
    cites chunks (SEC-POL-001::000). Compare at document granularity — the
    labels were never written at chunk granularity, and on this corpus one
    chunk is one document anyway (see handoff, chunking section)."""
    return chunk_id.split("::", 1)[0]


def load_labels(path: Path) -> tuple[dict[str, list[SubClaim]], dict[str, dict]]:
    """Returns (sub_claims by question_id, label row by sub_claim_id).

    Question text is not in the CSV, so the sub-claim text is what reaches
    retrieval — which is correct: retrieval and the checker work per
    sub-claim, and the composite question is only a grouping key here.
    """
    by_question: dict[str, list[SubClaim]] = defaultdict(list)
    labels: dict[str, dict] = {}
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sc_id = row["sub_claim_id"].strip()
            by_question[row["question_id"].strip()].append(
                SubClaim(sub_claim_id=sc_id, text=row["sub_claim_text"].strip())
            )
            labels[sc_id] = row
    return dict(by_question), labels


def label_sources(row: dict) -> set[str]:
    raw = (row.get("reviewer_source_doc_ids") or "").strip()
    return {d.strip() for d in raw.split(";") if d.strip()} if raw else set()


async def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--fresh", action="store_true", help="delete ./chroma_db first")
    p.add_argument("--limit", type=int, default=0, help="first N questions only")
    p.add_argument("--timeout", type=int, default=900, help="per question")
    args = p.parse_args()

    from step3_workflow.checker import ComplianceChecker, build_chunk_text
    from step3_workflow.ingestion import load_corpus_nodes
    from step3_workflow.retrieval import build_chunk_metadata, build_retrieval_stack

    if args.fresh and Path(CHROMA_DIR).exists():
        print(f"[setup] removing {CHROMA_DIR}")
        shutil.rmtree(CHROMA_DIR)

    by_question, labels = load_labels(LABELS_CSV)
    question_ids = sorted(by_question)
    if args.limit:
        question_ids = question_ids[: args.limit]
    n_sub = sum(len(by_question[q]) for q in question_ids)
    print(f"[setup] {len(question_ids)} questions, {n_sub} sub-claims")

    nodes = load_corpus_nodes(CORPUS_DIR)
    stack = build_retrieval_stack(nodes, chroma_persist_dir=CHROMA_DIR)
    chunk_meta = build_chunk_metadata(nodes)
    checker = ComplianceChecker(
        chunk_text=build_chunk_text(nodes), chunk_meta=chunk_meta
    )
    print(f"[setup] {len(chunk_meta)} chunks indexed")

    # One workflow instance, one stack, one checker for the whole batch.
    # Each wf.run() gets its own Context, so questions cannot see each
    # other's state — which is also why cross-question context loss (the
    # NOT_APPLICABLE cluster) is structural and will show up here again.
    wf = PCIEvidenceWorkflow(timeout=args.timeout, verbose=False)
    wf.retrieval_stack = stack
    wf.chunk_meta = chunk_meta
    wf.checker = checker
    wf.as_of_date = AS_OF_DATE
    wf.sub_claims_override = by_question

    rows: list[dict] = []
    lights: dict[str, str] = {}
    for i, qid in enumerate(question_ids, start=1):
        print(f"[{i}/{len(question_ids)}] {qid} ... ", end="", flush=True)
        result = await wf.run(
            start_event=SAQAQuestionStart(
                question_id=qid,
                question_text=qid,  # not used: sub-claims come from the CSV
                business_unit="ecommerce",
            )
        )
        lights[qid] = result.traffic_light
        print(result.traffic_light)
        for r in result.sub_claim_results:
            row = labels[r.sub_claim.sub_claim_id]
            expected = row["reviewer_verdict"].strip()
            cited_docs = {_doc_id(c) for c in r.cited_chunk_ids}
            expected_docs = label_sources(row)
            rows.append(
                {
                    "question_id": qid,
                    "sub_claim_id": r.sub_claim.sub_claim_id,
                    "expected_verdict": expected,
                    # What the checker said before the gates ran, next to
                    # what came out after. Without both, a NEEDS_HUMAN row
                    # is unreadable: it could be the checker's judgement or
                    # a gate downgrade, and Step 4 has to calibrate against
                    # that override (§5).
                    "raw_verdict": r.raw_verdict,
                    "predicted_verdict": r.verdict,
                    "downgraded": r.raw_verdict != r.verdict,
                    "match": expected == r.verdict,
                    "expected_docs": ";".join(sorted(expected_docs)),
                    "cited_docs": ";".join(sorted(cited_docs)),
                    "gate_failures": " | ".join(r.gate_failures),
                    "traffic_light": result.traffic_light,
                }
            )

    _summarise(rows, lights, checker)
    _write_csv(rows)


def _summarise(rows: list[dict], lights: dict[str, str], checker) -> None:
    n = len(rows)
    matches = sum(r["match"] for r in rows)
    print(f"\n=== STEP 3 — {n} sub-claims ===")
    print(f"exact match:    {matches}/{n} ({matches / n:.0%})")

    false_green = [
        r for r in rows
        if r["predicted_verdict"] == "MET" and r["expected_verdict"] != "MET"
    ]
    print(f"false-green:    {len(false_green)}/{n}  (sub-claim level)")
    for r in false_green:
        print(f"                {r['sub_claim_id']}: "
              f"expected {r['expected_verdict']}, cited {r['cited_docs'] or '-'}")

    print("\nconfusion (rows = label, cols = predicted):")
    cm: Counter = Counter((r["expected_verdict"], r["predicted_verdict"]) for r in rows)
    header = "".join(f"{v[:12]:>14}" for v in VERDICTS)
    print(f"{'':>16}{header}")
    for exp in VERDICTS:
        cells = "".join(f"{cm[(exp, pred)]:>14}" for pred in VERDICTS)
        total = sum(cm[(exp, pred)] for pred in VERDICTS)
        print(f"{exp:>16}{cells}   (n={total})")

    downgraded = [r for r in rows if r["downgraded"]]
    print(f"\ngate downgrades: {len(downgraded)}/{n} sub-claims")
    transitions: Counter = Counter(
        (r["raw_verdict"], r["predicted_verdict"]) for r in downgraded
    )
    for (raw, pred), count in transitions.most_common():
        print(f"  {raw} -> {pred}: {count}")
    raw_needs_human = sum(1 for r in rows if r["raw_verdict"] == "NEEDS_HUMAN")
    print(f"  NEEDS_HUMAN from the checker: {raw_needs_human}")

    # §11 #4. Only over sub-claims the labels give sources for; a label with
    # no sources (the NOT_MET cases) has nothing to be precise about.
    scored = [r for r in rows if r["expected_docs"] and r["cited_docs"]]
    if scored:
        hits = sum(
            len(set(r["cited_docs"].split(";")) & set(r["expected_docs"].split(";")))
            / len(set(r["cited_docs"].split(";")))
            for r in scored
        )
        print(f"\ncitation precision: {hits / len(scored):.0%} over {len(scored)} sub-claims")

    gated = [r for r in rows if r["gate_failures"]]
    print(f"\ngates fired on {len(gated)}/{n} sub-claims")
    gate_names: Counter = Counter(
        f.split(":", 1)[0] for r in gated for f in r["gate_failures"].split(" | ")
    )
    for name, count in gate_names.most_common():
        print(f"  {name}: {count}")

    print(f"\ntraffic lights: {dict(Counter(lights.values()))}")
    q_false_green = sorted(
        {r["question_id"] for r in rows if r["traffic_light"] == "GREEN" and not r["match"]}
    )
    print(f"question-level false-green: {len(q_false_green)} {q_false_green}")

    if checker.parse_failures:
        print(f"\n[warn] {len(checker.parse_failures)} parse/transport failures: "
              f"{checker.parse_failures} — NEEDS_HUMAN for a mechanical reason")


def _write_csv(rows: list[dict]) -> None:
    RUNS_DIR.mkdir(exist_ok=True)
    out = RUNS_DIR / f"step3_{datetime.now():%Y%m%d_%H%M%S}.csv"
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nper-sub-claim results: {out}")


if __name__ == "__main__":
    asyncio.run(main())
