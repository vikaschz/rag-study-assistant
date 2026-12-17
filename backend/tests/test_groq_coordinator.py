import asyncio
import json
from contextlib import asynccontextmanager

import httpx
import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.services.groq_coordinator import GroqCoordinator, duration, estimate
from app.services.llm_provider import GroqProvider, LLMProviderError
from test_document_extraction import make_pdf, make_project, upload


def success(headers=None):
    return httpx.Response(200, headers=headers, json={
        "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
        "usage": {"prompt_tokens": 15, "completion_tokens": 10},
    })


def test_all_generation_routes_use_lifespan_queue(client, auth_headers, groq_transport, monkeypatch):
    project = make_project(client, auth_headers)["id"]
    document = upload(client, project, auth_headers, "notes.pdf",
                      make_pdf(["Chlorophyll helps plants capture light."])).json()["id"]
    settings = get_settings()
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("fake"))
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-120b")
    queue = client.app_state["groq_coordinator"]
    original = queue.slot
    stages = []

    @asynccontextmanager
    async def record(payload, deadline):
        stages.append(payload["response_format"]["json_schema"]["name"])
        async with original(payload, deadline) as cost:
            yield cost

    monkeypatch.setattr(queue, "slot", record)
    groq_transport["respond"] = lambda request: httpx.Response(401)
    doc = f"/api/documents/{document}"
    for url, payload in [
        (f"/api/projects/{project}/chat", {"question": "Explain chlorophyll."}),
        (doc + "/summary", {"format": "detailed"}),
        (doc + "/quiz", {"type": "mcq"}),
        (doc + "/exam-answer", {"marks": 5, "question": "What is chlorophyll?"}),
    ]:
        assert client.post(url, headers=auth_headers, json=payload).status_code == 503
    assert stages == ["grounded_answer", "batchoutput", "candidates", "exam_answer"]


@pytest.mark.parametrize("limit", [1, 2])
def test_fifo_and_concurrency(limit):
    async def run():
        queue = GroqCoordinator(limit, tpm=50000)
        order = []
        peak = active = 0

        async def respond(request):
            nonlocal active, peak
            order.append(json.loads(request.content)["messages"][1]["content"])
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(.01)
            active -= 1
            return success()

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            providers = [GroqProvider("fake", "test", client, queue) for _ in range(4)]
            await asyncio.gather(*(p.complete_json("system", label) for p, label in
                                   zip(providers, ["batch1", "chat", "batch2", "batch3"])))
        assert order == ["batch1", "chat", "batch2", "batch3"]
        assert peak == limit
    asyncio.run(run())


def test_cancellation_releases_active_and_waiting_slots():
    async def run():
        queue = GroqCoordinator(1)
        started = asyncio.Event()
        calls = []

        async def respond(request):
            calls.append(request)
            if len(calls) == 1:
                started.set()
                await asyncio.Event().wait()
            return success()

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            provider = GroqProvider("fake", "test", client, queue)
            active = asyncio.create_task(provider.complete_json("system", "active"))
            await started.wait()
            waiting = asyncio.create_task(provider.complete_json("system", "waiting"))
            await asyncio.sleep(0)
            for task in [waiting, active]:
                task.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await task
            assert await asyncio.wait_for(provider.complete_json("system", "next"), 1) == "{}"
        assert len(calls) == 2 and queue._active == 0 and not queue._queue
    asyncio.run(run())


def test_shared_cooldown_and_one_retry_chain(monkeypatch):
    async def run():
        times = []
        queue = GroqCoordinator()
        backoffs = []
        monkeypatch.setattr("app.services.llm_provider.random.uniform",
                            lambda low, high: backoffs.append(high) or 0)

        def respond(request):
            times.append(asyncio.get_running_loop().time())
            if len(times) == 1:
                return httpx.Response(429, headers={"Retry-After": "1"})
            if len(times) == 2:
                return httpx.Response(429)
            return success()

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            provider = GroqProvider("fake", "demo", client, queue)
            assert await provider.complete_json("system", "test") == "{}"
        assert len(times) == 3 and backoffs == [.25, .5]
        assert times[1] - times[0] >= .99 and times[2] - times[1] >= .99
    asyncio.run(run())


@pytest.mark.parametrize("headers", [
    {"x-ratelimit-remaining-tokens": "0", "x-ratelimit-reset-tokens": "2m59.56s"},
    {"x-ratelimit-remaining-requests": "0", "x-ratelimit-reset-requests": "3m"},
    {"Retry-After": "90"},
])
def test_new_request_observes_prior_quota_headers(headers):
    async def run():
        queue = GroqCoordinator()
        calls = []

        def respond(request):
            calls.append(request)
            return httpx.Response(429, headers=headers) if "Retry-After" in headers else success(headers)

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            first, second = [GroqProvider("fake", "demo", client, queue) for _ in range(2)]
            if "Retry-After" in headers:
                with pytest.raises(LLMProviderError):
                    await first.complete_json("system", "one", retry=False)
            else:
                await first.complete_json("system", "one")
            with pytest.raises(LLMProviderError) as caught:
                await second.complete_json("system", "two")
            assert caught.value.status_code == 429 and caught.value.retry_after >= 89
            assert len(calls) == 1
    asyncio.run(run())


def test_token_reservation_and_usage_reconciliation():
    assert duration("2m59.56s") == pytest.approx(179.56)
    assert duration("250ms") == .25
    assert duration("invalid") == 0
    payload = {"messages": ["text" * 100], "max_completion_tokens": 500}
    assert estimate(payload) >= 600

    async def run():
        queue = GroqCoordinator(tpm=1000)
        deadline = asyncio.get_running_loop().time() + 1
        async with queue.slot(payload, deadline) as cost:
            assert queue._tokens <= 400
            queue.observe(success(), cost)
        assert queue._tokens == pytest.approx(975, abs=1)
        assert queue._active == 0
    asyncio.run(run())


def test_canceled_cooldown_does_not_launch_a_background_retry():
    async def run():
        waiting = asyncio.Event()
        queue = GroqCoordinator(progress=lambda label: waiting.set() if label else None)
        calls = []

        def respond(request):
            calls.append(request)
            return httpx.Response(429, headers={"Retry-After": "20"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            provider = GroqProvider("fake", "test", client, queue)
            task = asyncio.create_task(provider.complete_json("system", "question"))
            await asyncio.wait_for(waiting.wait(), 1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert queue._active == 0 and not queue._queue and len(calls) == 1
            with pytest.raises(LLMProviderError) as caught:
                await provider.complete_json("system", "new request", deadline=asyncio.get_running_loop().time() + 1)
            assert caught.value.status_code == 429 and caught.value.retry_after >= 19
            assert len(calls) == 1
    asyncio.run(run())


def test_local_rpm_and_tpm_are_independent():
    async def run(queue):
        calls = []

        def respond(request):
            calls.append(request)
            return success()

        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            provider = GroqProvider("fake", "demo", client, queue)
            await provider.complete_json("system", "one", max_completion_tokens=20)
            with pytest.raises(LLMProviderError) as caught:
                await provider.complete_json("system", "two", max_completion_tokens=950,
                                             deadline=asyncio.get_running_loop().time() + .1)
            assert caught.value.status_code == 429 and len(calls) == 1
    asyncio.run(run(GroqCoordinator(rpm=1, tpm=50000)))
    asyncio.run(run(GroqCoordinator(rpm=100, tpm=1000)))


def test_positive_remaining_requests_do_not_trigger_daily_lockout():
    async def run():
        queue = GroqCoordinator(concurrency=2)
        payload = {"max_completion_tokens": 100}
        deadline = asyncio.get_running_loop().time() + 1
        async with queue.slot(payload, deadline) as first:
            async with queue.slot(payload, deadline) as second:
                queue.observe(success({"x-ratelimit-remaining-requests": "1",
                                       "x-ratelimit-reset-requests": "45m59s"}), second)
            queue.observe(success(), first)
        async with queue.slot(payload, deadline) as third:
            queue.observe(success(), third)
    asyncio.run(run())
