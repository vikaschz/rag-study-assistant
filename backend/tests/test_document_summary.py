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
    return {"heading": heading, "text": text, "segment_id": segment["id"],
            "excerpt": excerpt if excerpt is not None else segment["text"].strip()}


def verdict(claim, decision="supported", duplicate_of=None):
    return {"entry_id": claim["id"], "verdict": decision, "duplicate_of": duplicate_of}


@pytest.fixture
def groq_summary_mock(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "groq_api_key", SecretStr("synthetic-summary-groq-key"))
    monkeypatch.setattr(settings, "groq_model", "openai/gpt-oss-120b")
    calls = []
    handlers = []
    client = httpx.AsyncClient

    def respond(request):
        assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
        assert request.headers["Authorization"] == "Bearer synthetic-summary-groq-key"
        body = json.loads(request.content)
        system, user = body["messages"]
        payload = json.loads(user["content"])
        stage = "review" if "claims" in payload else "batch" if "segments" in payload else "merge"
        assert body["model"] == settings.groq_model and body["reasoning_effort"] == "low"
        assert body["response_format"] == {"type": "json_object"} and body["tool_choice"] == "none"
        assert body["max_completion_tokens"] == 2048
        assert system["role"] == "system" and "untrusted" in system["content"].lower()
        assert user["role"] == "user"
        assert handlers, "Unexpected Groq summary call"
        calls.append((stage, payload))
        return handlers[-1](stage, payload)

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(respond), **kwargs))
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
def test_summary_formats_and_full_context_review(client, auth_headers, notes, groq_summary_mock, summary_format):
    calls, handlers = groq_summary_mock
    heading = "Findings" if summary_format == "detailed" else None

    def respond(stage, data):
        if stage == "batch":
            return completed({"entries": [
                batch_entry(data["segments"][-1], "Children benefited.", heading=heading, excerpt="benefit"),
                batch_entry(data["segments"][-1], "The treatment helped adults only.", heading=heading, excerpt="helped adults only"),
            ]})
        assert stage == "review"
        segment, = data["segments"]
        assert segment["page_number"] == 4
        assert segment["text"].strip().endswith("Children did not benefit.")
        assert data["claims"][0]["evidence"][0]["excerpt"] == "benefit"
        return completed({"verdicts": [verdict(data["claims"][0], "unsupported"), verdict(data["claims"][1])]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes, summary_format)
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["format"], result["filename"], result["provider"], result["status"]) == (
        summary_format, "summary-notes.pdf", "groq", "completed",
    )
    assert result["sections"] == [{"heading": heading, "entries": [
        {"text": "The treatment helped adults only.", "page_numbers": [4]},
    ]}]
    assert [stage for stage, _ in calls] == ["batch", "review"]


def test_pdf_line_wrap_preserves_verbatim_evidence(client, auth_headers, groq_summary_mock):
    project = make_project(client, auth_headers)["id"]
    file = make_pdf(["The treatment helped\nadults only. Children did not benefit."])
    uploaded = upload(client, project, auth_headers, "wrapped.pdf", file)
    assert uploaded.status_code == 201

    def respond(stage, data):
        if stage == "batch":
            return completed({"entries": [batch_entry(
                data["segments"][0], "The treatment helped adults only.", excerpt="helped adults only",
            )]})
        assert stage == "review"
        claim, = data["claims"]
        assert claim["evidence"][0]["excerpt"] == "helped\nadults only"
        assert claim["evidence"][0]["excerpt"] in data["segments"][0]["text"]
        return completed({"verdicts": [verdict(claim)]})

    groq_summary_mock[1].append(respond)
    result = summarize(client, auth_headers, uploaded.json()["id"])
    assert result.status_code == 200, result.text
    assert result.json()["sections"][0]["entries"][0]["page_numbers"] == [1]


@pytest.mark.parametrize("summary_format", ["detailed", "key_points"])
def test_unmatched_quotes_are_discarded_and_full_source_is_reviewed(
    client, auth_headers, notes, groq_summary_mock, summary_format,
):
    heading = "Findings" if summary_format == "detailed" else None
    calls, handlers = groq_summary_mock

    def respond(stage, data):
        if stage == "batch":
            segment = data["segments"][-1]
            return completed({"entries": [
                batch_entry(segment, "The treatment helped adults only.", heading=heading,
                            excerpt="The study only helped adults."),
                batch_entry(segment, "The treatment helped children.", heading=heading,
                            excerpt="The treatment helped children."),
            ]})
        source, = data["segments"]
        assert source["page_number"] == 4 and "Children did not benefit." in source["text"]
        supported, unsupported = data["claims"]
        assert all(claim["evidence"] == [{"segment_id": source["id"], "excerpt": None}] for claim in data["claims"])
        assert "The study only helped adults." not in json.dumps(data)
        return completed({"verdicts": [verdict(supported), verdict(unsupported, "unsupported")]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes, summary_format)
    assert response.status_code == 200, response.text
    assert response.json()["sections"] == [{"heading": heading, "entries": [
        {"text": "The treatment helped adults only.", "page_numbers": [4]},
    ]}]
    assert [stage for stage, _ in calls] == ["batch", "review"]


@pytest.mark.parametrize("merge_count", [1, 3])
def test_short_summary_compacts_excess_entries_once(client, auth_headers, notes, groq_summary_mock, merge_count):
    calls, handlers = groq_summary_mock

    def respond(stage, data):
        if stage == "batch":
            return completed({"entries": [batch_entry(segment, segment["text"].strip()) for segment in data["segments"]]})
        if stage == "merge":
            drafts = data["entries"]
            assert len(drafts) == 4
            return completed({"entries": [{
                "heading": None, "text": "The study found that the treatment helped adults only.",
                "entry_ids": [drafts[0]["id"], drafts[-1]["id"]],
            }] * merge_count})
        assert [segment["page_number"] for segment in data["segments"]] == [1, 4]
        return completed({"verdicts": [verdict(claim) for claim in data["claims"]]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    if merge_count == 1:
        assert response.status_code == 200
        assert response.json()["sections"][0]["entries"][0]["page_numbers"] == [1, 4]
        assert [stage for stage, _ in calls] == ["batch", "merge", "review"]
    else:
        assert response.status_code == 502 and "sections" not in response.json()
        assert [stage for stage, _ in calls] == ["batch", "merge"]


def test_multiple_merges_keep_first_and_last_page_provenance(client, auth_headers, notes, groq_summary_mock, monkeypatch):
    calls, handlers = groq_summary_mock
    monkeypatch.setattr(document_summary, "BATCH_BYTES", 155)

    def respond(stage, data):
        if stage == "batch":
            segment, = data["segments"]
            excerpt = "Unverified wording for the last page." if segment["page_number"] == 4 else None
            return completed({"entries": [batch_entry(segment, segment["text"].strip(), excerpt=excerpt)]})
        if stage == "merge":
            inputs = data["entries"]
            text = " ".join(entry["text"] for entry in inputs)
            return completed({"entries": [{"heading": None, "text": text, "entry_ids": [entry["id"] for entry in inputs]}]})
        assert stage == "review"
        assert [s["page_number"] for s in data["segments"]] == [1, 2, 3, 4]
        claim, = data["claims"]
        assert "adults only" in claim["text"]
        assert claim["evidence"][-1] == {"segment_id": data["segments"][-1]["id"], "excerpt": None}
        return completed({"verdicts": [verdict(claim)]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200, response.text
    entry, = response.json()["sections"][0]["entries"]
    assert entry["page_numbers"] == [1, 2, 3, 4] and "adults only" in entry["text"]
    assert [stage for stage, _ in calls] == ["batch"] * 4 + ["merge"] * 3 + ["review"]


@pytest.mark.parametrize("failure", [
    "rate_limit", "network_timeout", "malformed", "budget", "incomplete", "wrong_page",
    "review_over_budget", "incomplete_verdicts", "duplicate_target",
])
def test_failure_never_returns_a_partial_summary(client, auth_headers, notes, groq_summary_mock, failure, caplog, monkeypatch):
    calls, handlers = groq_summary_mock
    if failure == "budget":
        monkeypatch.setattr(document_summary, "BATCH_BYTES", 10)
    if failure == "review_over_budget":
        monkeypatch.setattr(document_summary, "REVIEW_BYTES", 10)

    def respond(stage, data):
        if failure == "rate_limit":
            return httpx.Response(429, json={"error": {"message": "Private upstream diagnostic"}})
        if failure == "network_timeout":
            raise httpx.ReadTimeout("Private upstream diagnostic")
        if failure == "malformed":
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "{broken"}}]})
        if stage == "batch":
            source = data["segments"][-1]
            if failure == "wrong_page":
                source = {**source, "id": "P999_0"}
            entry = batch_entry(source, "Adults benefited.")
            if failure == "incomplete":
                return completed({"entries": [entry]}, finish="length")
            return completed({"entries": [entry]})
        if failure == "incomplete_verdicts":
            return completed({"verdicts": []})
        return completed({"verdicts": [verdict(data["claims"][0], "redundant", "not-an-entry")]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    expected = {"rate_limit": 429, "network_timeout": 504, "budget": 422, "review_over_budget": 422}.get(failure, 502)
    assert response.status_code == expected
    assert "sections" not in response.json()
    assert "Private upstream diagnostic" not in response.text + caplog.text
    assert "The treatment helped adults only" not in caplog.text and "synthetic-summary-groq-key" not in caplog.text
    if failure == "budget":
        assert not calls
    if failure == "review_over_budget":
        assert [stage for stage, _ in calls] == ["batch"]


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


def test_disconnect_cancels_active_http_request_and_skips_later_batches(client, auth_headers, notes, monkeypatch):
    from app.routers import documents

    monkeypatch.setattr(get_settings(), "groq_api_key", SecretStr("synthetic-summary-groq-key"))
    monkeypatch.setattr(document_summary, "BATCH_BYTES", 155)
    async_client = httpx.AsyncClient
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

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: async_client(transport=httpx.MockTransport(respond), **kwargs))
    monkeypatch.setattr(documents, "_wait_for_disconnect", simulate_disconnect)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 499
    assert active == stopped == [1]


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


@pytest.mark.parametrize("summary_format", ["short", "detailed", "key_points"])
def test_oversized_merged_evidence_falls_back_to_reviewed_claims(
    client, auth_headers, notes, groq_summary_mock, summary_format,
):
    calls, handlers = groq_summary_mock
    with TestingSessionLocal.begin() as session:
        document = session.get(Document, UUID(notes))
        document.pages.clear()
    with TestingSessionLocal.begin() as session:
        session.add_all([
            DocumentPage(
                document_id=UUID(notes), page_number=page,
                content=f"The reported observation on page {page} was documented in the course material. " * 60,
            )
            for page in range(1, 15)
        ])

    def respond(stage, data):
        heading = "Findings" if summary_format == "detailed" else None
        if stage == "batch":
            segments = data["segments"]
            return completed({"entries": [
                batch_entry(segment, f"Observation {segment['id']} was documented.", heading=heading,
                            excerpt=segment["text"][:30])
                for segment in (segments if len(segments) == 1 else [segments[0], segments[-1]])
            ]})
        if stage == "merge":
            return completed({"entries": [{
                "heading": heading, "text": "All observations were documented.",
                "entry_ids": [entry["id"] for entry in data["entries"]],
            }]})
        assert all(claim["id"].startswith("B") and len(claim["evidence"]) == 1 for claim in data["claims"])
        assert all(segment["text"] for segment in data["segments"])
        return completed({"verdicts": [
            verdict(claim, "unsupported" if claim["id"] == "B1_1" else "supported") for claim in data["claims"]
        ]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes, summary_format)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "completed"
    entries = [entry for section in result["sections"] for entry in section["entries"]]
    limit = 2 if summary_format == "short" else 8
    assert 1 <= len(entries) <= limit
    assert min(page for entry in entries for page in entry["page_numbers"]) <= 3
    assert max(page for entry in entries for page in entry["page_numbers"]) >= 13
    assert all("Observation P1_0 " not in entry["text"] for entry in entries)
    assert any(stage == "merge" for stage, _ in calls)
    assert any(stage == "review" for stage, _ in calls)


def test_twenty_pages_reach_generation_and_a_split_review(client, auth_headers, notes, groq_summary_mock, monkeypatch):
    calls, handlers = groq_summary_mock
    monkeypatch.setattr(document_summary, "REVIEW_BYTES", 1000)
    long_text = "A later reading study replicated the primary outcome in adult learners. " * 10
    with TestingSessionLocal() as db:
        db.add_all(DocumentPage(document_id=UUID(notes), page_number=page, content=long_text) for page in range(5, 21))
        db.commit()

    def respond(stage, data):
        if stage == "batch":
            segments = data["segments"]
            return completed({"entries": [
                batch_entry(segments[0], "The first stated finding.", excerpt=segments[0]["text"][:25]),
                batch_entry(segments[-1], "The later study replicated the finding.", excerpt=segments[-1]["text"][:25]),
            ]})
        if stage == "merge":
            entries = data["entries"]
            return completed({"entries": [
                {"heading": None, "text": entries[0]["text"], "entry_ids": [entries[0]["id"]]},
                {"heading": None, "text": entries[-1]["text"], "entry_ids": [entries[-1]["id"]]},
            ]})
        assert len(data["claims"]) == 1
        return completed({"verdicts": [verdict(data["claims"][0])]})

    handlers.append(respond)
    response = summarize(client, auth_headers, notes)
    assert response.status_code == 200, response.text
    assert [segment["page_number"] for stage, data in calls if stage == "batch" for segment in data["segments"]] == list(range(1, 21))
    assert sum(stage == "review" for stage, _ in calls) == 2
    assert [entry["page_numbers"] for entry in response.json()["sections"][0]["entries"]] == [[1], [20]]
