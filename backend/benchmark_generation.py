"""Run from backend with python benchmark_generation.py. Uses Groq quota and synthetic text only."""
import asyncio
import time
from uuid import UUID

import httpx

from app.config import get_settings
from app.schemas.quiz import QuizRequest
from app.schemas.search import SearchResult
from app.services.document_summary import _document_segments, summarize_document
from app.services.llm_provider import GroqProvider, LLMProviderError
from app.services.quiz import generate_quiz
from app.services.rag import answer_question

PAGES = list(enumerate([
    "A stack follows last in, first out (LIFO). Push adds a value to the top. Pop removes the top value.",
    "A queue follows first in, first out (FIFO). Enqueue adds at the rear. Dequeue removes from the front.",
    "Insert A then B. The first stack pop returns B. The first queue dequeue returns A.",
    "Stack peek reads the top without removing it. Queue peek reads the front without removing it.",
    "Removing from an empty stack or queue causes underflow. Check for emptiness before removing.",
    "A bounded queue has a fixed capacity. Adding to a full bounded queue causes overflow.",
    "A circular queue wraps the rear index using (rear + 1) mod capacity. This reuses freed slots.",
    "An undo history uses a stack to reverse the most recent edit first.",
    "A FIFO print queue serves the earliest submitted job first.",
    "A deque allows insertion and removal at either end. It can implement both a stack and a queue.",
], 1))


async def run():
    settings = get_settings()
    usage = []

    async def record(response):
        await response.aread()
        usage.append(response.json()["usage"]["completion_tokens"] if response.is_success else None)

    async with httpx.AsyncClient(timeout=60, event_hooks={"response": [record]}) as client:
        provider = GroqProvider(settings.groq_api_key.get_secret_value(), settings.groq_model, client)
        print(provider.model)
        hits = [SearchResult(chunk_id=UUID(int=p), document_id=UUID(int=0), document_name="notes",
                             page_number=p, chunk_text=t, similarity_score=1) for p, t in PAGES[:5]]
        for operation in ("chat", "summary", "quiz"):
            usage.clear()
            start = time.perf_counter()
            deadline = start + 180
            try:
                if operation == "chat":
                    result = await answer_question("How do stacks and queues differ? Explain removal, peek and underflow with an example.", hits, provider)
                    print(result.answer)
                elif operation == "summary":
                    sections = await summarize_document(PAGES, "detailed", provider, deadline)
                    for section in sections:
                        print(section.heading, [(entry.page_numbers, entry.text) for entry in section.entries])
                else:
                    items = await generate_quiz(_document_segments(PAGES), QuizRequest(type="mcq", question_count=3), provider, deadline)
                    for item in items:
                        c = item.candidate
                        print(item.segment.page, c.question, c.options, c.correct_option_id, c.explanation)
            except (LLMProviderError, TimeoutError) as error:
                print(str(error))
            print(operation, round(time.perf_counter() - start, 2), len(usage), usage, flush=True)


if __name__ == "__main__":
    asyncio.run(run())
