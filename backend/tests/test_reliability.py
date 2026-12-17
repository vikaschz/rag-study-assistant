import asyncio
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings, get_settings
from app.main import app
from app.services import auth_limit
from app.services.llm_provider import GroqProvider, LLMProviderError, retry_after_seconds
from conftest import register_user


def test_cors_allows_configured_origin_only(client):
    allowed_origin = get_settings().cors_origins[0]
    headers = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "authorization, content-type"}
    allowed = client.options("/api/auth/login", headers={**headers, "Origin": allowed_origin})
    assert allowed.status_code == 200
    assert allowed.headers["Access-Control-Allow-Origin"] == allowed_origin
    assert allowed.headers["Access-Control-Allow-Credentials"] == "true"
    denied = client.options("/api/auth/login", headers={**headers, "Origin": "https://unlisted.example"})
    assert denied.status_code == 400
    assert "Access-Control-Allow-Origin" not in denied.headers


def test_cors_configuration_parses_explicit_origins():
    assert Settings(cors_origins=" http://localhost:5173, http://127.0.0.1:5173 ").cors_origins == [
        "http://localhost:5173", "http://127.0.0.1:5173",
    ]
    with pytest.raises(ValueError, match="explicit origins"):
        Settings(cors_origins="http://localhost:5173,*")


def test_provider_client_is_reused_and_closed_by_lifespan(groq_transport):
    with TestClient(app) as client:
        shared = client.app_state["groq_client"]
        assert not shared.is_closed
        assert client.get("/health").status_code == 200
        assert client.app_state["groq_client"] is shared
    assert shared.is_closed
    with TestClient(app) as client:
        assert client.app_state["groq_client"] is not shared


@pytest.mark.parametrize("status,headers", [(429, {"Retry-After": "0"}), (503, {})])
def test_transient_provider_error_recovers_on_same_client(status, headers):
    calls = 0

    def respond(request):
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(status, headers=headers)
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{}"}}]})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            assert await GroqProvider("test-key", "demo-model", client).complete_json("system", "user") == "{}"

    asyncio.run(run())
    assert calls == 2


def test_retry_after_date_and_budget():
    date = format_datetime(datetime.now(UTC) + timedelta(seconds=90), usegmt=True)
    assert 85 <= retry_after_seconds(httpx.Response(429, headers={"Retry-After": date})) <= 90
    calls = 0

    def respond(request):
        nonlocal calls
        calls += 1
        return httpx.Response(429, headers={"Retry-After": "2"})

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            deadline = asyncio.get_running_loop().time() + 1
            with pytest.raises(LLMProviderError) as raised:
                await GroqProvider("test-key", "demo-model", client).complete_json("system", "user", deadline=deadline)
            assert raised.value.status_code == 429 and raised.value.headers == {"Retry-After": "2"}

    asyncio.run(run())
    assert calls == 1


def test_provider_enforces_wall_clock_timeout(monkeypatch):
    monkeypatch.setattr(GroqProvider, "timeout_seconds", 0.01)

    async def stall(request):
        await asyncio.Event().wait()

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(stall)) as client:
            with pytest.raises(LLMProviderError) as raised:
                await GroqProvider("test-key", "demo-model", client).complete_json("system", "user")
            assert raised.value.status_code == 504

    asyncio.run(run())


def test_auth_limits_both_routes_and_resets_window(client, monkeypatch):
    now = [100.0]
    monkeypatch.setattr(auth_limit, "monotonic", lambda: now[0])
    login = {"email": "unknown@example.com", "password": "password123"}
    for _ in range(12):
        assert client.post("/api/auth/login", json=login).status_code == 401
    blocked = client.post("/api/auth/login", json=login, headers={"X-Forwarded-For": "203.0.113.2"})
    assert blocked.status_code == 429 and blocked.headers["Retry-After"] == "60"

    registration = {**login, "username": "demo_student"}
    register_user(client, registration)
    for _ in range(7):
        assert client.post("/api/auth/register", json=registration).status_code == 409
    assert client.post("/api/auth/register", json=registration).status_code == 429
    now[0] += 60
    assert client.post("/api/auth/login", json=login).status_code == 200



def test_provider_usage_logs_only_metadata(caplog):
    caplog.set_level("INFO", logger="app.services.llm_provider")

    def respond(request):
        return httpx.Response(200, json={
            "choices": [{"finish_reason": "stop", "message": {"content": "sensitive answer"}}],
            "usage": {"prompt_tokens": 40, "completion_tokens": 25, "completion_tokens_details": {"reasoning_tokens": 8}},
        })

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            await GroqProvider("sensitive-key", "demo-model", client).complete_json("system", "sensitive notes")

    asyncio.run(run())
    assert "provider=groq model=demo-model latency_ms=" in caplog.text
    assert "input_tokens=40 output_tokens=25 reasoning_tokens=8" in caplog.text
    assert "sensitive" not in caplog.text
