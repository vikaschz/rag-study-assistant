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

For a steady quiz demo, start with `uvicorn app.main:app --workers 1`. Use `uvicorn app.main:app --reload` for development. Uvicorn treats reload and an explicit worker count as separate modes, so use these commands in place of `uvicorn app.main:app --reload --workers 1`. One worker keeps quiz generation and submission in the same memory. Attempts expire after 30 minutes, and a backend restart clears them. [Uvicorn settings](https://uvicorn.dev/settings/#production)

Set `CORS_ORIGINS` to a comma-separated list of frontend origins, including their schemes and ports. The default permits Vite at `http://localhost:5173` and `http://127.0.0.1:5173`. Login permits 12 requests per client IP per minute, and registration permits 8. These limits are held in each backend process.

## Try Gemini for Short summaries

Create a key in [Google AI Studio](https://aistudio.google.com/apikey) and set it in the local `backend/.env` file. Restart the backend, then select **Short** in the summary tab. A blank key selects Groq. `GEMINI_MODEL` defaults to `gemini-3.1-flash-lite`. [Gemini pricing and free-tier data use](https://aistudio.google.com/docs/pricing#gemini-3.1-flash-lite)

```dotenv
GEMINI_API_KEY=your_key_here
GEMINI_MODEL=gemini-3.1-flash-lite
```

## Manual demo verification

Use a demo account and create a project with three files whose contents you can verify. Use a text-based PDF of 15–20 pages, a DOCX with headings and at least one table, and a PPTX with multiple text slides. Use a processed source with enough material to generate quiz questions.

1. Upload each file and wait for **Ready**. Inspect the extracted text and page counts. Compare two PDF pages and two PPTX slides against the originals. For a DOCX, compare the headings and table text against extracted page 1, which groups the document text.
2. Ask a factual question with a known answer for each file, then ask a follow-up and an unrelated question. Check the claims, citations and insufficient-content response. Open the cited pages and compare the excerpts with the extracted text.
3. Generate a Short, Detailed, and Key Points summary for each file. Check at least one claim and its citation in each format.
4. Generate and submit a quiz for each file. Compare a correct answer, an explanation, and its supporting page or slide with the source. Verify the score with known right and wrong answers.
5. Generate a 2-, 5-, and 10-mark exam answer for each file. Check citations, excerpts and whether the detail fits the mark count.
6. Record the filename, feature, result, and any citation mismatch for each run. If Groq returns 429, record the time, response status, any `Retry-After` value, the retry attempts and delays in the backend logs, and the final outcome. Keep API keys and document contents out of the verification log.

## Email verification for password registration

Run `alembic upgrade head` from `backend/` before accepting new registrations.
Set these values in `backend/.env` and restart FastAPI.

```dotenv
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=your-google-app-password
SMTP_FROM_EMAIL=your-email@gmail.com
```

Use a [Google app password](https://support.google.com/accounts/answer/185833) with 2-Step Verification enabled.
Keep the credentials on the backend. SMTP uses STARTTLS. Missing or rejected credentials
cause a 503 response and roll back the send. Existing password login and Google Sign-In
do not require SMTP.

The browser retains the registration ID while the user enters the emailed code.
Each code expires after five minutes and allows five attempts. Resending after 60 seconds
replaces the code. After expiration, start registration again. Registration, resend and
verification requests remove expired pending rows. IP limits apply per API worker.
The database enforces cooldowns and attempt counts across workers.

## Endpoints

- `POST /api/auth/register` accepts `name`, `email` and `password`. Existing clients may supply `username` instead of `name`. HTTP 202 returns `registration_id`, `expires_in` and `resend_in` in seconds for the timers.
- `POST /api/auth/register/resend` accepts `registration_id` and returns updated timers.
- `POST /api/auth/register/verify` accepts `registration_id` and a six-digit `otp` string. Successful verification creates the user and returns the application bearer token.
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
