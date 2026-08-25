from pathlib import Path
from llama_index.core import QueryBundle
from llama_index.core.vector_stores import ExactMatchFilter, MetadataFilters
from llama_index.core.retrievers import QueryFusionRetriever
from llama_index.core.retrievers.fusion_retriever import FUSION_MODES
from llama_index.core.llms import MockLLM
from step3_workflow.ingestion import load_corpus_nodes
from step3_workflow.retrieval import build_retrieval_stack

nodes = load_corpus_nodes(Path("data/corpus"))
stack = build_retrieval_stack(nodes)

qb = QueryBundle("Media containing cardholder data is destroyed when no longer needed")
f = MetadataFilters(filters=[ExactMatchFilter(key="business_unit", value="ecommerce")])
dense = stack.vector_index.as_retriever(similarity_top_k=8, filters=f)

def show(label, hits):
    print(f"--- {label} ---")
    for n in hits:
        print(f"  {n.node.metadata['chunk_id']}  {n.score:.4f}")

show("dense", dense.retrieve(qb))
show("bm25", stack.bm25_retriever.retrieve(qb))

fusion = QueryFusionRetriever(
    retrievers=[dense, stack.bm25_retriever],
    mode=FUSION_MODES.RECIPROCAL_RANK, similarity_top_k=8,
    num_queries=1, use_async=False, llm=MockLLM(),
)
show("fused", fusion.retrieve(qb))