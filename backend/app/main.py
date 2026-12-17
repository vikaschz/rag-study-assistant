from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.routers import auth, chat, conversations, documents, exam_answers, projects, quizzes, search

from app.services import progress
from app.services.auth_limit import AuthRateLimiter
from app.services.groq_coordinator import GroqCoordinator
from app.services.llm_provider import GroqProvider


def create_groq_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(GroqProvider.timeout_seconds, connect=5.0, pool=5.0),
        limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with create_groq_client() as client:
        coordinator = GroqCoordinator(settings.groq_max_concurrency, settings.groq_rpm, settings.groq_tpm,
                                      progress.waiting)
        yield {"groq_client": client, "groq_coordinator": coordinator, "auth_limiter": AuthRateLimiter()}


settings = get_settings()
app = FastAPI(title="Personal Study Assistant API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)
app.include_router(auth.router)
app.include_router(progress.router)
app.include_router(projects.router)
app.include_router(documents.router)
app.include_router(search.router)
app.include_router(chat.router)
app.include_router(conversations.router)
app.include_router(quizzes.router)
app.include_router(exam_answers.router)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
