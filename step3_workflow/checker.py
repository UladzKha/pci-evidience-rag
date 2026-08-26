"""Compliance Checker — real implementation (IDEA.md §4.2).

Produces one structured verdict per sub-claim. Drop-in replacement for
stubs.check_subclaim(): same (verdict, cited_chunk_ids) return shape.

DEVIATION FROM §4.2, DELIBERATE AND TEMPORARY
---------------------------------------------
§4.2/§9 specify HF transformers + outlines grammar constraint. This runs
through Ollama with its JSON-schema-constrained `format` instead. Reason:
the transformers migration is already logged debt (needed by Step 6 — the
linear probe needs hidden states, which Ollama does not expose), and doing
it now would couple two unrelated changes. `outlines` constrains generation
inside a model you host yourself; it cannot wrap an Ollama server, so it
arrives with transformers, not before.

What is NOT given up: schema-constrained decoding (Ollama enforces the
schema during sampling, same mechanism class as outlines), temperature 0,
and chunk IDs rather than quoted text.

WHAT THE MODEL IS AND IS NOT SHOWN
----------------------------------
The prompt carries chunk_id, title, section_path and text. It deliberately
does NOT carry `document_date` or `status`.

Those two fields are the input to the deterministic layer: gate #3 (date
window) and the candidate status gate. Showing them to the checker would
let the LLM pre-empt a gate, and then a downgrade to NEEDS_HUMAN could no
longer be attributed to the gate rather than to the model's mood. The
whole project rests on that attribution being clean (§3). The checker
judges *substance*; currency and authority are decided in plain code.

CITATIONS ARE FREE-FORM STRINGS, NOT AN ENUM — ON PURPOSE
---------------------------------------------------------
The schema types `cited_chunk_ids` as an array of plain strings. Ollama
could just as well constrain it to an enum of the chunk IDs actually
retrieved for this sub-claim, which would make a fabricated citation
impossible to emit.

That option is rejected for iteration 1: it makes gates #1 and #2
structurally unfireable. Their measured firing rate is a headline artefact
(§11 #2, fabrication) and would drop to zero for a mechanical reason
indistinguishable from an honest model. Measure first, tighten later — and
if the rate really is zero across the 38 sub-claims, switching to the enum
becomes a defensible change with a number behind it. Flip by replacing
`{"type": "string"}` below with `{"enum": retrieved_chunk_ids}`.

PARSE FAILURES DOWNGRADE, NEVER RETRY (§3)
------------------------------------------
Malformed JSON, a verdict outside the four statuses, or a transport error
returns ("NEEDS_HUMAN", []). Known contaminant: that is indistinguishable
downstream from a genuine NEEDS_HUMAN verdict, and NEEDS_HUMAN is exactly
the category Step 4 is meant to calibrate. Failures are counted on the
instance (`parse_failures`) so the run can report them separately; a
proper fix wants a field on SubClaimVerifyEvent.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

import httpx
from llama_index.core.schema import TextNode

from step3_workflow.events import SubClaim, Verdict

logger = logging.getLogger(__name__)

# Verify against `ollama list` before the first run — this string is taken
# from the handoff and has not been checked against a live daemon.
CHECKER_MODEL_NAME = "qwen3.8:27b"
CHECKER_BASE_URL = "http://localhost:11434"
CHECKER_TIMEOUT_S = 180.0

_VALID_VERDICTS = frozenset({"MET", "NOT_MET", "NOT_APPLICABLE", "NEEDS_HUMAN"})

VERDICT_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "verdict": {
            "type": "string",
            "enum": ["MET", "NOT_MET", "NOT_APPLICABLE", "NEEDS_HUMAN"],
        },
        "cited_chunk_ids": {
            "type": "array",
            # NOT an enum of the retrieved IDs — see module docstring.
            "items": {"type": "string"},
        },
    },
    "required": ["verdict", "cited_chunk_ids"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """\
You assess whether a single atomic compliance claim is supported by the \
evidence passages provided. You are not filling in a questionnaire and you \
are not writing prose.

Return exactly one verdict:

- MET: at least one passage directly supports the claim. Requires at least \
one cited chunk_id.
- NOT_MET: no passage supports the claim. Cite nothing.
- NOT_APPLICABLE: the claim cannot apply to this entity, because the \
passages establish that the function it describes is not performed here \
(for example, it is fully outsourced to a third party). Cite the passages \
that establish this.
- NEEDS_HUMAN: passages are on topic but their applicability to the claim \
is genuinely arguable and a person must decide. Cite them.

Rules:
- Judge only what the passages say. Do not use outside knowledge of what \
such an organisation usually does.
- Topical similarity is not support. A passage about a neighbouring control \
does not make the claim MET.
- Cite chunk_id values exactly as given. Never quote passage text back.
- Do not consider whether a document is current, approved or authoritative. \
That is decided elsewhere.
"""

USER_TEMPLATE = """\
CLAIM:
{claim}

EVIDENCE PASSAGES:
{passages}

Assess the claim against these passages only."""

_NO_PASSAGES = "(none retrieved)"


def build_chunk_text(nodes: list[TextNode]) -> dict[str, str]:
    """chunk_id -> that node's text.

    Deliberately here and not next to retrieval.build_chunk_metadata():
    retrieval's output contract is IDs and scores, and the checker is the
    only consumer of passage text in the pipeline. (§8.2's UI reads text
    from the index at display time, a separate path.)

    Build it from the same node list handed to build_retrieval_stack() and
    build_chunk_metadata(), so retriever, gates and checker cannot disagree
    about what is indexed. Raises on a missing chunk_id for the same reason
    build_chunk_metadata() does: skipping the node would silently hide it.
    """
    text_by_chunk_id: dict[str, str] = {}
    for n in nodes:
        chunk_id = n.metadata.get("chunk_id")
        if not chunk_id:
            raise KeyError(
                f"node {n.node_id!r} has no chunk_id in its metadata; "
                "ingestion.chunk_document() must set one for every node"
            )
        text_by_chunk_id[chunk_id] = n.get_content()
    return text_by_chunk_id


@dataclass
class ComplianceChecker:
    """Ollama-backed checker. Built once per run; holds no mutable state
    that concurrent sub-claims can race on except the failure counter."""

    chunk_text: dict[str, str]
    chunk_meta: dict[str, dict]
    model_name: str = CHECKER_MODEL_NAME
    base_url: str = CHECKER_BASE_URL
    timeout_s: float = CHECKER_TIMEOUT_S
    parse_failures: list[str] = field(default_factory=list)

    def _render_passages(self, retrieved_chunk_ids: list[str]) -> str:
        blocks: list[str] = []
        for chunk_id in retrieved_chunk_ids:
            meta = self.chunk_meta.get(chunk_id, {})
            text = self.chunk_text.get(chunk_id)
            if text is None:
                # Retriever returned a chunk the text map does not know.
                # Not survivable: retriever and checker were built from
                # different node lists, so the whole run is unsound.
                raise KeyError(
                    f"retrieved chunk_id {chunk_id!r} has no text; "
                    "checker.build_chunk_text() and build_retrieval_stack() "
                    "were not built from the same nodes"
                )
            blocks.append(
                f"[chunk_id: {chunk_id}]\n"
                f"document: {meta.get('title', '(untitled)')}\n"
                f"section: {meta.get('section_path', '(none)')}\n"
                f"{text.strip()}"
            )
        return "\n\n---\n\n".join(blocks) if blocks else _NO_PASSAGES

    def _call_ollama(self, claim: str, passages: str) -> dict:
        payload = {
            "model": self.model_name,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": USER_TEMPLATE.format(
                    claim=claim, passages=passages
                )},
            ],
            "format": VERDICT_SCHEMA,
            "stream": False,
            # Qwen3 is a hybrid thinking model. Thinking off: the schema
            # constrains the answer, not the reasoning, and a variable-length
            # thinking block is both slow and a source of run-to-run drift.
            "think": False,
            "options": {
                "temperature": 0,
                "top_k": 1,
                "top_p": 1.0,
                "seed": 0,
                "num_ctx": 8192,
            },
        }
        with httpx.Client(timeout=self.timeout_s) as client:
            resp = client.post(f"{self.base_url}/api/chat", json=payload)
            resp.raise_for_status()
            return resp.json()

    def check_subclaim(
        self, sub_claim: SubClaim, retrieved_chunk_ids: list[str]
    ) -> tuple[Verdict, list[str]]:
        """Same signature and return shape as stubs.check_subclaim()."""
        if not retrieved_chunk_ids:
            # Deterministic, no model call: zero candidates is the Step 1
            # labelling policy's "no documents on topic" case → NOT_MET.
            return "NOT_MET", []

        passages = self._render_passages(retrieved_chunk_ids)
        try:
            body = self._call_ollama(sub_claim.text, passages)
            content = body["message"]["content"]
            parsed = json.loads(content)
            verdict = parsed["verdict"]
            cited = parsed["cited_chunk_ids"]
            if verdict not in _VALID_VERDICTS:
                raise ValueError(f"verdict not in the four statuses: {verdict!r}")
            if not isinstance(cited, list) or not all(isinstance(c, str) for c in cited):
                raise ValueError(f"cited_chunk_ids not a list of strings: {cited!r}")
        except Exception as exc:  # transport, JSON, schema — all downgrade
            logger.warning(
                "checker parse/transport failure on %s: %s",
                sub_claim.sub_claim_id, exc,
            )
            self.parse_failures.append(sub_claim.sub_claim_id)
            return "NEEDS_HUMAN", []

        # No filtering of `cited` against retrieved_chunk_ids here. Gates #1
        # and #2 exist to catch exactly that, and silently dropping bad IDs
        # would hide the signal they are measured on.
        return verdict, cited
