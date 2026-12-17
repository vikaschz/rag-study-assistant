# AskCampus

AskCampus turns course documents into a searchable study workspace. Create a project for a course, upload notes and slides, then ask questions across the project or select specific documents. Open a citation to check an answer against the source text.

[Run locally](#run-locally) · [Try a sample project](#try-a-sample-project) · [Backend guide](backend/README.md) · [Retrieval benchmark](backend/eval/README.md)

## Study tools

| Tool | What you can do |
| --- | --- |
| Hybrid search | Find passages by meaning or exact terms, then open the matching page, slide or section. |
| Project chat | Ask follow-up questions, review cited passages and return to saved conversations. Answers support Markdown and math. |
| Summaries | Choose Short, Detailed, or Key Points for a single document. |
| Quizzes | Practice with 3–8 multiple-choice, short-answer, or mixed questions. Review scores for multiple-choice questions and guidance for written answers. |
| Exam practice | Generate a 2-, 5-, or 10-mark answer with supporting excerpts. |

The default upload limit is **20 MB per file**. PDFs need selectable text. Citations use page numbers for PDFs, slide numbers for PowerPoint (PPTX) and numbered sections for Word (DOCX) and UTF-8 text (TXT).

## Run locally

Install Python 3.11+, PostgreSQL 14+, and Node.js 22 with npm. The PowerShell examples start at the repository root. For a fresh database, configure at least one sign-in method below. You can try search without a generation provider.

### 1. Configure the backend

Create a PostgreSQL database and a role that owns it. The [backend setup guide](backend/README.md#requirements-and-setup) includes example SQL.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path backend/.env)) { Copy-Item .env.example backend/.env }
if (!(Test-Path frontend/.env)) { Copy-Item frontend/.env.example frontend/.env }
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Edit `backend/.env` and keep the file out of Git.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Your connection string, e.g. `postgresql+psycopg://study_assistant:YOUR_PASSWORD@localhost:5432/study_assistant` |
| `JWT_SECRET_KEY` | The random value printed by the last command |
| `CORS_ORIGINS` | The defaults allow `http://localhost:5173` and `http://127.0.0.1:5173`. Update this if the frontend runs elsewhere. |

### 2. Configure sign-in

**Email and password.** Add the following to `backend/.env` using a [Google app password](https://support.google.com/accounts/answer/185833) for the sending account.

```dotenv
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your-email@gmail.com
SMTP_PASSWORD=your-google-app-password
SMTP_FROM_EMAIL=your-email@gmail.com
```

Registration sends a six-digit code over Gmail SMTP with STARTTLS. The code expires in five minutes and allows five attempts. After 60 seconds you can request a replacement, which invalidates the previous code. Verification creates the account and signs you in. Existing password accounts can sign in without SMTP.

**Google Sign-In.** Configure a [Google web client](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid) with `http://localhost:5173` as an authorized JavaScript origin. Put the same public client ID in both files.

| File | Setting |
| --- | --- |
| `backend/.env` | `GOOGLE_CLIENT_ID` |
| `frontend/.env` | `VITE_GOOGLE_CLIENT_ID` |

FastAPI verifies the Google ID token and issues the same application JWT used for password login. Verified Google users skip the email code. If the email already belongs to an unlinked account, sign in using the original method. AskCampus does not link accounts by email alone.

Keep SMTP credentials, provider keys and the JWT secret out of `VITE_*` variables. Restart the relevant server after changing an environment file.

### 3. Choose a generation provider

Chat, summaries, quizzes and exam answers use the provider selected in `backend/.env`.

| `LLM_PROVIDER` | Configuration |
| --- | --- |
| `groq` (default) | Set `GROQ_API_KEY`. The default `GROQ_MODEL` is `openai/gpt-oss-120b`. |
| `gemini` | Set `GEMINI_API_KEY`. Override `GEMINI_MODEL` if needed. |
| `ollama` | Run Ollama at `http://127.0.0.1:11434` and set `OLLAMA_MODEL` to an installed model with JSON schema support. |

To use Gemini only for short summaries, set `SHORT_SUMMARY_PROVIDER=gemini` and `GEMINI_API_KEY`. See [provider overrides and Groq limits](backend/README.md#generation-providers) for other combinations. Hosted providers receive document text for generation, so use materials you can share with them.

### 4. Start the API

In the same terminal, apply the database migrations and start FastAPI.

```powershell
Set-Location backend
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

Check [API health](http://127.0.0.1:8000/health) or browse the [interactive API docs](http://127.0.0.1:8000/docs).

### 5. Start the frontend

Open a second terminal at the repository root.

```powershell
Set-Location frontend
npm ci
npm run dev
```

The frontend reads `VITE_API_BASE_URL` from `frontend/.env`. The [example](frontend/.env.example) points to `http://127.0.0.1:8000`.

## Try a sample project

1. Open [AskCampus](http://localhost:5173) and sign in. For a new password account, register and enter the code from your inbox.
2. Create a project and upload [SQL-Joins.pdf](output/pdf/SQL-Joins.pdf). Wait for the document to finish processing.
3. Search for `LEFT JOIN`. Open a result and compare the passage with the cited PDF page.
4. If you configured a generation provider, ask **What happens to unmatched rows in a left join?** Open a citation to verify the answer.

The first upload may take longer while Sentence Transformers downloads `all-MiniLM-L6-v2`. For offline indexing, set `EMBEDDING_MODEL` to a compatible local model directory before starting the API.

## How retrieval works

FastAPI splits extracted text into overlapping passages within each page, slide or section. SQLAlchemy stores text and source metadata in PostgreSQL. Each project has its own FAISS index, and the backend checks ownership before retrieval.

Search combines FAISS vector similarity with BM25Plus keyword matches using reciprocal rank fusion. It removes near-duplicates and can rerank candidates on the CPU with `RERANK_ENABLED=true`. The displayed similarity is the original cosine score, so the highest score may appear below a stronger keyword match. See [retrieval settings and index recovery](backend/README.md#scoped-chat-and-hybrid-retrieval).

The React frontend stores the access token in `localStorage`. A cross-site scripting vulnerability could expose it. Review token storage before deploying to production.

## Development

Run the backend suite from `backend/` with the virtual environment active. Authentication tests mock SMTP and Google token verification.

```powershell
python -m pytest -q
```

Run the React tests and production build from `frontend/`.

```powershell
node --test --test-concurrency=1 googleLogin.test.js registration.test.js markdown.test.js src/components/sourceLabel.test.js
npm run build
```

See the [backend README](backend/README.md) for API examples and quiz session limits. The [retrieval benchmark](backend/eval/README.md) compares vector, hybrid and reranked search on the sample PDF.
