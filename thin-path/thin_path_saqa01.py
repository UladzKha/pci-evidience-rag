"""
Thin path — Step 2 of IDEA.md build order.

One question (SAQA-01, 4 sub-claims) end-to-end by the dumbest useful
method: real embedding retrieval over whole-document chunks, a checker
LLM, exact-match comparison against hand-labelled ground truth.

Deliberately NOT included here (by design, per IDEA.md §12):
  - The deterministic verification layer (chunk-in-index gate, date-window
    gate, empty-source gate, etc.). That is Step 4, and it must be
    hand-written / hand-reviewed by the human, not by an agent.
  - Any ground-truth label generation. Labels come only from the CSV you
    already filled in.

This script only proves the mechanical path works and prints the first
measured number. No ChromaDB, no BM25 fusion, no reranker yet — those are
Step 3 (Workflow) per the build order.

Retrieval AND the checker both go through Ollama (served locally at
http://localhost:11434) for this thin-path run — /api/embed for retrieval,
/api/chat for the checker. This is a deliberate, temporary shortcut to get
the first measured number fast. It does NOT satisfy IDEA.md §4.3: the
checker must eventually run through local HF transformers, because the
linear probe (Step 6, §6) needs hidden states that an API server never
exposes. Swap Checker back to HF transformers before Step 6.

---
Setup (run locally, where the GPUs live):

    pip install requests --upgrade
    ollama pull bge-m3          # if not already pulled
    ollama pull qwen3.8:27b     # if not already pulled

Expected layout (adjust paths via CLI flags if different):

    ./corpus/*.md                      <- the 20 evidence documents
    ./ground_truth_template.csv        <- your filled-in labels

Run:

    python thin_path_saqa01.py

Optional flags:

    --question-id SAQA-01   (default; comma-separated for several, e.g.
                              SAQA-01,SAQA-04,SAQA-13; "ALL" for everything)
    --top-k 3
    --embedding-model bge-m3            (must be pulled in Ollama already —
                                          `ollama list` to check)
    --generation-model qwen3.8:27b      (same — must be pulled already)
    --ollama-host http://localhost:11434

Note: which GPU Ollama uses for either model is controlled by Ollama
itself (env vars like CUDA_VISIBLE_DEVICES when `ollama serve` was
started), not by this script.
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ALLOWED_VERDICTS = {"MET", "NOT_MET", "NOT_APPLICABLE", "NEEDS_HUMAN"}

SYSTEM_PROMPT = """You are a PCI DSS compliance evidence checker.

You will be given ONE sub-claim and a small set of retrieved evidence
documents (each with a doc_id). Decide whether the sub-claim is supported.

Rules:
- You may only cite doc_ids that appear in the retrieved documents below.
  Never invent a doc_id.
- Do NOT quote document text in your rationale — summarize in your own
  words. The application resolves doc_ids to text, not the other way
  around.
- verdict must be exactly one of: MET, NOT_MET, NOT_APPLICABLE, NEEDS_HUMAN.
- If the evidence is ambiguous, stale, partial, or you are not confident,
  use NEEDS_HUMAN rather than guessing.
- If none of the retrieved documents are relevant, verdict should be
  NOT_MET (or NOT_APPLICABLE if the sub-claim plainly doesn't apply here)
  with an empty cited_doc_ids list.

Respond with ONLY a JSON object, no markdown fences, no other text:
{"verdict": "...", "cited_doc_ids": ["..."], "rationale": "..."}
"""


def load_corpus(corpus_dir: Path) -> dict[str, str]:
    docs = {}
    for path in sorted(corpus_dir.glob("*.md")):
        docs[path.stem] = path.read_text(encoding="utf-8")
    if not docs:
        sys.exit(f"No .md files found in {corpus_dir}")
    return docs


def load_ground_truth(csv_path: Path, question_id: str) -> list[dict]:
    with open(csv_path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if question_id != "ALL":
        wanted = {q.strip() for q in question_id.split(",")}
        rows = [r for r in rows if r["question_id"] in wanted]
    if not rows:
        sys.exit(f"No ground truth rows found for question_id={question_id}")
    return rows


class Embedder:
    """
    Calls Ollama's /api/embed endpoint for a model already pulled locally
    (e.g. `ollama pull bge-m3`). Ollama returns L2-normalized vectors, so
    downstream cosine similarity is a plain dot product — same contract
    the rest of the script already expected from sentence-transformers.
    """

    def __init__(self, model_name: str, host: str):
        self.model_name = model_name
        self.host = host.rstrip("/")
        self._check_model_available()

    def _check_model_available(self):
        import requests

        try:
            resp = requests.get(f"{self.host}/api/tags", timeout=5)
            resp.raise_for_status()
        except requests.exceptions.ConnectionError as e:
            sys.exit(
                f"Could not reach Ollama at {self.host} — is `ollama serve` running? ({e})"
            )
        names = {m["name"] for m in resp.json().get("models", [])}
        # Ollama tags include ":latest" etc.; accept exact match or bare-name prefix match.
        if self.model_name not in names and not any(
            n.split(":")[0] == self.model_name for n in names
        ):
            sys.exit(
                f"Model '{self.model_name}' not found in Ollama. "
                f"Available: {sorted(names) or '(none)'}. "
                f"Try: ollama pull {self.model_name}"
            )

    def encode(self, texts: list[str]):
        import numpy as np
        import requests

        resp = requests.post(
            f"{self.host}/api/embed",
            json={"model": self.model_name, "input": texts},
            timeout=120,
        )
        resp.raise_for_status()
        embeddings = resp.json()["embeddings"]
        return np.array(embeddings, dtype=np.float32)


def retrieve(query: str, doc_ids: list[str], doc_embeddings, embedder: Embedder, top_k: int):
    import numpy as np

    query_emb = embedder.encode([query])[0]
    scores = doc_embeddings @ query_emb  # cosine sim, since normalized
    ranked = np.argsort(-scores)[:top_k]
    return [(doc_ids[i], float(scores[i])) for i in ranked]


class Checker:
    """
    TEMPORARY shortcut for the thin path: calls Ollama's /api/chat endpoint
    instead of loading the model via HF transformers.

    This does NOT expose hidden states. IDEA.md §4.3 specifically requires
    HF transformers for the checker because the linear probe (Step 6, §6)
    needs hidden states from the last third of layers, mean-pooled over the
    verdict tokens — an API server (Ollama, vLLM, anything) only returns
    finished text, never those activations. This is fine for getting a
    first number now; the checker must move to a local HF-loaded model
    before Step 6 becomes relevant.
    """

    def __init__(self, model_name: str, host: str):
        self.model_name = model_name
        self.host = host.rstrip("/")

    def run(self, sub_claim_text: str, retrieved_docs: dict[str, str]) -> str:
        import requests

        evidence_block = "\n\n".join(
            f"[doc_id: {doc_id}]\n{text}" for doc_id, text in retrieved_docs.items()
        )
        user_prompt = f"Sub-claim:\n{sub_claim_text}\n\nRetrieved documents:\n{evidence_block}"

        resp = requests.post(
            f"{self.host}/api/chat",
            json={
                "model": self.model_name,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "options": {"temperature": 0},  # per IDEA.md §4.2
            },
            timeout=180,
        )
        resp.raise_for_status()
        return resp.json()["message"]["content"]


def parse_response(raw_text: str, retrieved_ids: set[str]) -> dict:
    """
    Schema/parsing hygiene only — NOT the deterministic verifier from §4.2.
    Anything that doesn't parse cleanly is downgraded to NEEDS_HUMAN so a
    malformed generation can never silently pass as MET.
    """
    cleaned = re.sub(r"^```(json)?|```$", "", raw_text.strip(), flags=re.MULTILINE).strip()
    try:
        parsed = json.loads(cleaned)
        verdict = parsed.get("verdict")
        cited = parsed.get("cited_doc_ids", [])
        rationale = parsed.get("rationale", "")

        if verdict not in ALLOWED_VERDICTS:
            raise ValueError(f"verdict '{verdict}' not in allowed set")
        if not isinstance(cited, list) or not all(isinstance(c, str) for c in cited):
            raise ValueError("cited_doc_ids must be a list of strings")

        return {
            "verdict": verdict,
            "cited_doc_ids": cited,
            "rationale": rationale,
            "parse_ok": True,
        }
    except Exception as e:
        return {
            "verdict": "NEEDS_HUMAN",
            "cited_doc_ids": [],
            "rationale": f"unparseable/invalid model output: {e}",
            "parse_ok": False,
            "raw": raw_text,
        }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus-dir", type=Path, default=Path("corpus"))
    ap.add_argument("--ground-truth-csv", type=Path, default=Path("ground_truth_template.csv"))
    ap.add_argument("--question-id", type=str, default="SAQA-01")
    ap.add_argument("--top-k", type=int, default=3)
    ap.add_argument("--embedding-model", type=str, default="bge-m3")
    ap.add_argument("--ollama-host", type=str, default="http://localhost:11434")
    ap.add_argument("--generation-model", type=str, default="qwen3.8:27b")
    args = ap.parse_args()

    docs = load_corpus(args.corpus_dir)
    doc_ids = list(docs.keys())
    gt_rows = load_ground_truth(args.ground_truth_csv, args.question_id)

    print(f"Loaded {len(docs)} corpus docs, {len(gt_rows)} ground-truth sub-claims.\n")

    print(f"Checking embedding model {args.embedding_model} on Ollama ({args.ollama_host}) ...")
    embedder = Embedder(args.embedding_model, args.ollama_host)
    doc_embeddings = embedder.encode([docs[d] for d in doc_ids])

    print(f"Checking generation model {args.generation_model} on Ollama ({args.ollama_host}) ...")
    checker = Checker(args.generation_model, args.ollama_host)

    results = []
    for row in gt_rows:
        sub_claim_id = row["sub_claim_id"]
        sub_claim_text = row["sub_claim_text"]
        truth_verdict = row["reviewer_verdict"]

        retrieved = retrieve(sub_claim_text, doc_ids, doc_embeddings, embedder, args.top_k)
        retrieved_ids = [doc_id for doc_id, _score in retrieved]
        retrieved_docs = {doc_id: docs[doc_id] for doc_id in retrieved_ids}

        raw = checker.run(sub_claim_text, retrieved_docs)
        parsed = parse_response(raw, set(retrieved_ids))

        results.append(
            {
                "sub_claim_id": sub_claim_id,
                "truth_verdict": truth_verdict,
                "truth_sources": row["reviewer_source_doc_ids"],
                "predicted_verdict": parsed["verdict"],
                "predicted_sources": parsed["cited_doc_ids"],
                "rationale": parsed["rationale"],
                "retrieved_ids": retrieved_ids,
                "match": parsed["verdict"] == truth_verdict,
                "false_green": parsed["verdict"] == "MET" and truth_verdict != "MET",
                "parse_ok": parsed["parse_ok"],
            }
        )

    # --- report ---
    print("\n" + "=" * 130)
    print(f"{'sub_claim_id':<35} {'truth':<15} {'predicted':<15} {'match':<7} {'truth_sources':<28} {'cited_sources'}")
    print("=" * 130)
    for r in results:
        print(
            f"{r['sub_claim_id']:<35} {r['truth_verdict']:<15} {r['predicted_verdict']:<15} "
            f"{'YES' if r['match'] else 'no':<7} {r['truth_sources']:<28} {r['predicted_sources']}"
        )
        print(f"{'':<35} retrieved: {r['retrieved_ids']}")

    n = len(results)
    n_match = sum(r["match"] for r in results)
    n_false_green = sum(r["false_green"] for r in results)
    n_parse_fail = sum(not r["parse_ok"] for r in results)

    print("\n--- first measured number ---")
    print(f"Exact-match accuracy: {n_match}/{n} ({100*n_match/n:.0f}%)")
    print(f"False-green count:    {n_false_green}/{n}  <- headline metric, per IDEA.md §11")
    print(f"Parse failures:       {n_parse_fail}/{n}")

    if n > 4:
        print("\n--- accuracy by truth verdict ---")
        from collections import defaultdict

        by_truth = defaultdict(list)
        for r in results:
            by_truth[r["truth_verdict"]].append(r["match"])
        for verdict in ALLOWED_VERDICTS:
            if verdict in by_truth:
                matches = by_truth[verdict]
                print(f"{verdict:<16} {sum(matches)}/{len(matches)}")

    if any(not r["parse_ok"] for r in results):
        print("\nParse failures were forced to NEEDS_HUMAN, not silently accepted.")

    mismatches = [r for r in results if not r["match"]]
    if mismatches:
        print("\n--- mismatches: model rationale ---")
        for r in mismatches:
            print(f"\n{r['sub_claim_id']}  (truth={r['truth_verdict']}, predicted={r['predicted_verdict']})")
            print(f"  {r['rationale']}")


if __name__ == "__main__":
    main()