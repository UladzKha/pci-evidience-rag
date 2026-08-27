"""Step 3: LlamaIndex Workflow graph (IDEA.md §4.1).

    ingest → decompose → retrieve (parallel per sub-claim) → check
           → verify (deterministic gates) → estimate confidence
           → aggregate to traffic light → persist run

Real components: `retrieve` (retrieval.py), `check` (checker.py), and the
gate call inside `verify` (the hand-written verifier.py, gates 1-4).
Still stubbed: `ingest_and_decompose` and `estimate_confidence` (Step 4).

Each swappable component is an instance attribute set by the caller after
construction; None means fall back to the stub. That keeps run_demo.py
--stubs runnable on a machine with no corpus, no Ollama and no GPU.

The graph shape (event types, fan-out over sub-claims, fan-in at
aggregate) is meant to survive into later steps: swap component bodies
without touching the shape.

Not yet wired in:
  - Langfuse tracing (§10) — due now that components are real
  - persist-to-SQLite step (§8.1)
"""

from __future__ import annotations

import asyncio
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
from step3_workflow.stubs import compute_confidence_signals, decompose_question
from step3_workflow.verifier import verify_gates

# --- Component wiring, all set by the caller ----------------------------
# retrieve_for_subclaim() needs a RetrievalStack, the checker needs chunk
# text, and verify_gates() needs the metadata of every indexed chunk. All
# three come from the same node list, so build them together, once:
#
#   nodes = load_corpus_nodes(Path("data/corpus"))
#   wf.retrieval_stack = build_retrieval_stack(nodes)
#   wf.chunk_meta      = build_chunk_metadata(nodes)
#   wf.checker         = ComplianceChecker(build_chunk_text(nodes), chunk_meta)
#   wf.as_of_date      = config.AS_OF_DATE
#
# Building all of them from the same `nodes` is what keeps the retriever,
# the checker and the gates agreeing on what is indexed.
from step3_workflow import stubs as _stubs


class PCIEvidenceWorkflow(Workflow):
    # None = fall back to the dummy stub retriever (smoke-testing only).
    retrieval_stack = None

    # None = fall back to stubs.check_subclaim() (smoke-testing only).
    # Unlike chunk_meta below, a missing checker is survivable: the stub
    # produces a shaped-but-meaningless verdict, which is exactly what the
    # graph-shape test wants.
    checker = None

    # From the same nodes as the retrieval stack. verify_gates() reads it
    # for chunk existence (§4.2 #1) and the date window (#3). None = not
    # set; `verify` raises rather than guessing, since an empty dict would
    # mean "no chunk exists" and would reject every citation silently.
    chunk_meta: dict[str, dict] | None = None
    as_of_date: date | None = None
    sub_claims_override: dict[str, list] | None = None

    @step
    async def ingest_and_decompose(
        self, ctx: Context, ev: SAQAQuestionStart
    ) -> SubClaimRetrieveEvent:
        if self.sub_claims_override is not None:
            # KeyError on purpose: a question with no labelled sub-claims
            # is a mismatch between the CSV and the run, not a case to skip.
            sub_claims = self.sub_claims_override[ev.question_id]
        else:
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
        # NOTE: this call is synchronous and blocks the event loop, so
        # num_workers=4 does not actually parallelise retrieval. Left as
        # is deliberately: the reranker is a shared CrossEncoder and
        # serial calls keep its scores trivially reproducible (§3). Revisit
        # only if retrieval latency shows up in a measurement.
        if self.retrieval_stack is not None:
            from step3_workflow.retrieval import retrieve_for_subclaim

            chunk_ids, scores = retrieve_for_subclaim(
                self.retrieval_stack, ev.sub_claim, ev.business_unit
            )
        else:
            chunk_ids, scores = _stubs.retrieve_for_subclaim(
                ev.sub_claim, ev.business_unit
            )
        return SubClaimCheckEvent(
            question_id=ev.question_id,
            sub_claim=ev.sub_claim,
            retrieved_chunk_ids=chunk_ids,
            retrieval_scores=scores,
        )

    @step(num_workers=4)
    async def check(self, ctx: Context, ev: SubClaimCheckEvent) -> SubClaimVerifyEvent:
        if self.checker is not None:
            # Blocking HTTP call to Ollama, pushed off the event loop so
            # num_workers=4 is real. Greedy decoding makes each request
            # independent, so concurrency does not cost reproducibility.
            # If VRAM is tight with a 27B model, drop num_workers to 1
            # rather than serialising inside the checker.
            verdict, cited = await asyncio.to_thread(
                self.checker.check_subclaim, ev.sub_claim, ev.retrieved_chunk_ids
            )
        else:
            verdict, cited = _stubs.check_subclaim(
                ev.sub_claim, ev.retrieved_chunk_ids
            )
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
        # Gates 1-4 are live. as_of_date is run-level config, like
        # chunk_meta: one value per run, set on the instance by the caller,
        # never copied into per-sub-claim events.
        final_verdict, gate_failures = verify_gates(
            ev, self.chunk_meta, as_of_date=self.as_of_date
        )
        return SubClaimConfidenceEvent(
            question_id=ev.question_id,
            sub_claim=ev.sub_claim,
            raw_verdict=ev.raw_verdict,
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
            raw_verdict=ev.raw_verdict,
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

        # KNOWN DEFECT, not just a placeholder: the gate_failures branch
        # sits ahead of the NOT_MET branch, so a question whose sub-claims
        # are cleanly NOT_MET (§7: RED, "no basis in the corpus") comes out
        # YELLOW because some other sub-claim tripped a gate. The most
        # expensive signal loses to the cheapest. Fix belongs with §7's
        # rule cascade in Step 4 — recorded here as a bug, not a stub.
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
