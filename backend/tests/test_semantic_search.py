from uuid import UUID

import pytest
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk, Project
from app import rebuild_vectors
from app.services.document_index import index_document
from app.services.embedding_service import embedding_service
from app.services.vector_store import get_vector_store
from conftest import TestingSessionLocal, register_user, test_engine
from test_document_extraction import make_pdf, make_project, upload


@pytest.fixture
def indexed_pdf(client, auth_headers):
    project_id = make_project(client, auth_headers)["id"]
    pdf = make_pdf(["Plate tectonics explains how continents move.", "Plants use chlorophyll to capture light."])
    response = upload(client, project_id, auth_headers, "biology.pdf", pdf)
    assert response.status_code == 201
    document = response.json()
    assert document["processing_status"] == "completed"
    return project_id, document["id"]


def search(client, headers, project_id, query="How does chlorophyll work?", **options):
    return client.post(f"/api/projects/{project_id}/search", headers=headers, json={"query": query, **options})


def test_search_ranks_chunks_and_returns_page_metadata(client, auth_headers, indexed_pdf, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "min_similarity", 0.0)  # include orthogonal control
    project_id, document_id = indexed_pdf
    response = search(client, auth_headers, project_id, "  How does chlorophyll work?  ", top_k=2)
    assert response.status_code == 200
    assert response.json()["query"] == "How does chlorophyll work?"
    first, second = response.json()["results"]
    assert first["page_number"] == 2 and second["page_number"] == 1
    assert first["document_name"] == "biology.pdf" and first["document_id"] == document_id
    assert first["chunk_text"] == "Plants use chlorophyll to capture light."
    assert first["similarity_score"] > second["similarity_score"]
    with TestingSessionLocal() as db:
        chunk = db.get(DocumentChunk, UUID(first["chunk_id"]))
        assert chunk.page_number == 2 and chunk.project_id == UUID(project_id)


def test_search_auth_and_project_isolation(client, auth_headers, indexed_pdf):
    project_id, _ = indexed_pdf
    assert search(client, {}, project_id).status_code == 401
    endpoint = "/api/auth"
    user = {"username": "other_searcher", "email": "other@example.com", "password": "Secure-password-123"}
    register_user(client, user)
    token = client.post(f"{endpoint}/login", json={k: user[k] for k in ["email", "password"]}).json()["access_token"]
    assert search(client, {"Authorization": f"Bearer {token}"}, project_id).status_code == 404
    another_project = make_project(client, auth_headers)["id"]
    assert search(client, auth_headers, another_project).json()["results"] == []


@pytest.mark.parametrize("payload", [
    {"query": ""}, {"query": "  "}, {"query": "x" * 513},
    {"query": "valid", "top_k": 0}, {"query": "valid", "top_k": 26}, {"query": "valid", "top_k": "5"},
])
def test_search_validates_input(client, auth_headers, payload):
    project_id = make_project(client, auth_headers)["id"]
    response = client.post(f"/api/projects/{project_id}/search", json=payload, headers=auth_headers)
    assert response.status_code == 422


@pytest.mark.parametrize("damage", ["missing", "corrupted", "stale revision"])
def test_search_recovers_from_sql_and_reuses_good_index(client, auth_headers, indexed_pdf, monkeypatch, damage):
    project_id, _ = indexed_pdf
    store = get_vector_store()
    path = store.path(UUID(project_id))
    if damage == "missing":
        path.unlink()
    else:
        data = bytearray(path.read_bytes())
        if damage == "corrupted":
            data[-1] ^= 1
        else:
            data[len(b"STUDY-FAISS-2\n")] ^= 1
        path.write_bytes(data)

    encode = embedding_service.model.encode
    batch_sizes = []

    def record_encode(texts, **kwargs):
        batch_sizes.append(len(texts))
        return encode(texts, **kwargs)

    monkeypatch.setattr(embedding_service.model, "encode", record_encode)
    first = search(client, auth_headers, project_id)
    second = search(client, auth_headers, project_id)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["results"][0]["page_number"] == 2
    assert path.is_file()
    assert batch_sizes == [2, 1, 1]


def test_reindex_and_delete_remove_vectors_and_chunks(client, auth_headers, indexed_pdf):
    project_id, document_id = map(UUID, indexed_pdf)
    store = get_vector_store()
    with store.lock(project_id), TestingSessionLocal() as db:
        project = db.get(Project, project_id)
        document = db.get(Document, document_id)
        index_document(db, project, document, store)
        assert len(db.scalars(select(DocumentChunk)).all()) == 2
        assert store.load(project_id, project.vector_revision).ntotal == 2

    second = upload(client, project_id, auth_headers, "other.txt", b"Glaciers carve valleys.").json()
    assert client.delete(f"/api/documents/{document_id}", headers=auth_headers).status_code == 204
    assert [row["document_name"] for row in search(client, auth_headers, project_id, "Glaciers").json()["results"]] == ["other.txt"]
    with TestingSessionLocal() as db:
        project = db.get(Project, project_id)
        assert store.load(project_id, project.vector_revision).ntotal == 1
        assert not db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id)).all()

    assert client.delete(f"/api/documents/{second['id']}", headers=auth_headers).status_code == 204
    assert search(client, auth_headers, project_id).json()["results"] == []
    assert not store.path(project_id).exists()


def test_failed_index_commit_preserves_source_and_recovers_previous_index(client, auth_headers, indexed_pdf, monkeypatch):
    project_id, _ = indexed_pdf
    store = get_vector_store()
    save, commit = store.save, Session.commit
    published = False

    def track_save(*args):
        nonlocal published
        save(*args)
        published = True

    def fail_commit(session):
        nonlocal published
        if published:
            published = False
            raise RuntimeError("simulated failure after writing vectors")
        return commit(session)

    with monkeypatch.context() as patch:
        patch.setattr(store, "save", track_save)
        patch.setattr(Session, "commit", fail_commit)
        response = upload(client, project_id, auth_headers, "new.txt", b"New document.")

    document = response.json()
    assert response.status_code == 201 and document["processing_status"] == "failed"
    assert "vector index" in document["processing_error"]
    pages = client.get(f"/api/documents/{document['id']}/pages/", headers=auth_headers).json()
    assert pages["pages"] == [{"page_number": 1, "content": "New document."}]
    with TestingSessionLocal() as db:
        stored = db.get(Document, UUID(document["id"]))
        assert not stored.chunks
    results = search(client, auth_headers, project_id).json()["results"]
    assert {row["document_name"] for row in results} == {"biology.pdf"}


def test_backfill_indexes_phase_three_pages_and_project_delete_discards_index(
    client, auth_headers, indexed_pdf, monkeypatch
):
    project_id, _ = indexed_pdf
    project_uuid = UUID(project_id)
    store = get_vector_store()
    with TestingSessionLocal() as db:
        db.execute(delete(DocumentChunk).where(DocumentChunk.project_id == project_uuid))
        db.get(Project, project_uuid).vector_revision = None
        db.commit()
    store.discard(project_uuid)

    assert search(client, auth_headers, project_id).json()["results"] == []
    monkeypatch.setattr(rebuild_vectors, "get_engine", lambda: test_engine)
    monkeypatch.setattr("sys.argv", ["rebuild_vectors", project_id, "--backfill"])
    rebuild_vectors.main()
    assert search(client, auth_headers, project_id).json()["results"][0]["page_number"] == 2

    assert client.delete(f"/api/projects/{project_id}", headers=auth_headers).status_code == 204
    assert not store.path(project_uuid).exists()
    assert search(client, auth_headers, project_id).status_code == 404
    with TestingSessionLocal() as db:
        assert not db.scalars(select(DocumentChunk)).all()


def test_repeat_reprocess(indexed_pdf, monkeypatch):
    project_id, document_id = indexed_pdf
    monkeypatch.setattr(rebuild_vectors, "get_engine", lambda: test_engine)
    monkeypatch.setattr("sys.argv", ["rebuild_vectors", project_id, "--reprocess"])
    for _ in range(2):
        rebuild_vectors.main()
        with TestingSessionLocal() as db:
            doc = db.get(Document, UUID(document_id))
            assert doc.processing_status == "completed" and len(doc.chunks) == 2
            assert doc.project_id == UUID(project_id)


def test_hybrid_and_scoped_keywords(client, auth_headers, indexed_pdf, monkeypatch):
    from app.config import get_settings
    from app.services.hybrid import fuse, lexical_index
    settings = get_settings()
    monkeypatch.setattr(settings, "min_similarity", 0.25)
    assert fuse([(1, 0.1), (2, 0.25)], "rare", lexical_index([(1, "rare")]), 20) == [2, 1]
    project, first = indexed_pdf
    second = upload(client, project, auth_headers, "rare.txt", b"chlorophyll rare").json()["id"]
    assert search(client, auth_headers, project, "rare", document_ids=[first]).json()["results"] == []
    assert search(client, auth_headers, project, "rare").json()["results"][0]["document_id"] == second


def test_heading_and_reranker(monkeypatch):
    from app.services import hybrid
    from app.services.document_index import embedding_text
    from app.services.embedding_service import query_input
    from app.config import get_settings
    from types import SimpleNamespace
    item = SimpleNamespace(chunk_text="body", start_char=8, end_char=12, document_id=1, page_number=1)
    assert embedding_text(item, "HEADING\nbody") == "HEADING\nbody"
    assert item.chunk_text == "body"
    monkeypatch.setattr(get_settings(), "embedding_model", "BAAI/bge-small-en-v1.5")
    assert query_input("topic").startswith("Represent this sentence")
    other = SimpleNamespace(**{**vars(item), "chunk_text": "different", "start_char": 20, "end_char": 29})
    monkeypatch.setattr(hybrid, "cross_encoder", lambda _: SimpleNamespace(predict=lambda pairs: [0, 1]))
    assert hybrid.finalize("q", [item, item, other], 1, True) == [other]
    monkeypatch.setattr(hybrid, "cross_encoder", lambda _: None)
    assert hybrid.finalize("q", [item, other], 1, True) == [item]
