# rag-study-assistant
AI-powered study assistant using RAG with page-level citations, document summarization, quiz generation, and cloud/local LLM support.

Phase 4 adds project-scoped semantic search with filename and page citations. See the [backend README](backend/README.md) for setup, migrations, search usage, and index recovery.

The frontend keeps the access token in `localStorage` for this Phase 1 implementation. This is vulnerable to token theft if a cross-site scripting (XSS) flaw is introduced; production deployments should use a security-reviewed authentication design, such as secure, HTTP-only cookies.
