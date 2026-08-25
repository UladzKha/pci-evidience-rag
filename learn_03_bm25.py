from pathlib import Path
from llama_index.core import QueryBundle
from step3_workflow.ingestion import load_corpus_nodes
from llama_index.retrievers.bm25 import BM25Retriever

nodes = load_corpus_nodes(Path("data/corpus"))
r = BM25Retriever.from_defaults(nodes=nodes, similarity_top_k=5)

for q in ["media disposal procedure",
          "secure wiping of decommissioned hard drives",
          "procedure for destroying storage devices"]:
    print(f"\n=== {q}")
    for n in r.retrieve(QueryBundle(q)):
        print(f"  {n.score:7.4f}  {n.node.metadata['chunk_id']}")
