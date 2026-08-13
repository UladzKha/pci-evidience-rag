"""
Builds data/ablation_manifest.json — the doc-removal pairs used to generate
GROUNDED / UNGROUNDED probe training labels for free (IDEA.md §6).

This is a structural derivation from manifest.json's `intended_questions`
field (which docs the corpus author *placed* in the corpus to support which
sub-claim) -- it is not a verdict and is not ground truth about whether the
system's *answer* is correct. It only says: "run condition A with these docs
present, condition B with them removed, and expect the probe to learn to
tell the difference." The actual verdict/label used for MET vs NOT_MET
evaluation still comes solely from labels/ground_truth_template.csv.

Sub-claims with zero intended supporting docs are skipped: there is nothing
to ablate, and they are exactly the corpus's deliberate no-evidence items
(they already exercise the UNGROUNDED path in every run, full stop).
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_PATH = ROOT / "questions.json"
MANIFEST_PATH = ROOT / "manifest.json"
OUT_PATH = ROOT / "ablation_manifest.json"


def main() -> None:
    questions = json.loads(QUESTIONS_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))

    subclaim_to_docs: dict[str, list[str]] = defaultdict(list)
    for entry in manifest:
        for sc_id in entry["intended_questions"]:
            subclaim_to_docs[sc_id].append(entry["doc_id"])

    pairs = []
    skipped_no_evidence = []
    for question in questions:
        for sc in question["sub_claims"]:
            docs = subclaim_to_docs.get(sc["id"], [])
            if not docs:
                skipped_no_evidence.append(sc["id"])
                continue
            pairs.append({
                "sub_claim_id": sc["id"],
                "question_id": question["id"],
                "grounded_condition": {"exclude_doc_ids": []},
                "ungrounded_condition": {"exclude_doc_ids": docs},
                "label_grounded": "GROUNDED",
                "label_ungrounded": "UNGROUNDED",
            })

    OUT_PATH.write_text(json.dumps({
        "pairs": pairs,
        "no_evidence_subclaims_excluded_from_ablation": skipped_no_evidence,
    }, indent=2), encoding="utf-8")

    print(f"Wrote {len(pairs)} ablation pairs ({len(pairs) * 2} probe training samples before "
          f"group-aware CV split) to {OUT_PATH}")
    print(f"{len(skipped_no_evidence)} sub-claims have no supporting docs to ablate "
          f"(intentional no-evidence items): {skipped_no_evidence}")


if __name__ == "__main__":
    main()
