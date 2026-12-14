import asyncio
import json
from uuid import UUID

import httpx
import pytest
from pydantic import SecretStr

from app.config import get_settings
from app.models import Document, DocumentPage
from app.services import document_summary
from conftest import TestingSessionLocal
from test_document_extraction import make_pdf, make_project, upload


def completed(data, *, finish="stop"):
    return httpx.Response(200, json={
        "choices": [{"finish_reason": finish, "message": {"content": json.dumps(data)}}],
    })


def batch_entry(segment, text, *, heading=None, excerpt=None):
    return {
        "heading": heading, "text": text,
        "evidence": [{"segment_id": segment["id"], "excerpt": segment["text"].strip() if excerpt is None else excerpt}],
    }


@pytest.fixture
def groq_summary_mock(monkeypatch, groq_transport):
    settings = get_settings()
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("synthetic-summary-groq-key"))
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-120b")
    calls = []
    handlers = []

    def respond(request):
        assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer synthetic-summary-groq-key"
        body = json.loads(request.content)
        system, user = body["messages"]
        payload = json.loads(user["content"])
        assert "claims" not in payload
        stage = "batch" if "segments" in payload else "merge"
        assert body["model"] == settings.groq_model and body["reasoning_effort"] == "low"
        response_format = body["response_format"]
        assert response_format["type"] == "json_schema" and response_format["json_schema"]["strict"] is True
        schema = response_format["json_schema"]["schema"]
        for definition in (schema, *schema["$defs"].values()):
            assert definition["additionalProperties"] is False
            assert set(definition["required"]) == set(definition["properties"])
        assert body["max_completion_tokens"] == 2048
        assert system["role"] == "system" and "untrusted" in system["content"].lower()
        assert user["role"] == "user"
        assert handlers, "Unexpected Groq summary call"
        calls.append((stage, payload))
        return handlers[-1](stage, payload)

    groq_transport["respond"] = respond
    return calls, handlers


@pytest.fixture
def notes(client, auth_headers):
    project_id = make_project(client, auth_headers)["id"]
    pdf = make_pdf([
        "A control group was established.",
        "This page describes the experimental setup.",
        "Initial figures were collected on Monday.",
        "Final finding: the treatment helped adults only. Children did not benefit.",
    ])
    response = upload(client, project_id, auth_headers, "summary-notes.pdf", pdf)
    assert response.status_code == 201 and response.json()["processing_status"] == "completed"
    return response.json()["id"]


def summarize(client, headers, document_id, summary_format="short"):
    return client.post(f"/api/documents/{document_id}/summary", headers=headers, json={"format": summary_format})


@pytest.mark.parametrize("summary_format", ["short", "detailed", "key_points"])
def test_summary_formats_take_one_call_and_cite_original_pages(client, auth_headers, notes, groq_summary_mock, summary_format):
    calls, handlers = groq_summary_mock

    def respond(stage, data):
        assert stage == "batch"
        heading = "Findings" if summary_format == "detailed" else None
        entry = batch_entry(data["segments"][-1], "Treatment helped adults only.", heading=heading)
        entry["evidence"].append({"segment_id": data["segments"][0]["id"], "excerpt": "A control group was established."})
        unsupported = batch_entry(data["segments"][-1], "Children benefited.", heading=heading, excerpt="Children benefited.")
        return completed({"entries": [entry, unsupported]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes, summary_format)
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["format"], result["filename"], result["provider"], result["status"]) == (
        summary_format, "summary-notes.pdf", "groq", "completed",
    )
    assert result["sections"] == [{
        "heading": "Findings" if summary_format == "detailed" else None,
        "entries": [{"text": "Treatment helped adults only.", "page_numbers": [1, 4]}],
    }]
    assert [stage for stage, _ in calls] == ["batch"]


def test_gemini_key_routes_only_short_summaries(client, auth_headers, notes, groq_transport, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("test-google-key"))
    monkeypatch.setattr(settings, "gemini_model", "gemini-3.1-flash-lite")
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("test-groq-key"))
    hosts = []

    def respond(request):
        hosts.append(request.url.host)
        body = json.loads(request.content)
        if request.url.host == "generativelanguage.googleapis.com":
            assert request.url.path == "/v1beta/models/gemini-3.1-flash-lite:generateContent"
            assert request.headers["x-goog-api-key"] == "test-google-key"
            assert "authorization" not in request.headers and not request.url.query
            assert body["generationConfig"]["responseMimeType"] == "application/json"
            assert "entries" in body["generationConfig"]["responseJsonSchema"]["properties"]
            data = json.loads(body["contents"][0]["parts"][0]["text"])
            result = {"entries": [batch_entry(data["segments"][-1], "The treatment helped adults only.")]}
            return httpx.Response(200, json={"candidates": [{
                "finishReason": "STOP", "content": {"parts": [{"text": json.dumps(result)}]},
            }]})

        assert request.headers["Authorization"] == "Bearer test-groq-key"
        assert "x-goog-api-key" not in request.headers
        data = json.loads(body["messages"][1]["content"])
        return completed({"entries": [
            batch_entry(data["segments"][-1], "The treatment helped adults only.", heading="Findings"),
        ]})

    groq_transport["respond"] = respond
    short = summarize(client, auth_headers, notes)
    detailed = summarize(client, auth_headers, notes, "detailed")
    assert short.status_code == detailed.status_code == 200
    assert short.json()["provider"] == "gemini" and detailed.json()["provider"] == "groq"
    assert short.json()["sections"][0]["entries"][0]["page_numbers"] == [4]
    assert hosts == ["generativelanguage.googleapis.com", "api.groq.com"]


def test_pdf_line_wrap_is_accepted_by_local_quote_check(client, auth_headers, groq_summary_mock):
    project = make_project(client, auth_headers)["id"]
    uploaded = upload(client, project, auth_headers, "wrap.pdf", make_pdf(["The treatment helped\nadults only."]))
    assert uploaded.status_code == 201
    groq_summary_mock[1].append(lambda stage, data: completed({"entries": [
        batch_entry(data["segments"][0], "The treatment helped adults only.", excerpt="helped adults only"),
    ]}))
    response = summarize(client, auth_headers, uploaded.json()["id"])
    assert response.status_code == 200
    assert response.json()["sections"][0]["entries"][0]["page_numbers"] == [1]


def test_excess_short_entries_are_compacted_without_a_provider_call(client, auth_headers, notes, groq_summary_mock):
    calls, handlers = groq_summary_mock
    handlers.append(lambda stage, data: completed({"entries": [
        batch_entry(segment, segment["text"].strip()) for segment in data["segments"]
    ]}))
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200
    entries = response.json()["sections"][0]["entries"]
    assert [entry["page_numbers"] for entry in entries] == [[1, 2], [3, 4]]
    assert len(calls) == 1


def test_short_summary_ignores_heading_and_keeps_valid_citations(
    client, auth_headers, notes, groq_summary_mock,
):
    calls, handlers = groq_summary_mock

    def respond(stage, data):
        return completed({"entries": [
            batch_entry(data["segments"][0], "A control group was established.", heading="Summary"),
            batch_entry({"id": "P999_0", "text": "Invented source."}, "An invented claim."),
        ]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200
    assert response.json()["sections"] == [{
        "heading": None,
        "entries": [{"text": "A control group was established.", "page_numbers": [1]}],
    }]
    assert len(calls) == 1


@pytest.mark.parametrize("failure", [
    "rate_limit", "network_timeout", "malformed", "budget", "incomplete",
])
def test_failure_never_returns_a_partial_summary(client, auth_headers, notes, groq_summary_mock, failure, caplog, monkeypatch):
    calls, handlers = groq_summary_mock
    if failure == "budget":
        monkeypatch.setattr(document_summary, "BATCH_BYTES", 10)

    def respond(stage, data):
        if failure == "rate_limit":
            return httpx.Response(429, json={"error": {"message": "Private upstream diagnostic"}})
        if failure == "network_timeout":
            raise httpx.ReadTimeout("Private upstream diagnostic")
        if failure == "malformed":
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{broken"}}]})
        if stage == "batch":
            source = data["segments"][-1]
            entry = batch_entry(source, "Adults benefited.")
            if failure == "incomplete":
                return completed({"entries": [entry]}, finish="length")
            return completed({"entries": [entry]})
        assert False, f"Unexpected stage {stage}"

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    expected = {"rate_limit": 429, "network_timeout": 504, "budget": 422}.get(failure, 502)
    assert response.status_code == expected
    assert "sections" not in response.json()
    assert "Private upstream diagnostic" not in response.text + caplog.text
    assert "The treatment helped adults only" not in caplog.text and "synthetic-summary-groq-key" not in caplog.text
    if failure == "budget":
        assert not calls


def test_unauthorized_and_unready_documents_do_not_call_groq(client, auth_headers, notes, groq_summary_mock):
    assert summarize(client, {}, notes).status_code == 401
    assert summarize(client, auth_headers, "00000000-0000-0000-0000-000000000000").status_code == 404
    assert summarize(client, auth_headers, notes, "unsupported_format").status_code == 422
    user = {"username": "other_summary_owner", "email": "other-summary@example.com", "password": "Secure-password-123"}
    assert client.post("/api/auth/register", json=user).status_code == 201
    auth = client.post("/api/auth/login", json={key: user[key] for key in ("email", "password")}).json()
    assert summarize(client, {"Authorization": f"Bearer {auth['access_token']}"}, notes).status_code == 404
    with TestingSessionLocal() as db:
        doc = db.get(Document, UUID(notes))
        doc.processing_status = "processing"
        db.commit()
    assert summarize(client, auth_headers, notes).status_code == 409
    assert not groq_summary_mock[0]


def test_extraction_failure_and_missing_groq_config(client, auth_headers, notes, groq_summary_mock, monkeypatch):
    project = make_project(client, auth_headers)["id"]
    empty = upload(client, project, auth_headers, "image-only.pdf", make_pdf([""])).json()
    assert empty["processing_status"] == "failed"
    assert summarize(client, auth_headers, empty["id"]).status_code == 422
    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr(""))
    assert summarize(client, auth_headers, notes).status_code == 503
    assert not groq_summary_mock[0]


def test_indexing_failure_with_pages_can_summarize_and_return_insufficient_content(client, auth_headers, notes, groq_summary_mock):
    with TestingSessionLocal() as db:
        doc = db.get(Document, UUID(notes))
        doc.processing_status = "failed"
        db.commit()

    groq_summary_mock[1].append(lambda stage, data: completed({"entries": []}))
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_content" and response.json()["sections"] == []


def test_busy_summary_rejects_new_work_without_calling_groq(client, auth_headers, notes, groq_summary_mock, monkeypatch):
    from app.routers import documents

    class BusySlot:
        def locked(self):
            return True

    monkeypatch.setattr(documents, "summary_slot", BusySlot())
    assert summarize(client, auth_headers, notes).status_code == 429
    assert not groq_summary_mock[0]


def test_disconnect_cancels_active_http_request_and_skips_later_batches(client, auth_headers, notes, monkeypatch, groq_transport):
    from app.routers import documents

    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("synthetic-summary-groq-key"))
    monkeypatch.setattr(document_summary, "BATCH_BYTES", 155)
    active = []
    stopped = []

    async def respond(request):
        body = json.loads(request.content)
        segments = json.loads(body["messages"][1]["content"])["segments"]
        active.append(segments[0]["page_number"])
        try:
            await asyncio.Event().wait()
        finally:
            stopped.append(segments[0]["page_number"])

    async def simulate_disconnect(request):
        while not active:
            await asyncio.sleep(0.001)

    groq_transport["respond"] = respond
    monkeypatch.setattr(documents, "_wait_for_disconnect", simulate_disconnect)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 499
    assert sorted(active) == sorted(stopped) == [1, 2, 3]


def test_short_rate_limit_delay_retries_same_stage_once(client, auth_headers, notes, groq_summary_mock):
    calls, handlers = groq_summary_mock

    def respond(stage, data):
        assert stage == "batch"
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return completed({"entries": []})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_content"
    assert len(calls) == 2 and calls[0] == calls[1]


@pytest.mark.parametrize("oversize_status", [413, 429, None])
def test_large_batch_falls_back_to_bounded_parallel_drafts_when_needed(
    client, auth_headers, notes, groq_summary_mock, monkeypatch, oversize_status,
):
    calls, handlers = groq_summary_mock
    monkeypatch.setattr(document_summary, "FALLBACK_BATCH_BYTES", 155)
    if oversize_status is None:
        monkeypatch.setattr(document_summary, "BATCH_BYTES", 155)
    active = 0
    peak = 0

    async def respond(stage, data):
        nonlocal active, peak
        if stage == "merge":
            drafts = data["entries"]
            assert [draft["text"] for draft in drafts] == [
                "A control group was established.", "This page describes the experimental setup.",
                "Initial figures were collected on Monday.", "Final finding: the treatment helped adults only. Children did not benefit.",
            ]
            return completed({"entries": [{
                "heading": None, "text": "Overview of the study.",
                "entry_ids": [drafts[0]["id"], drafts[-1]["id"]],
            }]})
        if len(data["segments"]) > 1:
            if oversize_status is not None:
                return httpx.Response(oversize_status, headers={"Retry-After": "300"}, json={
                    "error": {"message": "Request too large for model on tokens per minute"},
                })
            return completed({"entries": [batch_entry(data["segments"][0], "A control group was established.")]})
        active += 1
        peak = max(active, peak)
        await asyncio.sleep(0.01)
        active -= 1
        segment, = data["segments"]
        return completed({"entries": [batch_entry(segment, segment["text"].strip())]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200, response.text
    entry = response.json()["sections"][0]["entries"][0]
    assert [stage for stage, _ in calls] == ["batch"] * (4 if oversize_status is None else 5) + ["merge"]
    assert peak == (3 if oversize_status is None else 1)
    assert entry["page_numbers"] == [1, 4]


def test_twenty_pages_fit_one_request(client, auth_headers, notes, groq_summary_mock):
    calls, handlers = groq_summary_mock
    long_text = "A later reading study replicated the primary outcome in adult learners. " * 49
    with TestingSessionLocal() as db:
        db.add_all(DocumentPage(document_id=UUID(notes), page_number=page, content=long_text) for page in range(5, 21))
        db.commit()
    def respond(stage, data):
        segments = {segment["page_number"]: segment for segment in data["segments"]}
        return completed({"entries": [
            batch_entry(segments[1], "A control group was established."),
            batch_entry(segments[9], "A later reading study replicated the finding."),
            batch_entry(segments[20], "The replication was documented in adult learners."),
        ]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200, response.text
    assert len(calls) == 1 and calls[0][0] == "batch"
    assert {segment["page_number"] for segment in calls[0][1]["segments"]} == set(range(1, 21))
    assert [entry["page_numbers"] for entry in response.json()["sections"][0]["entries"]] == [[1, 9], [20]]


def test_short_summary_redrafts_a_page_eleven_only_answer(client, auth_headers, notes, groq_summary_mock):
    calls, handlers = groq_summary_mock
    with TestingSessionLocal.begin() as db:
        db.add_all(DocumentPage(
            document_id=UUID(notes), page_number=page,
            content=f"Topic {page} explains a distinct course concept in the notes.",
        ) for page in range(5, 15))

    def respond(stage, data):
        assert stage == "batch"
        segments = {segment["page_number"]: segment for segment in data["segments"]}
        if len(segments) == 14:
            return completed({"entries": [batch_entry(segments[11], "A single worked indexing example.")]})
        page = min(segments)
        return completed({"entries": [batch_entry(segments[page], f"An overview of topic {page}.")]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200, response.text
    assert [stage for stage, _ in calls] == ["batch"] * 4
    entries = response.json()["sections"][0]["entries"]
    assert [entry["page_numbers"] for entry in entries] == [[1, 6], [11]]
    assert "worked indexing example" not in response.json()["sections"][0]["entries"][1]["text"]


def test_failed_merge_returns_cited_drafts_without_retry(client, auth_headers, notes, groq_summary_mock, monkeypatch):
    calls, handlers = groq_summary_mock
    monkeypatch.setattr(document_summary, "BATCH_BYTES", 155)

    def respond(stage, data):
        if stage == "merge":
            return httpx.Response(502)
        segment, = data["segments"]
        return completed({"entries": [batch_entry(segment, segment["text"].strip())]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200, response.text
    assert [stage for stage, _ in calls] == ["batch"] * 4 + ["merge"]
    entries = response.json()["sections"][0]["entries"]
    assert [entry["page_numbers"] for entry in entries] == [[1, 2], [3, 4]]
