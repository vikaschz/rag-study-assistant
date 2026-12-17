# SQL joins retrieval evaluation

24 questions, 4 chunks. Embeddings `sentence-transformers/all-MiniLM-L6-v2`. Chunk size/overlap/minimum 200/30/20. Cosine floor 0.25, RRF k=60, duplicate ratio 0.85. Reranker `cross-encoder/ms-marco-MiniLM-L-6-v2`. Candidate depth 20.
Generation disabled. Citation accuracy unmeasured.

| Method | Hit@1 | Hit@3 | Hit@5 | Hit@K (8) | Citation page accuracy |
|---|---:|---:|---:|---:|---:|
| Vector-only | 58.3% | 91.7% | 95.8% | 95.8% | — |
| Hybrid | 70.8% | 100.0% | 100.0% | 100.0% | — |
| Hybrid + reranking | 87.5% | 100.0% | 100.0% | 100.0% | — |

This three-page example tests page retrieval only. High Hit@K on a tiny corpus does not establish answer quality or performance on larger projects.
