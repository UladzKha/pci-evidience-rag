from step3_workflow.events import SubClaim, SubClaimVerifyEvent
from step3_workflow.verifier import verify_gates

META = {
    "ACCESS-POL-009::000": {"doc_id": "ACCESS-POL-009", "document_date": "2026-01-01", "status": "approved"},
    "SEC-POL-001::000":    {"doc_id": "SEC-POL-001",    "document_date": "2026-02-01", "status": "approved"},
}
SC = SubClaim(sub_claim_id="T-01", text="test")

def test_clean_case_passes():
    ev = SubClaimVerifyEvent(
        question_id="T", sub_claim=SC, raw_verdict="MET",
        cited_chunk_ids=["ACCESS-POL-009::000"],
        retrieved_chunk_ids=["ACCESS-POL-009::000"],
    )
    verdict, failures = verify_gates(ev, META)
    assert verdict == "MET"
    assert failures == []


def test_hallucinated_chunk_id():
    ev = SubClaimVerifyEvent(
        question_id="T", sub_claim=SC, raw_verdict="MET",
        cited_chunk_ids=["FAKE-DOC::000"],
        retrieved_chunk_ids=["ACCESS-POL-009::000"],
    )
    verdict, failures = verify_gates(ev, META)
    assert verdict == "NEEDS_HUMAN"
    assert any("not_in_index" in f for f in failures)

def test_not_met_without_sources_passes():
    ev = SubClaimVerifyEvent(
        question_id="T", sub_claim=SC, raw_verdict="NOT_MET",
        cited_chunk_ids=[],
        retrieved_chunk_ids=[],
    )
    verdict, failures = verify_gates(ev, META)
    assert verdict == "NOT_MET"
    assert failures == []

def test_cited_chunk_not_in_retrieval():
    ev = SubClaimVerifyEvent(
        question_id="T", sub_claim=SC, raw_verdict="MET",
        cited_chunk_ids=["SEC-POL-001::000"],
        retrieved_chunk_ids=["ACCESS-POL-009::000"],
    )
    verdict, failures = verify_gates(ev, META)
    assert verdict == "NEEDS_HUMAN"
    assert any("not_in_retrieval" in f for f in failures)

def test_met_without_sources():
    ev = SubClaimVerifyEvent(
        question_id="T", sub_claim=SC, raw_verdict="MET",
        cited_chunk_ids=[],
        retrieved_chunk_ids=["ACCESS-POL-009::000"],
    )
    verdict, failures = verify_gates(ev, META)
    assert verdict == "NEEDS_HUMAN"
    assert any("met_with_no_sources" in f for f in failures)

def test_two_gates_fire():
    ev = SubClaimVerifyEvent(
        question_id="T", sub_claim=SC, raw_verdict="MET",
        cited_chunk_ids=["FAKE-DOC::000", "SEC-POL-001::000"],
        retrieved_chunk_ids=["ACCESS-POL-009::000"],
    )
    verdict, failures = verify_gates(ev, META)
    assert verdict == "NEEDS_HUMAN"
    assert len(failures) == 2
 
