# PCI Evidence RAG

Local multi-agent system that drafts SAQ A answers from evidence documents
and tells the reviewer which answers can be trusted. Full design brief:
`IDEA.md` (project root, read before touching anything here) — it is the
source of truth for every decision below; this README just tracks status.

## Build order status (IDEA.md §10)

- [x] **1. Data.** Synthetic corpus + questionnaire + ablation manifest.
      Ground-truth labels are a template, awaiting human sign-off.
- [ ] **2. Thin path.** One question, retrieve → answer → compare to label.
- [ ] **3. Workflow.** Full step graph (LlamaIndex Workflows), Langfuse wired
      in from the first run.
- [ ] **4. Confidence.** NLI, then probe. Traffic light as rule cascade.
- [ ] **5. UI.** Streamlit, both screens.
- [ ] **6. Measure.** Threshold sweep, risk/effort curve, failure analysis.

## What's here after step 1

```
data/
  scripts/
    generate_corpus.py            # writes data/corpus/*.md + data/manifest.json
    generate_questions.py         # writes data/questions.json
    generate_labels.py            # writes labels/*.csv
    generate_ablation_manifest.py # writes data/ablation_manifest.json
  corpus/            20 synthetic evidence docs (policies, tickets, scan
                      reports, an AOC, a pentest summary, ...)
  manifest.json       per-doc metadata: type, business_unit, effective_date,
                       section_path, defect, intended supporting sub-claims
  questions.json       27 questions / 38 reference sub-claims
  ablation_manifest.json  doc-removal pairs for probe label generation (§6)

labels/
  ground_truth_template.csv   EMPTY — a human fills this in (see
                               docs/LABELING_GUIDE.md). This, once filled
                               and signed, is the only ground truth.
  DRAFT_suggested_answers.csv NON-authoritative crib sheet, never consumed
                               by the pipeline or eval harness.

src/
  verification/verifier.py   Contract only (types + signatures) for the
                              deterministic gate layer. Logic intentionally
                              NOT implemented — hand-written by a human,
                              per IDEA.md §12.
  ingestion/ retrieval/ agents/ workflow/ ui/ common/   empty, step 3+.

docs/
  LABELING_GUIDE.md   how to fill in ground truth, including the judgment
                       calls the corpus was designed to force.
```

## Corpus design summary

20 documents for one business unit (`ecommerce`), fully outsourced
redirect/iframe payment page. Deliberate defects, per IDEA.md §2:

| Defect | Count | Example |
|---|---|---|
| `stale` | 1 doc | `SCAN-2025-Q3-011` — only ASV scan on file, >12mo old |
| `partial` | 2 docs | `ACCESS-POL-009` (no access-review evidence), `DEVICE-INV-2026` (mobile gap) |
| `near_miss` | 5 docs | wrong environment, superseded office, unapproved draft, etc. |
| no evidence at all | 6 questions (`SAQA-13`, `14`, `25`, `26`, `27`, plus most of the N/A cluster) | zero corpus docs intentionally |
| `not_applicable` (by design) | 8 questions | scope-based N/A for a merchant with no on-prem CDE |

Run the four scripts in order (`generate_corpus.py` →
`generate_questions.py` → `generate_labels.py` →
`generate_ablation_manifest.py`) to regenerate everything from scratch —
they're deterministic and idempotent.

## Not yet done (needs you, not an agent — IDEA.md §12)

1. **Fill in `labels/ground_truth_template.csv`.** See
   `docs/LABELING_GUIDE.md`. Nothing downstream (thresholds, probe training,
   evaluation numbers) means anything until this exists.
2. **Implement `src/verification/verifier.py`.** The contract is pinned;
   the gate logic is the safety mechanism the whole project rests on and
   must be hand-written and hand-reviewed.

## Next step (build order step 2)

Once at least a handful of `ground_truth_template.csv` rows are filled in:
thinnest possible path — one question, naive retrieve → naive answer →
compare to your label, by the dumbest method that produces a number. No
Workflow graph, no reranker, no probe yet. That comes after there's a first
measured baseline to improve on.
