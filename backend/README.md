# Study Assistant Backend

FastAPI backend for accounts, private study projects, document management, page-preserving text extraction, and semantic search. It uses SQLAlchemy 2, PostgreSQL, Alembic, Argon2, and JWT bearer access tokens.

## Requirements and setup

- Python 3.11 or newer
- PostgreSQL 14 or newer

From this directory, create and activate a virtual environment, then install the root-level requirements:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r ..\requirements.txt
```

Create a PostgreSQL database and role using your local PostgreSQL tools. For example, from `psql` as an administrator:

```sql
CREATE ROLE study_assistant WITH LOGIN PASSWORD 'choose-a-local-password';
CREATE DATABASE study_assistant OWNER study_assistant;
```

The example environment file is at the repository root. If `backend/.env` does not already exist, copy `..\.env.example` to `.env` from this directory; otherwise edit the existing file without replacing it. Set `DATABASE_URL` to a SQLAlchemy Psycopg URL such as `postgresql+psycopg://study_assistant:choose-a-local-password@localhost:5432/study_assistant`. Generate a unique `JWT_SECRET_KEY` for this environment; do not use the test key or commit `.env`. Keep `JWT_ALGORITHM=HS256`, set token lifetime as desired, and configure comma-separated `CORS_ORIGINS` if the client origin differs from the example.

## Database migrations

Run Alembic from `backend/` with the virtual environment active and `.env` configured:

```powershell
alembic upgrade head
```

To create a future migration after changing SQLAlchemy models:

```powershell
alembic revision --autogenerate -m "describe schema change"
```

Review generated revisions before applying them. Migrations create the schema; the application does not call `create_all()` at startup.

## Start the API

```powershell
uvicorn app.main:app --reload
```

The interactive API documentation is at `http://127.0.0.1:8000/docs`; health check is `GET /health`.

For a quiz demo, start with `uvicorn app.main:app --workers 1`. Quiz attempts live in that worker's memory for 30 minutes, and restarting the backend clears them. Use the existing Groq configuration and select a processed document with extractable text. Extracted text is sent to Groq for question generation and review.

## Endpoints

- `POST /api/auth/register` — JSON `{ "username", "email", "password" }`; returns public user fields.
- `POST /api/auth/login` — JSON `{ "email", "password" }`; returns a bearer token.
- `GET /api/auth/me` — current authenticated user.
- `POST /api/projects/` — create a project `{ "name", "description"? }`.
- `GET /api/projects/` — list the current user's projects.
- `GET /api/projects/{project_id}` — read an owned project; other users' projects return 404.
- `DELETE /api/projects/{project_id}` — delete an owned project; other users' projects return 404.
- `POST /api/projects/{project_id}/documents/` — upload, extract, and index a PDF, DOCX, PPTX, or TXT document.
- `GET /api/projects/{project_id}/documents/` — list owned project documents with processing status and any error.
- `GET /api/documents/{document_id}` — read owned document metadata.
- `GET /api/documents/{document_id}/pages/` — read extracted text by 1-based PDF page or PPTX slide number.
- `DELETE /api/documents/{document_id}` — delete an owned document, its stored file, and its indexed text.
- `POST /api/projects/{project_id}/search` — return ranked chunks with the source filename and page number.
- `POST /api/documents/{document_id}/quiz` — create a 3–8 question quiz with `type` set to `mcq`, `short_answer`, or `mixed`; `question_count` defaults to 5.
- `GET /api/quizzes/{quiz_id}` — return the owner's active questions or submitted results while the attempt is valid.
- `POST /api/quizzes/{quiz_id}/submit` — score multiple-choice responses and reveal explanations, guided short-answer review, and source citations.

Project, document, and `/api/auth/me` routes require `Authorization: Bearer <access_token>`. Registration returns 409 for duplicate username or email; login returns 401 for invalid credentials.

Uploads are limited by `MAX_UPLOAD_SIZE_MB` (20 MB by default). Extracted content is stored as one `document_pages` row per logical page and uploads remain under `backend/storage/`. Uploads complete synchronously after indexing succeeds. On failure, the response includes a `processing_error` that identifies the failed stage. The original stays on disk, and successfully saved pages remain available through the pages endpoint.

PDF page numbers and PPTX slide numbers are preserved starting at 1. DOCX and TXT documents are represented as one logical page. DOCX paragraphs and table cells are extracted; TXT is decoded as UTF-8 with optional BOM and its line breaks are preserved. PDFs without selectable text, including scanned PDFs, are marked failed; OCR is not included.

Apply the Phase 4 schema with `alembic upgrade head` from `backend/` after installing dependencies. Backfill existing extracted documents using the command below. Re-upload files that predate page extraction to generate page records.

## Semantic search

The default Sentence Transformers model is [all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2). It runs on CPU and produces 384-dimensional embeddings. The first indexing operation loads and downloads the model if needed. Later operations reuse the in-process model and the Hugging Face disk cache. Set `EMBEDDING_MODEL` to a compatible model ID or an absolute path to a local model snapshot. The model must support a fast tokenizer with character offsets.

The defaults are 200 content tokens per chunk, 30 tokens of overlap, a 20-token target minimum, and an embedding batch size of 32. Set `CHUNK_SIZE`, `CHUNK_OVERLAP`, `MIN_CHUNK_SIZE`, and `EMBEDDING_BATCH_SIZE` in `.env` to change them. Short pages can form a single chunk. Every chunk belongs to one page and carries half-open character offsets into the extracted page text.

PostgreSQL stores chunk text, source metadata, and FAISS IDs. Each project has an `IndexIDMap2(IndexFlatIP)` index. Inner product over normalized vectors gives cosine similarity. Index files default to `backend/storage/vectors/`; set `VECTOR_STORAGE_PATH` to use a different directory. All API workers and maintenance commands for a database should share the same vector storage directory so their project locks and index revisions stay coordinated. Keep that directory writable by the application and private to trusted operators.

Send a bearer token and a JSON body. Queries must contain 1–512 characters after trimming and fit the model's input limit when a project has searchable text. The optional `top_k` defaults to 5 and accepts integers from 1 through 25.

```powershell
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/projects/$projectId/search" `
  -Headers @{ Authorization = "Bearer $token" } -ContentType 'application/json' `
  -Body '{"query":"What is machine learning?","top_k":5}'
```

Results include `chunk_id`, `document_id`, `document_name`, `page_number`, `chunk_text`, and `similarity_score`, ordered by descending similarity. Projects with no indexed chunks return an empty results array.

Search automatically rebuilds missing, corrupt, or outdated indexes from PostgreSQL. To rebuild explicitly, run from `backend/`:

```powershell
python -m app.rebuild_vectors $projectId
```

To index previously extracted documents, including uploads that failed after their pages were saved, run:

```powershell
python -m app.rebuild_vectors $projectId --backfill
```

Rebuilding re-embeds stored chunk text. Chunk settings apply when new chunks are generated. Use consistent model settings across workers, and rebuild if you replace a local snapshot at the same path. MiniLM is English-oriented, and reindexing a large project can take time on CPU.

## Tests

The pytest suite uses an isolated SQLite database, the real FAISS library, a fake embedding model, and temporary upload and vector directories. Run from `backend/`:

```powershell
python -m pytest tests
```
