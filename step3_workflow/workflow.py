"""Step 3 skeleton: LlamaIndex Workflow graph (IDEA.md §4.1).

    ingest → decompose → retrieve (parallel per sub-claim) → check
           → verify (deterministic gates) → estimate confidence
           → aggregate to traffic light → persist run

Every step below is currently backed by a STUB (see stubs.py) except the
gate call inside `verify`, which calls verifier.verify_gates() —
deliberately unimplemented, see that file.

The graph shape itself (event types, fan-out over sub-claims, fan-in at
aggregate) is real and meant to survive into later steps: swap stub
bodies for real components without touching the shape of the graph.

Not yet wired in (comes with later steps, not this skeleton):
  - Langfuse tracing (IDEA.md §10: "wired in from the first run, not
    retrofitted" — the first *real* run, once components stop being
    stubs; tracing a stub's fake data isn't worth the wiring yet)
  - persist-to-SQLite step (§8.1) — aggregate() currently just returns
    the QuestionResult; add a PersistEvent/persist() step once there's
    a real run worth persisting
  - real chunk index (ingestion track: Docling + HybridChunker + Chroma)
"""

from __future__ import annotations
from datetime import date

from llama_index.core.workflow import Context, StopEvent, Workflow, step

from step3_workflow.events import (
    QuestionResult,
    SAQAQuestionStart,
    SubClaimCheckEvent,
    SubClaimConfidenceEvent,
    SubClaimResultEvent,
    SubClaimRetrieveEvent,
    SubClaimVerifyEvent,
)
from step3_workflow.stubs import (
    check_subclaim,
    compute_confidence_signals,
    decompose_question,
)
from step3_workflow.verifier import verify_gates

# --- Retrieval wiring (real, not a stub — see retrieval.py) --------------
# retrieve_for_subclaim() needs a RetrievalStack (embedding model, Chroma
# connection, reranker — all process-level, expensive to rebuild), and
# verify_gates() needs the metadata of every indexed chunk. Both come from
# the same node list, so build them together, once, e.g. in __main__:
#
#   from step3_workflow.ingestion import load_corpus_nodes
#   from step3_workflow.retrieval import build_chunk_metadata, build_retrieval_stack
#   nodes = load_corpus_nodes(Path("corpus/"))
#   stack = build_retrieval_stack(nodes)
#   chunk_meta = build_chunk_metadata(nodes)
#   wf = PCIEvidenceWorkflow(timeout=60)
#   wf.retrieval_stack = stack
#   wf.chunk_meta = chunk_meta
#
# Building both from the same `nodes` is what keeps the gates and the
# retriever agreeing on what is indexed.
#
# The `retrieve` step below reads self.retrieval_stack. If it isn't set
# (e.g. run_demo.py's smoke test, which has no real corpus/Ollama/reranker
# to build one), it falls back to the old dummy retriever from stubs.py so
# the graph shape can still be exercised without a live corpus.
from step3_workflow import stubs as _stubs


class PCIEvidenceWorkflow(Workflow):
    # Set by the caller after construction, e.g. `wf.retrieval_stack = stack`
    # (see the module-level comment above `_stubs` import). None = fall
    # back to the dummy stub retriever (smoke-testing only).
    retrieval_stack = None

    # Set by the caller after construction, from the same nodes as the
    # retrieval stack: `wf.chunk_meta = build_chunk_metadata(nodes)`.
    # verify_gates() reads it for chunk existence (§4.2 #1) and the date
    # window (#3). None = not set; `verify` raises rather than guessing,
    # since an empty dict would mean "no chunk exists" and would reject
    # every citation silently.
    chunk_meta: dict[str, dict] | None = None
    as_of_date: date | None = None

    @step
    async def ingest_and_decompose(
        self, ctx: Context, ev: SAQAQuestionStart
    ) -> SubClaimRetrieveEvent:
        sub_claims = decompose_question(ev.question_id, ev.question_text)
        await ctx.store.set(f"{ev.question_id}:num_subclaims", len(sub_claims))
        for sc in sub_claims:
            ctx.send_event(
                SubClaimRetrieveEvent(
                    question_id=ev.question_id,
                    business_unit=ev.business_unit,
                    sub_claim=sc,
                )
            )

    @step(num_workers=4)
    async def retrieve(
        self, ctx: Context, ev: SubClaimRetrieveEvent
    ) -> SubClaimCheckEvent:
        if self.retrieval_stack is not None:
            from step3_workflow.retrieval import retrieve_for_subclaim

            chunk_ids, scores = retrieve_for_subclaim(
                self.retrieval_stack, ev.sub_claim, ev.business_unit
            )
        else:
            chunk_ids, scores = _stubs.retrieve_for_subclaim(ev.sub_claim, ev.business_unit)
        return SubClaimCheckEvent(
            question_id=ev.question_id,
            sub_claim=ev.sub_claim,
            retrieved_chunk_ids=chunk_ids,
            retrieval_scores=scores,
        )

    @step(num_workers=4)
    async def check(self, ctx: Context, ev: SubClaimCheckEvent) -> SubClaimVerifyEvent:
        verdict, cited = check_subclaim(ev.sub_claim, ev.retrieved_chunk_ids)
        return SubClaimVerifyEvent(
            question_id=ev.question_id,
            sub_claim=ev.sub_claim,
            raw_verdict=verdict,
            cited_chunk_ids=cited,
            retrieved_chunk_ids=ev.retrieved_chunk_ids,
        )

    @step(num_workers=4)
    async def verify(
        self, ctx: Context, ev: SubClaimVerifyEvent
    ) -> SubClaimConfidenceEvent:
        if self.as_of_date is None:
            raise RuntimeError(
                "as_of_date not set; assign before running "
                "(wf.as_of_date = config.AS_OF_DATE). Not defaulted to "
                "date.today() on purpose — gate #3 would become a function "
                "of the system clock and the same corpus would give "
                "different verdicts in different months (§3)."
            )
        
        if self.chunk_meta is None:
            raise RuntimeError(
                "chunk_meta not set; build it with "
                "retrieval.build_chunk_metadata() and assign before running "
                "(wf.chunk_meta = build_chunk_metadata(nodes) — the same "
                "nodes given to build_retrieval_stack()). Not defaulted to "
                "an empty dict on purpose: that would tell verify_gates() "
                "no chunk exists, and every citation would be rejected "
                "silently."
            )
        # verify_gates() is unimplemented by design — see verifier.py.
        # This step is otherwise fully wired: once the gates exist, this
        # line is the only thing that starts producing real output.
        final_verdict, gate_failures = verify_gates(ev, self.chunk_meta, as_of_date=self.as_of_date)
        return SubClaimConfidenceEvent(
            question_id=ev.question_id,
            sub_claim=ev.sub_claim,
            verdict=final_verdict,
            cited_chunk_ids=ev.cited_chunk_ids,
            gate_failures=gate_failures,
        )

    @step(num_workers=4)
    async def estimate_confidence(
        self, ctx: Context, ev: SubClaimConfidenceEvent
    ) -> SubClaimResultEvent:
        entailment, probe = compute_confidence_signals()
        coverage = 1.0 if ev.cited_chunk_ids else 0.0
        return SubClaimResultEvent(
            question_id=ev.question_id,
            sub_claim=ev.sub_claim,
            verdict=ev.verdict,
            cited_chunk_ids=ev.cited_chunk_ids,
            gate_failures=ev.gate_failures,
            coverage=coverage,
            entailment_score=entailment,
            probe_score=probe,
        )

    @step
    async def aggregate(
        self, ctx: Context, ev: SubClaimResultEvent
    ) -> StopEvent | None:
        num_subclaims = await ctx.store.get(f"{ev.question_id}:num_subclaims")
        results = ctx.collect_events(ev, [SubClaimResultEvent] * num_subclaims)
        if results is None:
            return None  # still waiting on sibling sub-claims

        # NOTE: placeholder aggregation, NOT §7's rule cascade. The real
        # traffic-light logic depends on verify_gates() existing first
        # (gates win over scores unconditionally, §5) — write it alongside
        # the gates in Step 4, not before. This just proves the fan-in wiring.
        if any(r.gate_failures for r in results):
            light, reason = "YELLOW", "at least one sub-claim failed a gate"
        elif any(r.verdict == "NOT_MET" for r in results):
            light, reason = "RED", "at least one sub-claim NOT_MET"
        elif any(r.verdict == "NEEDS_HUMAN" for r in results):
            light, reason = "YELLOW", "at least one sub-claim NEEDS_HUMAN"
        else:
            light, reason = "GREEN", "all sub-claims MET or NOT_APPLICABLE"

        result = QuestionResult(
            question_id=ev.question_id,
            sub_claim_results=results,
            traffic_light=light,
            traffic_light_reason=reason,
        )
        return StopEvent(result=result)
