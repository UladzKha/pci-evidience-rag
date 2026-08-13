"""
Deterministic verification layer — IDEA.md §4.2, §12.

*** DO NOT IMPLEMENT THE GATE LOGIC IN THIS FILE AS AN AGENT. ***

IDEA.md §12 is explicit and non-negotiable:

    Agents must NOT author:
    - The deterministic verification layer (§4.2). This is the safety
      mechanism the whole project is defended on. It is hand-written and
      hand-reviewed.

This file exists only to pin the CONTRACT (types, function signatures,
the list of gates from §4.2) so the rest of the codebase (Checker output,
Confidence Estimator, Workflow) can be built and typed against something
concrete while a human writes the actual gate logic.

Every function body below is a stub that raises NotImplementedError. A
human must implement each one, then this docstring's TODO should be
deleted and replaced with the implementer's name + date + review sign-off.

Gates required by IDEA.md §4.2 (all must pass; ANY failure forces
downgrade to NEEDS_HUMAN; gates win over every other score unconditionally):

  1. Every cited chunk ID exists in the index.
  2. Every cited chunk was actually in *this sub-claim's* retrieval result
     set (not just in the index generally — prevents citing evidence the
     retriever never surfaced for this question).
  3. The cited document's date is within the acceptable evidence window
     (window is a reviewer-set parameter per docs/LABELING_GUIDE.md, not
     hardcoded here).
  4. MET is structurally impossible with an empty source list.
  5. Every sub-claim has at least one source, or the verdict cannot be MET.

TODO(human): implement, review, sign off here before this module is used
by anything other than unit tests of the contract itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import Enum


class Verdict(str, Enum):
    MET = "MET"
    NOT_MET = "NOT_MET"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    NEEDS_HUMAN = "NEEDS_HUMAN"


@dataclass(frozen=True)
class ChunkRef:
    chunk_id: str
    doc_id: str
    doc_effective_date: date


@dataclass(frozen=True)
class CheckerOutput:
    """What the Compliance Checker step (LLM-backed, §4.2) produces for one
    sub-claim. Cites chunk IDs only — never quoted text (§4.2, §12)."""
    sub_claim_id: str
    verdict: Verdict
    cited_chunk_ids: tuple[str, ...]


@dataclass(frozen=True)
class RetrievalContext:
    """What was actually retrieved for this sub-claim, for gate #2."""
    sub_claim_id: str
    retrieved_chunk_ids: tuple[str, ...]


@dataclass(frozen=True)
class GateResult:
    gate_name: str
    passed: bool
    detail: str = ""


@dataclass(frozen=True)
class VerificationResult:
    sub_claim_id: str
    final_verdict: Verdict          # may differ from CheckerOutput.verdict if downgraded
    was_downgraded: bool
    gate_results: tuple[GateResult, ...]


def verify_chunk_ids_exist_in_index(checker_output: CheckerOutput, index_chunk_ids: frozenset[str]) -> GateResult:
    """Gate 1. TODO(human): implement."""
    raise NotImplementedError("Deterministic verifier gates must be hand-written and hand-reviewed; see IDEA.md §12.")


def verify_chunks_were_retrieved(checker_output: CheckerOutput, retrieval_context: RetrievalContext) -> GateResult:
    """Gate 2. TODO(human): implement."""
    raise NotImplementedError("Deterministic verifier gates must be hand-written and hand-reviewed; see IDEA.md §12.")


def verify_evidence_within_date_window(
    checker_output: CheckerOutput,
    cited_chunks: tuple[ChunkRef, ...],
    acceptable_window_days: int,
    as_of: date,
) -> GateResult:
    """Gate 3. TODO(human): implement. Window is a parameter, not a constant,
    because acceptable staleness is a reviewer judgment call (see
    docs/LABELING_GUIDE.md), not something an agent should bake in."""
    raise NotImplementedError("Deterministic verifier gates must be hand-written and hand-reviewed; see IDEA.md §12.")


def verify_met_requires_sources(checker_output: CheckerOutput) -> GateResult:
    """Gate 4/5. TODO(human): implement."""
    raise NotImplementedError("Deterministic verifier gates must be hand-written and hand-reviewed; see IDEA.md §12.")


def run_all_gates(
    checker_output: CheckerOutput,
    index_chunk_ids: frozenset[str],
    retrieval_context: RetrievalContext,
    cited_chunks: tuple[ChunkRef, ...],
    acceptable_window_days: int,
    as_of: date,
) -> VerificationResult:
    """Orchestrates gates 1-5. ANY failing gate forces final_verdict to
    NEEDS_HUMAN regardless of what the checker said or what any confidence
    score says (§4.2: "Gates win over scores unconditionally").

    TODO(human): implement the aggregation once the individual gates above
    are implemented and reviewed. Do not let an agent fill this in.
    """
    raise NotImplementedError("Deterministic verifier gates must be hand-written and hand-reviewed; see IDEA.md §12.")
