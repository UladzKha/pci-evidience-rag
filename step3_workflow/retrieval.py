"""Retrieval — hybrid BM25 + dense, RRF fusion, cross-encoder rerank.
IDEA.md §4.2 ("Retriever") and §9.

Hybrid is not optional per IDEA.md: compliance text is full of exact
identifiers ("8.3.6", "ASV", "PAN") that dense embeddings alone miss.
BM25 catches those; dense catches paraphrase/semantic matches; RRF fuses
without needing score calibration between the two; the cross-encoder
reranker cleans up the fused list before it reaches the checker.

Metadata filters (business_unit, doc_type, document_date, section_path)
are applied BEFORE vector search, not as a post-filter — retrofitting this
later means reindexing (IDEA.md §4.2). Iteration 1 only filters on
business_unit since there's a single unit, but the filter plumbing is
real so adding doc_type/date-window filters later is a one-line change,
not a redesign.

Two things this sandbox cannot verify (no HF Hub access, no local Ollama):
  - OllamaEmbedding actually calling bge-m3 at localhost:11434
  - SentenceTransformerRerank downloading bge-reranker-v2-m3
Both are wired correctly per their documented APIs (checked against the
installed llama-index-core==0.14.23 signatures) but need to be smoke-
tested on Ulad's machine, where both are reachable.

RetrievalStack holds only what is expensive to build and safe to share:
the vector index (embeddings + Chroma), the BM25 index over the nodes,
and the reranker model. The per-query objects — the dense retriever and
the QueryFusionRetriever wrapping it — are built inside
retrieve_for_subclaim(), because that is where the metadata filters are
known and where keeping them off shared state matters (see that
function's thread-safety note).

retrieve_for_subclaim() adapts the fused+reranked result to the
(chunk_ids, scores) tuple shape stubs.retrieve_for_subclaim() returns, so
it is a drop-in replacement in workflow.py — swap the import, nothing
else in the graph changes.
"""

from __future__ import annotations

from dataclasses import dataclass

import chromadb
from llama_index.core import QueryBundle, VectorStoreIndex
from llama_index.core.llms import MockLLM
from llama_index.core.postprocessor import SentenceTransformerRerank
from llama_index.core.retrievers import QueryFusionRetriever
from llama_index.core.retrievers.fusion_retriever import FUSION_MODES
from llama_index.core.schema import TextNode
from llama_index.core.vector_stores import ExactMatchFilter, MetadataFilters
from llama_index.embeddings.ollama import OllamaEmbedding
from llama_index.retrievers.bm25 import BM25Retriever
from llama_index.vector_stores.chroma import ChromaVectorStore

from step3_workflow.events import SubClaim

EMBED_MODEL_NAME = "bge-m3:latest"
EMBED_BASE_URL = "http://localhost:11434"
RERANKER_MODEL_NAME = "BAAI/bge-reranker-v2-m3"

FUSION_TOP_K = 8  # candidates surviving BM25+dense fusion, before rerank
RERANK_TOP_N = 3  # final candidates handed to the Compliance Checker


@dataclass
class RetrievalStack:
    """Everything needed to answer retrieve_for_subclaim() calls, built once
    per process (embedding/reranker model load + Chroma connection are not
    cheap — do not rebuild per sub-claim).

    Deliberately holds indexes and models only, no assembled retriever:
    everything here is read-only under concurrent retrieval, so there is
    no shared mutable state for sub-claims to race on. The dense
    retriever and the fusion retriever are per-call objects built in
    retrieve_for_subclaim()."""

    vector_index: VectorStoreIndex
    bm25_retriever: BM25Retriever
    reranker: SentenceTransformerRerank


def build_retrieval_stack(
    nodes: list[TextNode],
    chroma_persist_dir: str = "./chroma_db",
    chroma_collection_name: str = "pci_evidence",
) -> RetrievalStack:
    """Build the hybrid retrieval stack from already-chunked nodes
    (see ingestion.load_corpus_nodes). Call once at process start.

    Builds indexes and models only. The dense retriever and the fusion
    retriever are NOT assembled here — they depend on the per-sub-claim
    metadata filters and are built per call in retrieve_for_subclaim()."""
    embed_model = OllamaEmbedding(model_name=EMBED_MODEL_NAME, base_url=EMBED_BASE_URL)

    chroma_client = chromadb.PersistentClient(path=chroma_persist_dir)
    chroma_collection = chroma_client.get_or_create_collection(chroma_collection_name)
    vector_store = ChromaVectorStore(chroma_collection=chroma_collection)

    vector_index = VectorStoreIndex(
        nodes=nodes, vector_store=vector_store, embed_model=embed_model
    )
    bm25_retriever = BM25Retriever.from_defaults(nodes=nodes, similarity_top_k=FUSION_TOP_K)

    reranker = SentenceTransformerRerank(top_n=RERANK_TOP_N, model=RERANKER_MODEL_NAME)

    return RetrievalStack(
        vector_index=vector_index,
        bm25_retriever=bm25_retriever,
        reranker=reranker,
    )


def build_chunk_metadata(nodes: list[TextNode]) -> dict[str, dict]:
    """chunk_id -> that node's metadata. Source of truth for the §4.2 gates:
    #1 (chunk exists in the index — membership in this dict *is* existence),
    #3 (document date within the acceptable window), plus `status` as the
    structured hook for the NEEDS_HUMAN vs NOT_MET calibration gap
    (thin_path_findings.md #2, see ingestion.py's metadata schema note).

    Build it from the same node list handed to build_retrieval_stack(), so
    the gates and the retriever can never disagree about what is indexed.

    Raises KeyError if any node lacks a chunk_id: ingestion.chunk_document()
    always sets one, so a missing chunk_id means an ingestion bug, and
    skipping the node would silently shrink the set of chunks the gates
    consider to exist — every citation to it would then be rejected.
    """
    meta_by_chunk_id: dict[str, dict] = {}
    for n in nodes:
        chunk_id = n.metadata.get("chunk_id")
        if not chunk_id:
            raise KeyError(
                f"node {n.node_id!r} has no chunk_id in its metadata; "
                "ingestion.chunk_document() must set one for every node"
            )
        meta_by_chunk_id[chunk_id] = dict(n.metadata)
    return meta_by_chunk_id


def retrieve_for_subclaim(
    stack: RetrievalStack, sub_claim: SubClaim, business_unit: str
) -> tuple[list[str], dict[str, float]]:
    """Drop-in replacement for stubs.retrieve_for_subclaim() with the same
    (chunk_ids, scores) return shape, so workflow.py's `retrieve` step
    needs only an import swap, not a rewrite.

    Thread-safety note: the business_unit filter is passed per call, via
    `as_retriever(filters=...)` on a dense retriever created inside this
    function. Nothing on the shared RetrievalStack is mutated, so the
    concurrent sub-claims of `retrieve` (num_workers=4) cannot observe
    each other's filters.

    Filter-coverage caveat: those filters reach the dense retriever ONLY.
    BM25Retriever does not filter on metadata, so it feeds RRF with
    candidates drawn from the whole corpus. Invisible in iteration 1 —
    one business_unit, no other filters — but as soon as
    doc_type/date-window filters or a second business_unit appear, the
    BM25 half of the fusion will smuggle filtered-out chunks past the
    filter. Fixing it needs the nodes filtered on the way into BM25 (a
    separate BM25 index per filter set) or post-filtering of the fused
    result. Open tech debt.

    The per-call objects (dense retriever + QueryFusionRetriever) are
    thin wiring over the shared index and models; the expensive parts —
    embeddings, Chroma connection, BM25 index, reranker weights — stay
    on the stack and are built once.
    """
    business_unit_filter = MetadataFilters(
        filters=[ExactMatchFilter(key="business_unit", value=business_unit)]
    )
    dense_retriever = stack.vector_index.as_retriever(
        similarity_top_k=FUSION_TOP_K, filters=business_unit_filter
    )
    fusion_retriever = QueryFusionRetriever(
        retrievers=[dense_retriever, stack.bm25_retriever],
        mode=FUSION_MODES.RECIPROCAL_RANK,
        similarity_top_k=FUSION_TOP_K,
        num_queries=1,  # no LLM query rewriting/expansion — keep retrieval deterministic (§3)
        # QueryFusionRetriever resolves an LLM in __init__ regardless of
        # num_queries, and llama-index's default is OpenAI. With num_queries=1
        # no query generation happens, so the LLM is never called — MockLLM is
        # passed explicitly to keep the OpenAI dependency out of the retrieval
        # path entirely (IDEA.md §3: no LLM in routing; §2: local only).
        llm=MockLLM(),
        use_async=False,
    )

    query_bundle = QueryBundle(query_str=sub_claim.text)
    fused_nodes = fusion_retriever.retrieve(query_bundle)
    reranked_nodes = stack.reranker.postprocess_nodes(fused_nodes, query_bundle)

    chunk_ids = [n.node.metadata["chunk_id"] for n in reranked_nodes]
    scores = {n.node.metadata["chunk_id"]: float(n.score) for n in reranked_nodes}
    return chunk_ids, scores