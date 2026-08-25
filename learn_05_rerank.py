from sentence_transformers import CrossEncoder
from pathlib import Path

m = CrossEncoder("BAAI/bge-reranker-v2-m3")
docs = {p.stem: p.read_text() for p in Path("data/corpus").glob("*.md")}

queries = [
    "procedure for destroying storage devices",
    "secure wiping of decommissioned hard drives",
    "Media containing cardholder data is destroyed when no longer needed",
]
targets = ["MEDIA-DISPOSAL-2021", "DEVICE-INV-2026", "PHYSEC-POL-2022", "PENTEST-2025-018"]

for q in queries:
    print(f"\n=== {q}")
    pairs = [(q, docs[t]) for t in targets]
    for t, s in sorted(zip(targets, m.predict(pairs)), key=lambda x: -x[1]):
        print(f"  {s:.4f}  {t}")
