# Generation changes and verification

## Follow-up on answer formatting and Groq limits

The full backend suite passed **212 tests in 48.08 seconds**. The frontend production build passed in 8.19 seconds. Provider responses were simulated in this round. The earlier live timing table below predates the queue and does not measure its performance.

### Findings

Chat sends one question, saves the assembled answer and renders the saved Markdown once. The document screen has three separate exam controls. Each requires a submission. The chat prompt did not request three exam versions, but it also did not exclude them. Assembly previously accepted every cited section. A simulated model response reproduced the duplication through that path. The original incident response and rate-limit headers were unavailable, so the trigger for that specific completion and the exact exhausted quota are unknown. Existing saved answers are unchanged.

The old summary path combined up to six technical entries into two paragraphs. Short summaries now ask for a main idea, central theme and conclusion, preserving page references per idea. The UI displays one paragraph of at most three entries with up to 25 words each. An overlong draft gets one synthesis pass using its cited entries. Revision bullets and full study notes have separate instructions and validation.

The shared HTTP connection pool allowed independent generation routes to overlap. Summary and quiz locks controlled their own jobs only. Other routes could start while a summary batch or retry was in progress. The prior retry policy passed waits longer than two seconds back to the browser. No shared accounting covered prompt size, completions or cooldowns.

### Current behavior

All Groq calls enter a FIFO queue per backend worker, including question resolution, citation repair, drafts and reviews. Defaults are one simultaneous call, ten starts per rolling minute and an 8,000-token bucket refilled over a minute. Set `GROQ_MAX_CONCURRENCY`, `GROQ_RPM` and `GROQ_TPM` to match the account. Use one backend worker. No private environment file was changed.

The coordinator estimates serialized input at four UTF-8 bytes per token, reserves the completion ceiling up to bucket capacity and reconciles reported usage. It accounts for remaining tokens, token resets and depleted daily request counts. A retryable 429 sets a shared pause. The provider alone retries with exponential backoff, jitter and the server's minimum delay. Each retry requeues with a maximum of three total attempts. Cancellation removes queued work or releases active capacity. A canceled HTTP request may have consumed quota, so its estimated charge remains until refill. Other applications and workers can still use the same account. Long jobs can exceed existing deadlines. Token estimation and recognition of labeled exam sections are heuristic.

### Files changed in this follow-up

| Area | Files |
| --- | --- |
| Configuration and shared lifecycle | `.env.example`, `backend/README.md`, `backend/app/config.py`, `backend/app/main.py`, `backend/app/deps.py` |
| Server generation | `backend/app/services/` contains changes to `answer_format.py`, `rag.py`, `exam_answer.py`, `document_summary.py`, `quiz.py`, `groq_coordinator.py`, `llm_provider.py` and `progress.py` |
| Exam cancellation and progress | `backend/app/routers/exam_answers.py`, `frontend/src/services/documentService.js`, `frontend/src/components/documents/ExamAnswer.jsx` |
| Short summary rendering | `frontend/src/components/documents/DocumentSummary.jsx` |
| Verification | `backend/tests/` contains changes to `conftest.py`, `test_chat.py`, `test_document_summary.py`, `test_exam_answers.py` and `test_groq_coordinator.py` |

## Previous performance update

## What changed

The backend ignored the configured provider. A Gemini key rerouted short summaries even when Groq was selected. Groq also retried some rate limits up to three total attempts. The app already reused its HTTP client, ran database retrieval in a thread pool and limited history to eight messages with a 6 KiB prompt budget. Those controls remain in place.

Detailed summaries had a 60-word instruction, an eight-entry validator, an eight-section merge and an eight-entry fallback. A large input could share a single 2,048-token output budget. The new path groups consecutive pages into up to 16 KB of JSON, keeps pages together where possible and combines validated notes locally. Two simultaneous groups are allowed, or one for Ollama. A 4,096-token ceiling provides room for multiple topics and verbatim evidence. The ten short test pages took roughly 1,000 completion tokens. The higher ceiling is headroom for denser sources, not a measured optimum. More groups can increase total runtime and quota use. The 180-second deadline and input guards still apply.

Quiz generation previously drafted up to three sequential batches and reviewed all groups of candidates even after filling the quota. The new path samples across two halves, reviews the ends of each group early, skips impossible quotas and stops only after enough verified questions of each type pass. Review still checks explanations and the full cited segment without the proposed answer letter. The explanation can still suggest the answer. One intermediate run accepted an ambiguous implementation question, so a local filter also rejects broad possibility wording. It can reject some valid questions.

## Live Groq comparison

One original run and the last revised run used the same synthetic ten-page stack and queue notes, identical question and three-MCQ request. The benchmark calls generation services directly with fixed retrieval results for chat. It excludes embedding, database, upload, browser and network-to-backend time. Calls count provider HTTP requests. Times include provider latency. Token counts come from Groq usage on openai/gpt-oss-120b.

| Operation | Seconds before / after | Calls before / after | Completion tokens before / after |
| --- | --- | --- | --- |
| Chat | 1.40 / 1.57 | 1 / 1 | 308 / 322 |
| Detailed notes | 2.67 / 2.60 | 1 / 1 | 1,039 / 927 |
| Quiz | 5.32 / 2.91 | 2 / 2 | 816 / 916 |

These timings vary. Two intermediate runs took 1.19–1.34 seconds for chat, 2.46–3.06 for notes and 2.89–3.28 for the quiz. This small fixture shows no call reduction and does not establish typical latency or free-tier throughput. Chat stays buffered for JSON validation and citation repair, so time to first streamed token does not apply.

- Both answers covered removal, peek, underflow and the example. The original added an incorrect claim that a second removal from a two-item structure would underflow. The revised answer omitted that claim. Both referenced all five relevant pages. The revised example cited page 3, which demonstrates the outputs. Its repeated general definitions also rely on pages 1 and 2 cited in the preceding paragraph.
- Original notes cited 9 of 10 pages and omitted the worked example and exact formula. Revised notes cited all ten pages in order and retained both. All eight original entries and ten revised entries had relevant page references. The revised sample did not include a separate overview or revision section.
- Manual review found three correct single-answer questions with relevant page evidence in each final comparison set. The cited pages changed from 1, 2, 3 to 1, 5, 7. Structural and excerpt validation cannot establish every claim's semantic correctness.

## File guide

Paths below are relative to the listed directory.

| Directory | Files and responsibilities |
| --- | --- |
| Root and backend | `.env.example` shows provider options. `backend/README.md` documents setup, retries, progress and benchmarking. `backend/benchmark_generation.py` runs the synthetic live fixture. |
| backend/app | `config.py` validates provider settings and defaults to 120B. `deps.py` selects the adapter. `main.py` registers progress. `schemas/summary.py` accepts Ollama metadata. |
| backend/app/routers | `chat.py` tracks stages and cancels on disconnect. `documents.py` applies the explicit short-summary override. `quizzes.py` replays matching active requests. `exam_answers.py` uses the selected provider. |
| backend/app/services | `llm_provider.py` bounds retries and logs metadata. `gemini_provider.py` supports task-specific options. `ollama_provider.py` adds local JSON generation. `progress.py` scopes in-memory stages to user and request. |
| backend/app/services | `rag.py` expands academic guidance and removes duplicate passages on the same page. `chat_context.py` and `exam_answer.py` accept the selected adapter. `document_summary.py` groups, validates and assembles notes. `quiz.py` samples, drafts, checks and selects questions. |
| backend/tests | `conftest.py` isolates provider settings. `test_chat.py` covers routing, retries and progress. `test_document_summary.py` covers provider overrides, concurrency and topic retention. `test_quizzes.py` checks verification and replay. `test_reliability.py` checks usage logging and redaction. |
| frontend/src | `api/axios.js` surfaces provider errors and retry delays. `services/generation.js` polls real stages and cancels polling. `services/projectService.js`, `services/documentService.js` and `services/quizService.js` connect chat, summary and quiz requests respectively. |
| frontend/src/components | `projects/ProjectChat.jsx` restores canceled questions. `documents/DocumentSummary.jsx` caches notes per open panel and shows model details. `documents/DocumentQuiz.jsx` retains retry IDs. All three show stages and cancellation controls. |

## Run and verify

The final backend suite passed all 192 tests in 36.85 seconds. The Vite production build passed in 7.54 seconds, and Git reported no whitespace errors in the tracked changes.

Use the existing PostgreSQL database and backend environment. No migrations or new dependencies are needed for this update. From the repository root, run the backend in one PowerShell terminal and the frontend in another.

```powershell
Set-Location backend
..\venv\Scripts\python.exe -m uvicorn app.main:app --workers 1
```

```powershell
Set-Location frontend
npm run dev
```

Run `..\venv\Scripts\python.exe -m pytest -q` from backend and `npm run build` from frontend. For the optional live benchmark, run `..\venv\Scripts\python.exe benchmark_generation.py` from backend. It uses Groq quota. See the backend README for the manual document checks and provider settings. Tests use SQLite, simulated embeddings and mocked provider responses. Gemini and Ollama were exercised with mocks only. Browser interactions and a live PostgreSQL upload workflow were not exercised.
