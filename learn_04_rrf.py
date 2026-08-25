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

q = "procedure for destroying storage devices"   # запрос, где BM25 промахнулся
qb = QueryBundle(q)
f = MetadataFilters(filters=[ExactMatchFilter(key="business_unit", value="ecommerce")])
dense = stack.vector_index.as_retriever(similarity_top_k=8, filters=f)

def ranks(label, hits):
    print(f"--- {label} ---")
    out = {}
    for i, n in enumerate(hits, 1):
        cid = n.node.metadata["chunk_id"]
        out[cid] = i
        print(f"  {i}. {cid:32s} {n.score:8.4f}   1/(60+{i}) = {1/(60+i):.4f}")
    return out

rd = ranks("dense", dense.retrieve(qb))
rb = ranks("bm25", stack.bm25_retriever.retrieve(qb))

print("--- ручной расчёт RRF ---")
manual = {}
for cid in set(rd) | set(rb):
    s = 0.0
    parts = []
    if cid in rd: s += 1/(60+rd[cid]); parts.append(f"dense#{rd[cid]}")
    if cid in rb: s += 1/(60+rb[cid]); parts.append(f"bm25#{rb[cid]}")
    manual[cid] = (s, "+".join(parts))
for cid, (s, p) in sorted(manual.items(), key=lambda x: -x[1][0]):
    print(f"  {s:.4f}  {cid:32s} {p}")

fusion = QueryFusionRetriever(retrievers=[dense, stack.bm25_retriever],
    mode=FUSION_MODES.RECIPROCAL_RANK, similarity_top_k=8,
    num_queries=1, use_async=False, llm=MockLLM())
print("--- фактический фьюжн ---")
for n in fusion.retrieve(qb):
    print(f"  {n.score:.4f}  {n.node.metadata['chunk_id']}")
