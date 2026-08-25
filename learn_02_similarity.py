from llama_index.embeddings.ollama import OllamaEmbedding

em = OllamaEmbedding(model_name="bge-m3:latest", base_url="http://localhost:11434")

def sim(a, b):
    va, vb = em.get_text_embedding(a), em.get_text_embedding(b)
    return sum(x*y for x, y in zip(va, vb))

q = "media disposal procedure"
for other in [
    "media disposal procedure",
    "secure wiping of decommissioned hard drives",
    "procedure for destroying storage devices",
    "badge access to the office building",
    "рецепт борща",
]:
    print(f"{sim(q, other):.4f}  {other}")
