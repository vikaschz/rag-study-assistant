# AskCampus

AskCampus turns course documents into a searchable study workspace. Create a project for a course, upload your notes and slides, then ask questions across the project. Open a citation to check the answer against the extracted text.

## Study tools

| Tool | What you can do |
| --- | --- |
| Semantic search | Find relevant passages across a project and see the filename and page or slide number. |
| Project chat | Ask questions and follow-ups, then review the passages used to answer them. |
| Summaries | Choose Short, Detailed, or Key Points for a single document. |
| Quizzes | Practice with 3–8 multiple-choice, short-answer, or mixed questions. Review scores for multiple-choice questions and guidance for written answers. |
| Exam practice | Generate a 2-, 5-, or 10-mark answer with supporting excerpts. |

PDFs need selectable text. AskCampus preserves PDF page numbers and PowerPoint (PPTX) slide numbers. Word (DOCX) and UTF-8 text (TXT) files each count as one logical page. The default upload limit is 20 MB per file.

## Run locally

Install Python 3.11+, PostgreSQL 14+, and Node.js 22 with npm. The PowerShell examples start at the repository root.

### 1. Configure the backend

Create a PostgreSQL database and a role that owns it. The [backend setup guide](backend/README.md#requirements-and-setup) includes example SQL.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (!(Test-Path backend/.env)) { Copy-Item .env.example backend/.env }
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Edit `backend/.env` and keep the file out of Git.

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Your connection string, e.g. `postgresql+psycopg://study_assistant:YOUR_PASSWORD@localhost:5432/study_assistant` |
| `JWT_SECRET_KEY` | The random value printed by the last command |
| `GROQ_API_KEY` | Required for the default text generation features. Uploads and semantic search work without it. |
| `GEMINI_API_KEY` | Optional. Set this to use Gemini for Short summaries. |

### 2. Start the API

In the same terminal, apply the database migrations and start FastAPI.

```powershell
Set-Location backend
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

Check [API health](http://127.0.0.1:8000/health) or browse the [interactive API docs](http://127.0.0.1:8000/docs).

### 3. Start the frontend

Open a second terminal at the repository root.

```powershell
Set-Location frontend
if (!(Test-Path .env)) { Copy-Item .env.example .env }
npm ci
npm run dev
```

Open [AskCampus](http://localhost:5173), register, and create a project. Upload a short PDF and wait for **Ready**. Search for a concept from the PDF, then open a result and compare it with the original page.

The first upload may take longer while Sentence Transformers downloads `all-MiniLM-L6-v2`. For offline indexing, set `EMBEDDING_MODEL` to a compatible local model directory before starting the API.

## How retrieval works

The FastAPI backend splits extracted text into overlapping passages that stay within each page. It stores text and source metadata in PostgreSQL and indexes embeddings in a separate FAISS index for each project. For chat, the backend retrieves relevant passages and sends them with the question to the configured model provider. Use documents you can share with that provider.

The React frontend stores the access token in `localStorage`. A cross-site scripting vulnerability could expose it. Review token storage before deploying to production.

## Development

Run `python -m pytest tests` from `backend/` with the virtual environment active. Run `npm run build` from `frontend/` to verify the production build.

See the [backend README](backend/README.md) for API examples, quiz session limits, and [index recovery](backend/README.md#semantic-search).
