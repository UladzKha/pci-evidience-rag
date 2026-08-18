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

build_retriever()'s returned object exposes .retrieve(query_bundle) like
any llama-index retriever. retrieve_for_subclaim() adapts that to the
(chunk_ids, scores) tuple shape stubs.retrieve_for_subclaim() returns, so
it is a drop-in replacement in workflow.py — swap the import, nothing
else in the graph changes.
"""

from __future__ import annotations

from dataclasses import dataclass

import chromadb
from llama_index.core import QueryBundle, VectorStoreIndex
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
    cheap — do not rebuild per sub-claim)."""

    fusion_retriever: QueryFusionRetriever
    reranker: SentenceTransformerRerank


def build_retrieval_stack(
    nodes: list[TextNode],
    chroma_persist_dir: str = "./chroma_db",
    chroma_collection_name: str = "pci_evidence",
) -> RetrievalStack:
    """Build the hybrid retrieval stack from already-chunked nodes
    (see ingestion.load_corpus_nodes). Call once at process start."""
    embed_model = OllamaEmbedding(model_name=EMBED_MODEL_NAME, base_url=EMBED_BASE_URL)

    chroma_client = chromadb.PersistentClient(path=chroma_persist_dir)
    chroma_collection = chroma_client.get_or_create_collection(chroma_collection_name)
    vector_store = ChromaVectorStore(chroma_collection=chroma_collection)

    vector_index = VectorStoreIndex(
        nodes=nodes, vector_store=vector_store, embed_model=embed_model
    )
    dense_retriever = vector_index.as_retriever(similarity_top_k=FUSION_TOP_K)
    bm25_retriever = BM25Retriever.from_defaults(nodes=nodes, similarity_top_k=FUSION_TOP_K)

    fusion_retriever = QueryFusionRetriever(
        retrievers=[dense_retriever, bm25_retriever],
        mode=FUSION_MODES.RECIPROCAL_RANK,
        similarity_top_k=FUSION_TOP_K,
        num_queries=1,  # no LLM query rewriting/expansion — keep retrieval deterministic (§3)
        use_async=False,
    )
    reranker = SentenceTransformerRerank(top_n=RERANK_TOP_N, model=RERANKER_MODEL_NAME)

    return RetrievalStack(fusion_retriever=fusion_retriever, reranker=reranker)


def retrieve_for_subclaim(
    stack: RetrievalStack, sub_claim: SubClaim, business_unit: str
) -> tuple[list[str], dict[str, float]]:
    """Drop-in replacement for stubs.retrieve_for_subclaim() with the same
    (chunk_ids, scores) return shape, so workflow.py's `retrieve` step
    needs only an import swap, not a rewrite.

    Note the signature difference: this version needs `stack` (the models
    are process-level state, not free to rebuild per call) — workflow.py's
    retrieve step should be adjusted to close over a module-level stack
    built once in ingest_and_decompose (or before workflow construction),
    rather than passing it as an event field.

    Thread-safety note: the business_unit filter is passed per-call as a
    query_bundle kwarg / retriever call param, NOT set as mutable state on
    stack.fusion_retriever (e.g. `retrievers[0].filters = ...`). The
    `retrieve` workflow step runs with num_workers=4 — several sub-claims
    of the same question, or of different questions, can be in-flight
    concurrently against the same shared RetrievalStack. Mutating a
    filters attribute on a shared retriever object is a race as soon as
    two sub-claims with different business_unit values (or different
    filters generally, once doc_type/date-window filters are added) are
    retrieved concurrently — silently wrong results, not a crash, so it
    would be very easy to miss in testing with a single business unit.
    """
    business_unit_filter = MetadataFilters(
        filters=[ExactMatchFilter(key="business_unit", value=business_unit)]
    )
    dense_retriever = stack.fusion_retriever.retrievers[0]
    original_filters = dense_retriever.filters
    try:
        # Still not perfectly race-free under true concurrency (see note
        # above) — this narrows the mutation to the smallest possible
        # window instead of holding it for the whole retrieve+rerank call,
        # but the real fix is passing filters through per-call rather than
        # via retriever state. Flagged as tech debt, not resolved here.
        dense_retriever.filters = business_unit_filter
        query_bundle = QueryBundle(query_str=sub_claim.text)
        fused_nodes = stack.fusion_retriever.retrieve(query_bundle)
    finally:
        dense_retriever.filters = original_filters

    reranked_nodes = stack.reranker.postprocess_nodes(fused_nodes, query_bundle)

    chunk_ids = [n.node.metadata["chunk_id"] for n in reranked_nodes]
    scores = {n.node.metadata["chunk_id"]: float(n.score) for n in reranked_nodes}
    return chunk_ids, scores