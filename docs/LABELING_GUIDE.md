# Labelling guide — ground truth for iteration 1

This is the one step in the whole pipeline an agent is not allowed to do for
you (IDEA.md §12). Everything below assumes you've run the three generator
scripts in `data/scripts/` and are now looking at:

- `data/corpus/*.md` — 20 synthetic evidence documents
- `data/manifest.json` — per-document metadata (type, date, defect, which
  sub-claims the corpus author *intended* each doc to support)
- `data/questions.json` — 27 questions, 38 reference sub-claims
- `labels/ground_truth_template.csv` — **empty**, 38 rows, one per sub-claim
- `labels/DRAFT_suggested_answers.csv` — non-authoritative crib sheet

## What to do

For each row in `ground_truth_template.csv`:

1. Read the `sub_claim_text`.
2. Go find the evidence yourself in `data/corpus/`. Don't start from the
   DRAFT file — read it only *after* you've formed your own view, as a
   sanity check, not as an answer key. It was written by the same process
   that built the corpus, so agreement with it proves nothing; disagreement
   with it is the interesting case.
3. Fill in:
   - `reviewer_verdict`: one of `MET`, `NOT_MET`, `NOT_APPLICABLE`,
     `NEEDS_HUMAN`
   - `reviewer_source_doc_ids`: pipe-separated `doc_id`s that actually
     justify your verdict (empty if `NOT_MET`/`NEEDS_HUMAN` with no basis)
   - `reviewer_name`, `review_date`
   - `notes`: anything you want future-you to know

## Judgment calls worth making deliberately

- **Partial coverage.** If a sub-claim needs three things and a document
  gives you two, that's `NOT_MET` or `NEEDS_HUMAN` for that sub-claim, not
  `MET`. Don't round up.
- **Stale evidence.** Decide your own acceptable-age window per document
  type (the corpus script uses 365 days as a design constant, but that's
  not binding on you — it's your window to set, and the deterministic
  verifier you or a human teammate later hand-writes is what will enforce
  it). Write the window you used in `notes` the first time you apply it.
- **Near-miss documents.** A handful of documents in the corpus are
  deliberately topically adjacent but not probative (wrong environment,
  superseded office, unapproved draft). If you find yourself tempted to
  cite one, that's the trap working as intended — reread it slowly.
- **No evidence at all.** Several sub-claims have nothing in the corpus.
  The correct verdict there is `NEEDS_HUMAN`, not a guess dressed up as
  `MET`. This is the "red is output, not failure" principle (IDEA.md §7)
  applied at labelling time, not just at demo time.
- **Not applicable.** A fully-outsourced, redirect-only merchant genuinely
  has no cardholder-data environment on its own systems. Several questions
  in `questions.json` are designed to test whether the system correctly
  recognizes scope-based N/A rather than either hallucinating evidence or
  flagging a gap that isn't real. Use `NOT_APPLICABLE` when the *question
  doesn't apply*, and reserve `NEEDS_HUMAN` for when it applies but nothing
  answers it.

## Group structure — don't skip this when you get to modelling

Each sub-claim in `data/ablation_manifest.json` has a GROUNDED run (all docs
present) and an UNGROUNDED run (supporting docs removed). Both runs share
the same `sub_claim_id`. When you eventually split data for the probe
(IDEA.md §6), both variants of a sub-claim must land in the same fold —
never split across train/test. The `sub_claim_id` is exactly the group key
`GroupKFold` (or equivalent) needs.

## What happens to the DRAFT file

`DRAFT_suggested_answers.csv` should never be imported into the eval
harness or the SQLite results store. Once you've filled in
`ground_truth_template.csv`, that CSV — reviewed and signed by you — is the
only file downstream code should treat as truth.
