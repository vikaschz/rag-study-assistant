import json
import logging
from contextlib import asynccontextmanager

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings, get_settings
from test_document_extraction import make_pdf, make_project, upload


def test_legacy_environment_and_partial_overrides(monkeypatch):
    for prefix in ("CHAT", "QUIZ", "SUMMARY", "SHORT_SUMMARY", "KEY_POINTS_SUMMARY", "DETAILED_SUMMARY", "EXAM"):
        for suffix in ("PROVIDER", "MODEL", "API_KEY"):
            monkeypatch.delenv(f"{prefix}_{suffix}", raising=False)
    monkeypatch.setenv("GROQ_MODEL", "legacy-model")
    monkeypatch.setenv("GROQ_API_KEY", "legacy-secret")
    settings = Settings(_env_file=None)
    for task in ("chat", "quiz", "exam", "short_summary", "key_points_summary", "detailed_summary"):
        config = settings.generation_config(task)
        assert config.provider == "groq" and config.model == "legacy-model"
        assert config.api_key.get_secret_value() == "legacy-secret"

    monkeypatch.setenv("CHAT_MODEL", "custom-model")
    monkeypatch.setenv("CHAT_API_KEY", "   ")
    monkeypatch.setenv("QUIZ_API_KEY", "quiz-secret")
    monkeypatch.setenv("SHORT_SUMMARY_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "google-secret")
    settings = Settings(_env_file=None)
    assert settings.generation_config("chat").model == "custom-model"
    assert settings.generation_config("chat").api_key.get_secret_value() == "legacy-secret"
    assert settings.generation_config("quiz").model == "legacy-model"
    assert settings.generation_config("quiz").api_key.get_secret_value() == "quiz-secret"
    short = settings.generation_config("short_summary")
    assert short.model == settings.gemini_model and short.api_key.get_secret_value() == "google-secret"
    assert "quiz-secret" not in repr(settings) and "google-secret" not in repr(short)


def test_summary_inheritance_respects_provider_boundaries(monkeypatch):
    for name, value in {
        "SUMMARY_PROVIDER": "groq", "SUMMARY_MODEL": "summary-model", "SUMMARY_API_KEY": "summary-secret",
        "SHORT_SUMMARY_PROVIDER": " ", "SHORT_SUMMARY_MODEL": "", "SHORT_SUMMARY_API_KEY": "",
        "DETAILED_SUMMARY_MODEL": "notes-model", "KEY_POINTS_SUMMARY_PROVIDER": "gemini",
        "GEMINI_MODEL": "google-model", "GEMINI_API_KEY": "google-secret",
    }.items():
        monkeypatch.setenv(name, value)
    settings = Settings(_env_file=None)
    short = settings.generation_config("short_summary")
    assert short.model == "summary-model" and short.api_key.get_secret_value() == "summary-secret"
    notes = settings.generation_config("detailed_summary")
    assert notes.model == "notes-model" and notes.api_key.get_secret_value() == "summary-secret"
    points = settings.generation_config("key_points_summary")
    assert points.model == "google-model" and points.api_key.get_secret_value() == "google-secret"
    monkeypatch.setenv("CHAT_PROVIDER", "unknown")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.fixture
def workspace(client, auth_headers):
    project = make_project(client, auth_headers)["id"]
    doc = upload(client, project, auth_headers, "notes.pdf",
                 make_pdf(["Chlorophyll helps plants capture light."])).json()["id"]
    return f"/api/projects/{project}/chat", f"/api/documents/{doc}"


def test_task_keys_share_queue_and_stay_private(client, auth_headers, workspace, groq_transport, monkeypatch, caplog):
    chat, doc = workspace
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("unused-google-secret"))
    keys = {}
    for task in ("chat", "quiz", "summary", "exam"):
        keys[task] = f"private-{task}-credential"
        monkeypatch.setattr(settings, f"{task}_provider", "groq")
        monkeypatch.setattr(settings, f"{task}_model", f"{task}-model")
        monkeypatch.setattr(settings, f"{task}_api_key", SecretStr(keys[task]))

    queue = client.app_state["groq_coordinator"]
    original = queue.slot
    starts = []

    @asynccontextmanager
    async def record(payload, deadline):
        starts.append(payload["model"])
        async with original(payload, deadline) as cost:
            yield cost

    monkeypatch.setattr(queue, "slot", record)
    caplog.set_level(logging.INFO)
    calls = []

    def respond(request):
        assert request.url.host == "api.groq.com"
        body = json.loads(request.content)
        task = body["model"].split("-")[0]
        assert request.headers["authorization"] == "Bearer " + keys[task]
        assert "x-goog-api-key" not in request.headers
        assert all(key not in str(request.url) + request.content.decode() for key in keys.values())
        calls.append(task)
        # The upstream body includes credentials to exercise error redaction.
        return httpx.Response(401, json={"error": {"message": keys[task]}})

    groq_transport["respond"] = respond
    for task, url, payload in [
        ("chat", chat, {"question": "Explain chlorophyll."}),
        ("quiz", doc + "/quiz", {"type": "mcq"}),
        ("summary", doc + "/summary", {"format": "short"}),
        ("summary", doc + "/summary", {"format": "key_points"}),
        ("summary", doc + "/summary", {"format": "detailed", "start_segment": 0}),
        *[("exam", doc + "/exam-answer", {"marks": n, "question": "Explain chlorophyll."}) for n in (2, 5, 10)],
    ]:
        before = len(calls)
        response = client.post(url, headers=auth_headers, json=payload)
        assert response.status_code == 503 and "Groq denied access" in response.text
        assert calls[before:] == [task]
        assert starts[before:] == [task + "-model"]
        assert queue._active == 0 and not queue._queue
        for secret in [*keys.values(), "unused-google-secret"]:
            assert secret not in response.text + str(response.headers) + caplog.text


def test_non_groq_overrides_skip_queue(client, auth_headers, workspace, groq_transport, monkeypatch, caplog):
    chat, doc = workspace
    settings = get_settings()
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("global-groq-secret"))
    monkeypatch.setattr(settings, "summary_api_key", SecretStr("summary-groq-secret"))
    monkeypatch.setattr(settings, "short_summary_provider", "gemini")
    monkeypatch.setattr(settings, "short_summary_model", "google-short")
    monkeypatch.setattr(settings, "short_summary_api_key", SecretStr("short-secret"))
    monkeypatch.setattr(settings, "chat_provider", "ollama")
    monkeypatch.setattr(settings, "chat_model", "local-chat")
    monkeypatch.setattr(settings, "chat_api_key", SecretStr("ignored-secret"))
    caplog.set_level(logging.INFO)
    queue = client.app_state["groq_coordinator"]
    monkeypatch.setattr(queue, "slot", lambda *_: pytest.fail("Non-Groq request entered the Groq queue"))
    calls = []

    def respond(request):
        body = json.loads(request.content)
        calls.append(request.url.host)
        assert "authorization" not in request.headers
        if request.url.host == "127.0.0.1":
            assert "x-goog-api-key" not in request.headers and body["model"] == "local-chat"
            return httpx.Response(200, json={"done": True, "message": {"content": '{"insufficient":true,"answer_markdown":""}'}})
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.url.path.endswith("/google-short:generateContent")
        assert request.headers["x-goog-api-key"] == "short-secret"
        assert not request.url.query
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": '{"entries":[]}'}]},
        }]})

    groq_transport["respond"] = respond
    short = client.post(doc + "/summary", headers=auth_headers, json={"format": "short"})
    answer = client.post(chat, headers=auth_headers, json={"question": "Explain chlorophyll."})
    assert short.json()["provider"] == "gemini" and short.json()["model"] == "google-short"
    assert answer.json()["provider"] == "ollama" and answer.json()["model"] == "local-chat"
    assert calls == ["generativelanguage.googleapis.com", "127.0.0.1"]
    for secret in ("short-secret", "ignored-secret", "summary-groq-secret", "global-groq-secret"):
        assert secret not in caplog.text + short.text + answer.text


def test_missing_selected_key_never_switches_provider(client, auth_headers, workspace, groq_transport, monkeypatch):
    _, doc = workspace
    settings = get_settings()
    monkeypatch.setattr(settings, "summary_api_key", SecretStr("groq-only"))
    monkeypatch.setattr(settings, "short_summary_provider", "gemini")
    groq_transport["respond"] = lambda _: pytest.fail("No credential should cross providers")
    response = client.post(doc + "/summary", headers=auth_headers, json={"format": "short"})
    assert response.status_code == 503 and "Gemini is not configured" in response.text
    assert "groq-only" not in response.text


def test_key_points_use_gemini_during_groq_cooldown(client, auth_headers, workspace, groq_transport, monkeypatch):
    chat, doc = workspace
    settings = get_settings()
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("fake-groq"))
    monkeypatch.setattr(settings, "key_points_summary_provider", "gemini")
    monkeypatch.setattr(settings, "key_points_summary_api_key", SecretStr("fake-gemini"))
    hosts = []

    def respond(request):
        hosts.append(request.url.host)
        if request.url.host == "api.groq.com":
            return httpx.Response(429, headers={"Retry-After": "2759"})
        assert request.headers["x-goog-api-key"] == "fake-gemini"
        source = json.loads(json.loads(request.content)["contents"][0]["parts"][0]["text"])["segments"][0]
        entries = [{"heading": None, "text": "Chlorophyll captures light.", "evidence": [
            {"segment_id": source["id"], "excerpt": "Chlorophyll helps plants capture light."},
        ]}]
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps({"entries": entries})}]},
        }]})

    groq_transport["respond"] = respond
    question = {"question": "Explain chlorophyll."}
    assert client.post(chat, headers=auth_headers, json=question).status_code == 429
    blocked = client.post(chat, headers=auth_headers, json=question)
    assert blocked.status_code == 429 and "provider retry delay" in blocked.json()["detail"]
    result = client.post(doc + "/summary", headers=auth_headers, json={"format": "key_points"}).json()
    assert result["provider"] == "gemini" and result["status"] == "completed"
    assert result["sections"][0]["entries"][0]["page_numbers"] == [1]
    assert hosts == ["api.groq.com", "generativelanguage.googleapis.com"]


def test_gemini_chat_and_followup_during_groq_cooldown(
    client, auth_headers, workspace, groq_transport, monkeypatch,
):
    chat, doc = workspace
    settings = get_settings()
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("fake-groq"))
    monkeypatch.setattr(settings, "chat_provider", "gemini")
    monkeypatch.setattr(settings, "chat_api_key", SecretStr("fake-google"))
    calls = []

    def respond(request):
        if request.url.host == "api.groq.com":
            calls.append("quiz")
            return httpx.Response(429, headers={"Retry-After": "420"})
        assert request.url.host == "generativelanguage.googleapis.com"
        assert request.headers["x-goog-api-key"] == "fake-google"
        assert "authorization" not in request.headers
        payload = json.loads(json.loads(request.content)["contents"][0]["parts"][0]["text"])
        if "history" in payload:
            calls.append("resolve")
            assert payload["history"][0]["content"] == "Explain chlorophyll."
            output = {"kind": "rewrite", "query": "How is chlorophyll used?"}
        else:
            calls.append("answer")
            assert "Chlorophyll" in payload["passages"][0]["text"]
            if len(calls) == 4:
                assert payload["resolved_question"] == "How is chlorophyll used?"
            output = {"insufficient": False, "answer_markdown": "Chlorophyll helps capture light. [S1]"}
        return httpx.Response(200, json={"candidates": [{
            "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(output)}]},
        }]})

    groq_transport["respond"] = respond
    assert client.post(doc + "/quiz", headers=auth_headers, json={"type": "mcq"}).status_code == 429
    first = client.post(chat, headers=auth_headers, json={"question": "Explain chlorophyll."}).json()
    second = client.post(chat, headers=auth_headers, json={
        "question": "How is it used?", "conversation_id": first["conversation_id"],
    }).json()
    assert first["conversation_id"] == second["conversation_id"]
    assert first["provider"] == second["provider"] == "gemini"
    assert second["cited_source_ids"] == ["S1"] and second["sources"][0]["page_number"] == 1
    assert calls == ["quiz", "answer", "resolve", "answer"]
