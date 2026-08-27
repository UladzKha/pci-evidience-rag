"""Typed events for the PCI Evidence RAG workflow (IDEA.md §4.1-4.2).

Flow:
    ingest → decompose → retrieve (parallel per sub-claim) → check
           → verify (deterministic gates) → estimate confidence
           → aggregate to traffic light → persist run
"""

from __future__ import annotations

from typing import Literal, Optional

from llama_index.core.workflow import Event, StartEvent
from pydantic import BaseModel

Verdict = Literal["MET", "NOT_MET", "NOT_APPLICABLE", "NEEDS_HUMAN"]
TrafficLight = Literal["GREEN", "YELLOW", "RED"]


class SubClaim(BaseModel):
    sub_claim_id: str
    text: str


class SAQAQuestionStart(StartEvent):
    """Entry point: one SAQ A question to answer for one business unit."""

    question_id: str
    question_text: str
    business_unit: str = "ecommerce"


class SubClaimRetrieveEvent(Event):
    """Fan-out unit: one sub-claim, ready for retrieval."""

    question_id: str
    business_unit: str
    sub_claim: SubClaim


class SubClaimCheckEvent(Event):
    """Sub-claim + its retrieved evidence, ready for the Compliance Checker."""

    question_id: str
    sub_claim: SubClaim
    retrieved_chunk_ids: list[str]
    retrieval_scores: dict[str, float]


class SubClaimVerifyEvent(Event):
    """Checker's raw verdict, ready for deterministic gating (§4.2)."""

    question_id: str
    sub_claim: SubClaim
    raw_verdict: Verdict
    cited_chunk_ids: list[str]
    # needed by gate: "every cited chunk was actually in this sub-claim's
    # retrieval result set"
    retrieved_chunk_ids: list[str]


class SubClaimConfidenceEvent(Event):
    """Gated verdict, ready for confidence signal computation (§5-6)."""

    question_id: str
    sub_claim: SubClaim
    # The checker's own verdict, before any gate ran. Carried alongside the
    # gated one so the override stays visible: raw_verdict != verdict means
    # a gate fired. Required, no default — a missing pre-gate verdict is a
    # wiring bug and should fail at construction, not read as "same as".
    raw_verdict: Verdict
    verdict: Verdict  # post-gate; may be downgraded from raw_verdict
    cited_chunk_ids: list[str]
    gate_failures: list[str]  # empty list = no gate fired


class SubClaimResultEvent(Event):
    """Fully processed sub-claim, ready to be folded into the question result."""

    question_id: str
    sub_claim: SubClaim
    # See SubClaimConfidenceEvent: checker's pre-gate verdict, required,
    # and raw_verdict != verdict means a gate fired.
    raw_verdict: Verdict
    verdict: Verdict
    cited_chunk_ids: list[str]
    gate_failures: list[str]
    coverage: float  # 1.0 if >=1 cited source, else 0.0 (§5 signal #2, simplest form)
    entailment_score: Optional[float] = None  # None until HHEM-2.1-open wired in (Step 4)
    probe_score: Optional[float] = None  # None until linear probe wired in (Step 4)


class QuestionResult(BaseModel):
    question_id: str
    sub_claim_results: list[SubClaimResultEvent]
    traffic_light: TrafficLight
    traffic_light_reason: str

    class Config:
        arbitrary_types_allowed = True
