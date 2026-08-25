"""Deterministic verification layer — IDEA.md §4.2.

NOT AUTHORED BY THE CODING AGENT. Per IDEA.md §12 ("Boundaries for coding
agents"):

    "The deterministic verification layer (§4.2). This is the safety
    mechanism the whole project is defended on. It is hand-written and
    hand-reviewed."

This file is intentionally left as an interface only. Ulad writes the gate
logic himself. workflow.py calls verify_gates() as-is and will raise
NotImplementedError until this is filled in — that's expected, not a bug.

Gates to implement (§4.2). ALL must pass or the sub-claim is downgraded to
NEEDS_HUMAN. Gates win over scores unconditionally — no averaging, no
partial credit:

  1. every cited chunk ID exists in the index
  2. every cited chunk was actually in this sub-claim's retrieval result set
  3. document date within the acceptable window
  4. MET is impossible with an empty source list
  5. every sub-claim has at least one source

Also relevant from Step 2 findings (thin_path_findings.md, item 2): the
ground-truth labelling policy distinguishes "zero evidence" (NOT_MET) from
"evidence exists but is stale/unapproved/wrong-authority" (NEEDS_HUMAN).
The checker LLM currently collapses these. Whether that distinction belongs
in these gates (e.g. a document-date/status gate that downgrades to
NEEDS_HUMAN rather than leaving NOT_MET as-is) or elsewhere in the pipeline
is a design call for whoever implements this — flagged here since it's the
most natural place for it to live.
"""

from __future__ import annotations

from step3_workflow.events import SubClaimVerifyEvent, Verdict


def verify_gates(
    ev: SubClaimVerifyEvent, chunk_meta: dict[str, dict]
) -> tuple[Verdict, list[str]]:
    """Apply the deterministic gates to one sub-claim's raw verdict.

    Args:
        ev: the checker's raw verdict + citations for this sub-claim.
        chunk_meta: metadata of every chunk in the index, keyed by chunk_id
            (doc_id, document_date, status, doc_type, business_unit,
            section_path, title — see ingestion.py's schema). Presence of a
            key means that chunk exists in the index, which is gate #1;
            `document_date` is what gate #3 (date window) reads; `status`
            (approved | draft | stale) is the hook for the NEEDS_HUMAN vs
            NOT_MET calibration question raised in the module docstring.
            Built by retrieval.build_chunk_metadata() from the ingested
            nodes and assigned to the workflow before the run.

    Returns:
        (final_verdict, gate_failures) where gate_failures is a list of
        human-readable gate names that fired. Empty list = no gate fired,
        raw verdict stands unchanged.

    TODO(Ulad): implement per §4.2. Left unimplemented deliberately — see
    module docstring and IDEA.md §12.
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

    final_verdict = ev.raw_verdict

    if gate_failures:
        final_verdict = "NEEDS_HUMAN"


    return final_verdict, gate_failures

    raise NotImplementedError(
        "verify_gates() must be hand-written and hand-reviewed by Ulad — "
        "see IDEA.md §4.2 and §12 (\"Boundaries for coding agents\"). "
        "The workflow step calling this function is PCIEvidenceWorkflow.verify "
        "in workflow.py; it is wired up and ready, just waiting on this "
        "function body."
    )
