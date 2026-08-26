"""Deterministic verification layer — IDEA.md §4.2.

NOT AUTHORED BY THE CODING AGENT. Per IDEA.md §12 ("Boundaries for coding
agents"):

    "The deterministic verification layer (§4.2). This is the safety
    mechanism the whole project is defended on. It is hand-written and
    hand-reviewed."

Status: gates 1-4 implemented and covered by tests/test_verifier.py
(10 tests, run with `python -m pytest -v` from the repo root). A status
gate — see the open question at the bottom — is not written yet.

Gates (§4.2). ALL must pass or the sub-claim is downgraded to
NEEDS_HUMAN. Gates win over scores unconditionally — no averaging, no
partial credit:

  1. every cited chunk ID exists in the index
  2. every cited chunk was actually in this sub-claim's retrieval result set
  3. document date within the acceptable window
  4. MET is impossible with an empty source list

Gate 4 subsumes the original gate 5 ("every sub-claim has at least one
source"). The unconditional form would be wrong here: the labelling
policy reads "zero documents on the topic" as a confident NOT_MET, so an
empty citation list is correct for those, and requiring a source
regardless would push 10 of 38 correct NOT_MET labels into NEEDS_HUMAN.
Restated per verdict: MET needs a source, NOT_MET without sources
passes. Guarded by test_not_met_without_sources_passes.

Decisions behind the implementation — policy, not mechanics, and none of
it derivable from §4.2 alone:

  - Any gate that fires downgrades to NEEDS_HUMAN regardless of the raw
    verdict. A fabricated citation means the model lost the sub-claim as
    a whole, not that one reference is defective.
  - One entry in gate_failures = one gate that fired, not one per chunk.
    len(gate_failures) is the number of problems.
  - Duplicate reporting is deliberate: a fabricated chunk trips both
    gate 1 and gate 2. The gates are independent and each speaks to its
    own property.
  - Gate 1 does not react to an empty citation list. Whether sources are
    required at all is gate 4's job, which is the gate that looks at the
    verdict.
  - Date window: 365 days, flat, not keyed on doc_type. The doc types
    actually present are policies and vendor AOCs, both annual under the
    standard; quarterly artefacts (ASV scan reports) do not occur in a
    SAQ A corpus. Comparison is strict — a document dated exactly on the
    boundary is still valid, matching "at least once every 12 months".
    Guarded by test_document_on_edge_of_window_passes.

    as_of_date for real runs is 2026-08-16, defined in config.py. That
    is the date the ground truth was labelled — review_date in
    labels/ground_truth_template.csv, identical across all 38 rows — not
    a submission date and not today(). The corpus defects and the labels
    were both authored relative to that day, so any later reference point
    silently re-decides labels the reviewer already made: at 2026-11-01
    gate 3 fires on five labels instead of two, including SAQA-04's
    NOT_MET, and SAQA-23's near-miss (a change ticket that answers a
    related but different question) is closed by date before the checker
    ever sees it. Known fragility: SCAN-2025-Q3-011 (2025-08-20) sits
    four days inside the window, so SAQA-04 survives by a narrow margin.
    The AS_OF constant in tests/test_verifier.py is unrelated to this
    one and must not be synced to it — the dates in that file's META are
    positioned relative to it, and test_document_on_edge_of_window_passes
    would silently stop testing the boundary.

Open: NEEDS_HUMAN vs NOT_MET calibration (Step 2 findings,
thin_path_findings.md item 2). The labelling policy separates "zero
evidence" (NOT_MET) from "evidence exists but is stale, unapproved, or
of doubtful authority" (NEEDS_HUMAN); the checker LLM collapses the two.
`status` (approved | draft | stale) is available in chunk_meta and is
the structured hook for a gate that makes the distinction without asking
the model to infer it. MALWARE-POL-OLD is waiting as the regression
case: fresh date, status draft, so it exercises "gates do not average
and do not cancel each other out" once such a gate exists.
"""

from __future__ import annotations
from datetime import date, timedelta

from step3_workflow.events import SubClaimVerifyEvent, Verdict

MAX_DOCUMENT_AGE_DAYS = 365


def verify_gates(
    ev: SubClaimVerifyEvent, chunk_meta: dict[str, dict], *, as_of_date: date
) -> tuple[Verdict, list[str]]:
    """Apply the deterministic gates to one sub-claim's raw verdict.

    Args:
        ev: the checker's raw verdict + citations for this sub-claim.
        chunk_meta: metadata of every chunk in the index, keyed by chunk_id
            (doc_id, document_date, status, doc_type, business_unit,
            section_path, title — see ingestion.py's schema). Presence of a
            key means that chunk exists in the index, which is gate #1;
            `document_date` is what gate #3 reads; `status` is the hook for
            the calibration question in the module docstring. Built by
            retrieval.build_chunk_metadata() from the ingested nodes and
            assigned to the workflow before the run.

            `document_date` arrives as an ISO string, not a date object:
            Chroma only stores scalars in metadata, so the conversion
            happens here via date.fromisoformat rather than upstream. A
            missing or malformed `document_date` raises — that is an
            ingestion bug, not a gate outcome. Ingestion validates the
            front-matter strictly and fails earlier; a .get() with a
            fallback here would turn a data defect into a yellow verdict
            indistinguishable from real staleness.
        as_of_date: the date the assessment is made as of — not "today".
            No default, deliberately: date.today() would make the gate a
            function of the system clock and destroy reproducibility of
            the measured numbers (§3). It is a run-level parameter, stored
            alongside run_id (§8.1). MAX_DOCUMENT_AGE_DAYS is counted
            backwards from it.

    Returns:
        (final_verdict, gate_failures). Each entry in gate_failures is one
        gate that fired, formatted as "gate_name: chunk_id, chunk_id" —
        except met_with_no_sources, which carries no ids by definition.
        Empty list = no gate fired, raw verdict stands unchanged.

    Contract is pinned by tests/test_verifier.py; run with
    `python -m pytest -v` from the repo root.
    """

    gate_failures: list[str] = []

    
    missing = [cid for cid in ev.cited_chunk_ids if cid not in chunk_meta]
    if missing:
        gate_failures.append(f"cited_chunk_not_in_index: {', '.join(missing)}")

    not_retrieved = [cid for cid in ev.cited_chunk_ids if cid not in ev.retrieved_chunk_ids]
    if not_retrieved:
        gate_failures.append(
            f"cited_chunk_not_in_retrieval: {', '.join(not_retrieved)}"
        )

    if ev.raw_verdict == "MET" and not ev.cited_chunk_ids:
        gate_failures.append("met_with_no_sources")

    # gate 3
    earliest_allowed = as_of_date - timedelta(days=MAX_DOCUMENT_AGE_DAYS)
    
    expired: list[str] = []

    for cid in ev.cited_chunk_ids:
        if cid not in chunk_meta:
            continue  # already caught by gate 1
        raw_date = chunk_meta[cid]["document_date"]
        doc_date = date.fromisoformat(raw_date)

        if doc_date < earliest_allowed:
            expired.append(cid)

    if expired:
        gate_failures.append(f"document_date_out_of_window: {', '.join(expired)}")

    final_verdict = ev.raw_verdict

    if gate_failures:
        final_verdict = "NEEDS_HUMAN"

    return final_verdict, gate_failures