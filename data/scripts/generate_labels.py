"""
Builds two CSVs from questions.json + manifest.json:

1. labels/ground_truth_template.csv
   Empty verdict/source columns, one row per sub-claim. THIS is the file a
   human reviewer fills in and signs. Until filled in, nothing in this repo
   should be treated as ground truth (IDEA.md §12: agents must not author
   ground-truth labels).

2. labels/DRAFT_suggested_answers.csv
   The corpus author's (this script's) own design intent, restated per
   sub-claim purely as a labelling AID -- e.g. "I built ACCESS-POL-009 to be
   partial evidence for periodic-access-review, expect NOT_MET/NEEDS_HUMAN
   here." This file is NOT ground truth, must never be consumed by the
   pipeline or the evaluation harness, and exists only to save the human
   reviewer time cross-referencing corpus design notes. Every row is
   labelled with a loud disclaimer in its own column.

Run after generate_corpus.py and generate_questions.py.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QUESTIONS_PATH = ROOT / "questions.json"
MANIFEST_PATH = ROOT / "manifest.json"
LABELS_DIR = ROOT.parent / "labels"

DESIGN_INTENT_TO_SUGGESTED_VERDICT = {
    "met_expected": "MET",
    "partial_expected": "NOT_MET",       # partial coverage of sub-claims -> at least one sub-claim fails
    "stale_expected": "NOT_MET",
    "not_applicable_expected": "NOT_APPLICABLE",
    "none_expected": "NEEDS_HUMAN",       # no evidence in corpus -> system should say "can't verify", not invent
}


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def build_subclaim_to_docs(manifest) -> dict[str, list[str]]:
    mapping: dict[str, list[str]] = defaultdict(list)
    for entry in manifest:
        for sub_claim_or_question_id in entry["intended_questions"]:
            mapping[sub_claim_or_question_id].append(entry["doc_id"])
    return mapping


def main() -> None:
    questions = load_json(QUESTIONS_PATH)
    manifest = load_json(MANIFEST_PATH)
    subclaim_to_docs = build_subclaim_to_docs(manifest)

    template_rows = []
    draft_rows = []

    for question in questions:
        for sc in question["sub_claims"]:
            sc_id = sc["id"]
            supporting_docs = subclaim_to_docs.get(sc_id, [])

            template_rows.append({
                "question_id": question["id"],
                "sub_claim_id": sc_id,
                "sub_claim_text": sc["text"],
                "reviewer_verdict": "",         # TODO(human): MET | NOT_MET | NOT_APPLICABLE | NEEDS_HUMAN
                "reviewer_source_doc_ids": "",  # TODO(human): pipe-separated doc_ids that actually justify it
                "reviewer_name": "",            # TODO(human)
                "review_date": "",              # TODO(human)
                "override_reason": "",          # TODO(human), only if overriding a system suggestion later
                "notes": "",                    # TODO(human)
            })

            draft_rows.append({
                "question_id": question["id"],
                "sub_claim_id": sc_id,
                "NOT_GROUND_TRUTH__corpus_author_design_intent": question["design_intent"],
                "NOT_GROUND_TRUTH__suggested_verdict": DESIGN_INTENT_TO_SUGGESTED_VERDICT[question["design_intent"]],
                "NOT_GROUND_TRUTH__docs_author_intended_as_support": "|".join(supporting_docs) or "(none)",
                "NOT_GROUND_TRUTH__disclaimer": (
                    "Draft only. Written by the same agent that built the synthetic corpus, "
                    "purely to save you cross-referencing design notes. Confirm or reject every "
                    "row yourself in ground_truth_template.csv before it counts as anything."
                ),
            })

    LABELS_DIR.mkdir(parents=True, exist_ok=True)

    with open(LABELS_DIR / "ground_truth_template.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(template_rows[0].keys()))
        writer.writeheader()
        writer.writerows(template_rows)

    with open(LABELS_DIR / "DRAFT_suggested_answers.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(draft_rows[0].keys()))
        writer.writeheader()
        writer.writerows(draft_rows)

    print(f"Wrote {len(template_rows)} rows to ground_truth_template.csv (empty, for human review)")
    print(f"Wrote {len(draft_rows)} rows to DRAFT_suggested_answers.csv (non-authoritative)")


if __name__ == "__main__":
    main()
