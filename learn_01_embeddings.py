from llama_index.embeddings.ollama import OllamaEmbedding

em = OllamaEmbedding(model_name="bge-m3:latest", base_url="http://localhost:11434")

v = em.get_text_embedding("media disposal procedure")
print("длина вектора:", len(v))
print("первые 8 чисел:", [round(x, 4) for x in v[:8]])

import math
print("длина (норма):", round(math.sqrt(sum(x*x for x in v)), 4))
