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

## Generation providers

Set these variables in `backend/.env` and restart the backend after edits. Keep keys out of frontend files and `VITE_*` variables. Existing global configurations and the original `SHORT_SUMMARY_PROVIDER` override continue to work. The app never switches providers on failure.

### Global settings

Choose `LLM_PROVIDER=groq` (default), `gemini` or `ollama`. Configure only the providers you use.

| Provider | Model | Key |
| --- | --- | --- |
| Groq | `GROQ_MODEL` defaults to `openai/gpt-oss-120b` | `GROQ_API_KEY` |
| Gemini | `GEMINI_MODEL` defaults to `gemini-3.1-flash-lite` | `GEMINI_API_KEY` |
| Ollama | Set `OLLAMA_MODEL` to an installed model with JSON schema support. Run Ollama at `http://127.0.0.1:11434`. | No key is sent. |

### Optional task settings

| Task | Provider | Model | Key |
| --- | --- | --- | --- |
| Chat, follow-ups and RAG | `CHAT_PROVIDER` | `CHAT_MODEL` | `CHAT_API_KEY` |
| Quiz drafts and review | `QUIZ_PROVIDER` | `QUIZ_MODEL` | `QUIZ_API_KEY` |
| All summary modes | `SUMMARY_PROVIDER` | `SUMMARY_MODEL` | `SUMMARY_API_KEY` |
| Short | `SHORT_SUMMARY_PROVIDER` | `SHORT_SUMMARY_MODEL` | `SHORT_SUMMARY_API_KEY` |
| Key points | `KEY_POINTS_SUMMARY_PROVIDER` | `KEY_POINTS_SUMMARY_MODEL` | `KEY_POINTS_SUMMARY_API_KEY` |
| Detailed, including resumed groups | `DETAILED_SUMMARY_PROVIDER` | `DETAILED_SUMMARY_MODEL` | `DETAILED_SUMMARY_API_KEY` |
| Exam tool for 2, 5 and 10 marks | `EXAM_PROVIDER` | `EXAM_MODEL` | `EXAM_API_KEY` |

Blank and omitted task settings inherit independently. A summary mode first inherits from `SUMMARY_*`, then the global settings. Other tasks inherit directly from the global settings. A model or key override alone does not select a provider. When a summary mode changes providers, it skips the parent model and key and uses the selected provider's defaults unless that mode sets its own values. A missing cloud credential produces a configuration error. A mark-based prompt typed in chat still uses the chat settings.

For example, the following setup uses Groq for chat, quizzes, key points and exam answers, Gemini for short summaries and a local model for detailed notes. Fill the blank cloud keys privately and replace the local model placeholder. Leave `QUIZ_API_KEY` blank to reuse `GROQ_API_KEY`.

```dotenv
LLM_PROVIDER=groq
GROQ_MODEL=openai/gpt-oss-120b
GROQ_API_KEY=
QUIZ_API_KEY=
SHORT_SUMMARY_PROVIDER=gemini
GEMINI_API_KEY=
DETAILED_SUMMARY_PROVIDER=ollama
OLLAMA_MODEL=your-installed-model
```

### Shared Groq quota

All Groq tasks and keys use one first-in, first-out queue per worker. **Multiple keys in one Groq organization do not multiply its quota.** Even keys from different organizations share this local queue. Gemini and Ollama bypass it. Defaults are one simultaneous call (`GROQ_MAX_CONCURRENCY`), ten starts per rolling minute (`GROQ_RPM`), and 8,000 tokens per minute (`GROQ_TPM`). Set these to suit the selected account. The queue reserves an estimate of serialized input plus the output ceiling, then reconciles reported usage and remaining tokens. The [Groq header reference](https://console.groq.com/docs/rate-limits#rate-limit-headers) distinguishes daily request counts from per-minute tokens.

Each batch releases capacity before the next call. A retryable Groq 429 pauses new starts across all features, including retries. Backoff starts at 0.5 seconds, doubles and adds jitter, respecting Retry-After and exhausted quota reset times. Each completion gets at most three attempts including the original. Transient server errors get at most one retry. Oversized requests, transport errors and timeouts are never replayed unchanged. If a known wait exceeds the remaining completion budget, the API returns 429 with a retry delay. Separate workers and other applications do not share this queue.

Use one worker for in-memory quiz attempts and progress. Pass an optional UUID in `X-Generation-ID` on chat, summary, quiz and exam answer POSTs. Poll `GET /api/generation/{generation_id}` as the same authenticated user for the current stage. Concurrent duplicate IDs are rejected. A retry of the same active quiz ID and parameters returns the existing attempt. The UI reuses completed summaries when switching formats within the same open document panel.

Run `..\venv\Scripts\python.exe benchmark_generation.py` from `backend` for a live Groq comparison on synthetic material. This script explicitly uses Groq and consumes quota regardless of the application's provider setting. It bypasses retrieval and prints the generated answers and per-operation seconds, HTTP call counts and completion tokens for inspection.

## Detailed summary recovery

The document panel requests one source group at a time with `{"format":"detailed","start_segment":0}`. Each POST rechecks access and reads the current document. A partial response includes verified sections, `total_segments` and a `next_segment` position to send as the next start. Omitting the position preserves the original full-document API. The panel keeps completed groups in memory until it closes. After an interruption, **Resume summary** continues from the first unfinished group. Reloading or closing the panel clears this progress.

When a provider rejects the structured output or truncates it, the detailed path can rebuild the affected group using smaller inputs. Groq recovery uses JSON mode with local schema and evidence checks. It never uses a different provider. Rate limits and service outages stay under the shared provider retry policy.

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

PDF page numbers and PPTX slide numbers are preserved starting at 1. DOCX headings and paragraph boundaries divide virtual sections. TXT uses sections of up to 2,800 characters. DOCX paragraphs and table cells are extracted; TXT is decoded as UTF-8 with optional BOM and its line breaks are preserved. PDFs without selectable text, including scanned PDFs, are marked failed; OCR is not included.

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


## Scoped chat and hybrid retrieval

Omit `document_ids` to query the entire owned project. A nonempty UUID list restricts both rankings.
An empty list is rejected with HTTP 422. Search and chat expose half-open Unicode code point offsets
`[start_char, end_char)` in the exact stored page, slide or virtual section content. Chat history
created before this change may have no offsets. A changed excerpt is never highlighted by guesswork.

Install the root requirements, then run once per project from `backend` with the server idle.
Use a backed-up database and retain the original uploads.

```powershell
..\venv\Scripts\python.exe -m app.rebuild_vectors PROJECT_UUID --reprocess
```

This replaces pages and chunks for completed documents under the project lock, preserves associations,
skips unfinished/failed uploads, reports failures by UUID and exits nonzero on failure. Each successful
document commits separately. Reprocessing is safe to repeat. Previously saved section numbers may be
stale. Run this after changing extraction, tokenizer or chunk settings. For embedding-only rebuilds
with compatible chunk sizes omit `--reprocess`. Revision and model checks reject incompatible FAISS files
and rebuild on demand. No startup batch job is needed.

Optional backend environment settings and defaults

```dotenv
CHAT_TOP_K=8
MIN_SIMILARITY=0.25
RERANK_ENABLED=false
RERANK_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2
RRF_K=60
DUPLICATE_RATIO=0.85
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
```

The cutoff applies to normalized FAISS inner products before rank fusion. Evaluate it for your
embedding model and course documents. BM25Plus matches can still return a lower cosine score.
The displayed similarity is the original cosine. A bounded per-process lexical cache uses the project
revision and scope. Optional CPU reranking can download model weights on first use. A failure falls
back to hybrid ranking. Restart after correcting a failed model load.
[MiniLM](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) uses raw inputs.
[BAAI/bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5) uses its retrieval instruction
on queries only. Recognized preceding headings in the same section enrich embedding inputs only.

Groq chat accepts `GROQ_REASONING_EFFORT=medium` (low, medium or high) for supported GPT-OSS models.
`GROQ_MODEL=openai/gpt-oss-120b` is a recommended option. Task-specific provider and model overrides
still take precedence. See [Groq reasoning options](https://console.groq.com/docs/reasoning).
