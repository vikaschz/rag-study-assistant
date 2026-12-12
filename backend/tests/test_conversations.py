from datetime import datetime
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models import Conversation, ConversationMessage
from app.services.rag import INSUFFICIENT_ANSWER
from conftest import TestingSessionLocal
from test_chat import completion, indexed_project, mock_groq  # noqa: F401
from test_document_extraction import make_project


def conversations_url(project_id):
    return f"/api/projects/{project_id}/conversations"


def messages_url(conversation_id):
    return f"/api/conversations/{conversation_id}/messages"


def send(client, headers, project_id, question="What does chlorophyll do?", **options):
    return client.post(f"/api/projects/{project_id}/chat", headers=headers, json={"question": question, **options})


def test_create_list_and_append_messages(client, auth_headers, mock_groq):
    project_id = make_project(client, auth_headers)["id"]
    path = conversations_url(project_id)
    assert client.get(path, headers=auth_headers).json() == []

    first = client.post(path, headers=auth_headers)
    assert first.status_code == 201
    initial = first.json()
    conversation_id = initial["id"]
    assert initial["project_id"] == project_id and initial["title"] == "New conversation"
    assert client.get(messages_url(conversation_id), headers=auth_headers).json() == []
    other = client.post(path, headers=auth_headers).json()["id"]

    first_question = "What   is\n RAG? " + "Additional words. " * 8
    response = send(client, auth_headers, project_id, first_question, conversation_id=conversation_id)
    assert response.status_code == 200
    assert response.json()["conversation_id"] == conversation_id
    assert response.json()["answer"] == INSUFFICIENT_ANSWER
    second = send(client, auth_headers, project_id, "Another question", conversation_id=conversation_id)
    assert second.status_code == 200

    latest, older = client.get(path, headers=auth_headers).json()
    assert latest["id"] == conversation_id and older["id"] == other
    assert latest["title"] == " ".join(first_question.split())[:80].rstrip()
    assert latest["title"].startswith("What is RAG?")
    assert latest["created_at"] == initial["created_at"]
    assert datetime.fromisoformat(latest["updated_at"]) > datetime.fromisoformat(initial["updated_at"])
    assert "messages" not in latest

    history = client.get(messages_url(conversation_id), headers=auth_headers).json()
    assert [item["role"] for item in history] == ["user", "assistant", "user", "assistant"]
    assert [item["content"] for item in history] == [
        first_question.strip(), INSUFFICIENT_ANSWER, "Another question", INSUFFICIENT_ANSWER,
    ]
    assert all(item["sources"] == item["cited_source_ids"] == [] for item in history)
    assert history[0]["provider"] is None and history[1]["provider"] == "groq"
    assert not mock_groq[0]


def test_auto_creation_persists_citations_and_delete_preserves_search(client, auth_headers, indexed_project, mock_groq):
    project_id, document_id = indexed_project
    mock_groq[1].append(lambda _: completion([{"text": "Plants use chlorophyll to capture light.", "source_ids": ["S1"]}]))

    response = send(client, auth_headers, project_id)
    assert response.status_code == 200
    answer = response.json()
    conversation_id = answer["conversation_id"]
    assert answer["answer"].endswith("[S1]")
    assert answer["sources"][0]["document_id"] == document_id and answer["sources"][0]["page_number"] == 2

    user, assistant = client.get(messages_url(conversation_id), headers=auth_headers).json()
    assert user["content"] == "What does chlorophyll do?"
    assert assistant["content"] == answer["answer"]
    for field in ("sources", "cited_source_ids", "provider", "model"):
        assert assistant[field] == answer[field]

    assert client.delete(f"/api/conversations/{conversation_id}", headers=auth_headers).status_code == 204
    assert client.get(messages_url(conversation_id), headers=auth_headers).status_code == 404
    assert client.get(conversations_url(project_id), headers=auth_headers).json() == []
    with TestingSessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ConversationMessage)) == 0
    search = client.post(f"/api/projects/{project_id}/search", headers=auth_headers, json={"query": "chlorophyll"})
    assert search.status_code == 200 and search.json()["results"][0]["document_id"] == document_id


def test_source_snapshots_survive_document_deletion(client, auth_headers, indexed_project, mock_groq):
    project_id, document_id = indexed_project
    mock_groq[1].append(lambda _: completion([{"text": "Chlorophyll captures light.", "source_ids": ["S1"]}]))
    response = send(client, auth_headers, project_id).json()
    assert client.delete(f"/api/documents/{document_id}", headers=auth_headers).status_code == 204
    _, answer = client.get(messages_url(response["conversation_id"]), headers=auth_headers).json()
    assert answer["sources"] == response["sources"]


def test_project_deletion_cascades_to_conversations_and_messages(client, auth_headers):
    project_id = make_project(client, auth_headers)["id"]
    conversation_id = send(client, auth_headers, project_id).json()["conversation_id"]
    assert client.delete(f"/api/projects/{project_id}", headers=auth_headers).status_code == 204
    assert client.get(messages_url(conversation_id), headers=auth_headers).status_code == 404
    with TestingSessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Conversation)) == 0
        assert db.scalar(select(func.count()).select_from(ConversationMessage)) == 0


def test_history_endpoints_and_chat_enforce_owner_and_project(client, auth_headers, indexed_project, mock_groq):
    project_id, _ = indexed_project
    credentials = {"email": "other-history@example.com", "password": "Secure-password-123"}
    registered = client.post("/api/auth/register", json={"username": "other_history", **credentials})
    other_user_id = registered.json()["id"]
    login = client.post("/api/auth/login", json=credentials)
    other_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    other_project = make_project(client, other_headers)["id"]
    same_owner_project = make_project(client, auth_headers)["id"]
    mock_groq[1].append(lambda _: completion([{"text": "Chlorophyll captures light.", "source_ids": ["S1"]}]))
    conversation_id = send(client, auth_headers, project_id).json()["conversation_id"]
    other_convo = client.post(conversations_url(other_project), headers=other_headers).json()["id"]
    mock_groq[0].clear()

    project_url = conversations_url(project_id)
    history_url = messages_url(conversation_id)
    delete_url = f"/api/conversations/{conversation_id}"
    for method, url in (("POST", project_url), ("GET", project_url), ("GET", history_url), ("DELETE", delete_url)):
        assert client.request(method, url).status_code == 401
        response = client.request(method, url, headers=other_headers)
        assert response.status_code == 404 and "notes.pdf" not in response.text

    assert send(client, other_headers, project_id, conversation_id=conversation_id).status_code == 404
    assert send(client, other_headers, other_project, conversation_id=conversation_id).status_code == 404
    assert send(client, auth_headers, project_id, conversation_id=other_convo).status_code == 404
    assert send(client, auth_headers, same_owner_project, conversation_id=conversation_id).status_code == 404
    assert send(client, auth_headers, project_id, conversation_id=str(uuid4())).status_code == 404
    assert send(client, auth_headers, project_id, conversation_id="not-a-uuid").status_code == 422
    assert send(client, auth_headers, project_id, request_id="not-a-uuid").status_code == 422
    assert not mock_groq[0]
    assert len(client.get(history_url, headers=auth_headers).json()) == 2

    with TestingSessionLocal() as db:
        saved = db.get(Conversation, UUID(conversation_id))
        assert saved.project_id == UUID(project_id) and saved.user_id != UUID(other_user_id)
        db.add(Conversation(title="Wrong owner", project_id=UUID(project_id), user_id=UUID(other_user_id)))
        with pytest.raises(IntegrityError):
            db.commit()


@pytest.mark.parametrize("existing_conversation", [False, True])
def test_failed_and_successful_retries_are_safe(client, auth_headers, indexed_project, mock_groq, existing_conversation):
    project_id, _ = indexed_project
    path = conversations_url(project_id)
    options = {"request_id": str(uuid4())}
    if existing_conversation:
        original_conversation = client.post(path, headers=auth_headers).json()
        options["conversation_id"] = original_conversation["id"]

    def time_out(request):
        raise httpx.ReadTimeout("Simulated timeout", request=request)

    mock_groq[1].append(time_out)
    assert send(client, auth_headers, project_id, **options).status_code == 504
    if existing_conversation:
        assert client.get(path, headers=auth_headers).json() == [original_conversation]
        assert client.get(messages_url(options["conversation_id"]), headers=auth_headers).json() == []
    else:
        assert client.get(path, headers=auth_headers).json() == []

    mock_groq[1].append(lambda _: completion([{"text": "Chlorophyll captures light.", "source_ids": ["S1"]}]))
    success = send(client, auth_headers, project_id, **options)
    retry = send(client, auth_headers, project_id, **options)
    assert success.status_code == retry.status_code == 200
    assert success.json() == retry.json()
    conversation_id = success.json()["conversation_id"]
    assert len(client.get(path, headers=auth_headers).json()) == 1
    assert len(client.get(messages_url(conversation_id), headers=auth_headers).json()) == 2
    assert send(client, auth_headers, project_id, "A different question", **options).status_code == 409
    assert len(mock_groq[0]) == 2
