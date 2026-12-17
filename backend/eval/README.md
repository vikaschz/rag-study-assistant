# Retrieval benchmark

Run `..\venv\Scripts\python.exe -m eval.compare` from the backend directory with the app environment configured.
The script reads `../../output/pdf/SQL-Joins.pdf` relative to this README, builds an isolated in-memory
FAISS index and runs the same questions through all three configurations. It loads the optional reranker
only for method C and may download model weights. An unavailable model leaves C unmeasured.
No project database or upload is modified. Results overwrite `results.md`.

The 24 questions were checked against the three rendered pages of the handout. Expected page ranges
are inclusive, with the worked example or comparison page as the target. Hit at depth N is the fraction
of queries with a matching filename and page among the first N unique results. This measures retrieval,
not whether an answer is supported.

Add `--generate` to call the configured chat provider on the retrieved chunks for each method.
This transmits the sample questions and text and uses provider quota for up to 72 answers plus repairs.
The comparison isolates retrieval and omits chat history and expanded page context. Citation accuracy
is the fraction of actually cited source IDs across answers matching the expected filename and page range.
Uncited results and abstentions do not enter that denominator. A dash indicates no measured citations.
The expected answer is for manual review only.
