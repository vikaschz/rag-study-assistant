from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import numpy as np
import pytest
from filelock import Timeout

from app.models import DocumentPage
from app.services import embedding_service as embeddings
from app.services.text_chunker import chunk_page
from app.services.vector_store import VectorStore
from conftest import FakeEmbeddingModel, TestTokenizer


def make_chunks(text, *, size=6, overlap=1, minimum=2, page_number=4, document_id=None, project_id=None):
    page = DocumentPage(document_id=document_id or uuid4(), page_number=page_number, content=text)
    return chunk_page(page, project_id or uuid4(), TestTokenizer(), size=size, overlap=overlap, minimum=minimum)


@pytest.mark.parametrize("text", ["", "   \n\t"])
def test_empty_page_has_no_chunks(text):
    assert make_chunks(text) == []


def test_short_unicode_page_keeps_source_offsets_and_metadata():
    text = "  Café — 学习, délicieux.  "
    document_id, project_id = uuid4(), uuid4()
    chunks = make_chunks(text, document_id=document_id, project_id=project_id)
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.chunk_text == text.strip() == text[chunk.start_char:chunk.end_char]
    assert (chunk.page_number, chunk.chunk_index, chunk.document_id, chunk.project_id) == (
        4, 0, document_id, project_id
    )


@pytest.mark.parametrize("separator", ["\n\n", ". ", "\n"])
def test_prefers_paragraph_sentence_and_line_breaks(separator):
    text = f"First section has words{separator}Another section with many more words here"
    chunks = make_chunks(text)
    assert chunks[0].chunk_text == "First section has words" + ("." if separator.startswith(".") else "")


def test_long_chunks_overlap_stay_on_page_and_are_deterministic():
    text = " ".join(f"word{i}" for i in range(31))
    document_id, project_id = uuid4(), uuid4()
    options = dict(size=8, overlap=3, minimum=5, document_id=document_id, project_id=project_id)
    chunks = make_chunks(text, **options)
    next_page = make_chunks("A completely different page", page_number=5, **options)
    assert chunks == make_chunks(text, **options)
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
    assert all(chunk.page_number == 4 and chunk.chunk_text == text[chunk.start_char:chunk.end_char] for chunk in chunks)
    assert all(5 <= len(chunk.chunk_text.split()) <= 8 for chunk in chunks)
    assert all(a.chunk_text.split()[-3:] == b.chunk_text.split()[:3] for a, b in zip(chunks, chunks[1:]))
    assert chunks[-1].chunk_text.endswith("word30")
    assert next_page[0].page_number == 5 and next_page[0].chunk_index == 0
    assert all("different" not in chunk.chunk_text for chunk in chunks)


def test_embedding_model_loaded_once_and_reused_for_batches(monkeypatch):
    calls = []
    model = FakeEmbeddingModel()
    encode = model.encode
    service = embeddings.EmbeddingService()

    def load(name):
        calls.append(name)
        return model

    def record_encode(texts, **kwargs):
        assert kwargs["batch_size"] == 32
        return encode(texts, **kwargs)

    monkeypatch.setattr(embeddings, "_load_model", load)
    monkeypatch.setattr(model, "encode", record_encode)
    vectors = service.embed(["chlorophyll", "tectonics"])
    assert vectors.dtype == np.float32 and vectors.shape == (2, 3)
    np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), [1, 1])
    assert service.embed([]).shape == (0, 3)
    assert len(calls) == 1
    with pytest.raises(ValueError, match="blank"):
        service.embed([" "])


@pytest.mark.parametrize("bad_vector", [[[1, 2]], [[0, 0, 0]], [[1, 2, np.nan]]])
def test_embedding_rejects_invalid_outputs(monkeypatch, bad_vector):
    service = embeddings.embedding_service
    monkeypatch.setattr(service.model, "encode", lambda *args, **kwargs: bad_vector)
    with pytest.raises(ValueError):
        service.embed(["input"])


def test_faiss_ranking_add_delete_and_reload(tmp_path):
    store = VectorStore(tmp_path)
    project, revision = uuid4(), uuid4()
    query = np.array([[1, 0]], dtype=np.float32)
    with store.lock(project):
        index = store.create(2)
        store.add(index, [9, 42], np.array([[0.6, 0.8], [1, 0]], dtype=np.float32))
        with pytest.raises(ValueError):
            store.add(index, [50, 50], np.vstack([query, query]))
        assert index.ntotal == 2
        assert store.search(index, query, 20) == [(42, 1.0), (9, pytest.approx(0.6))]
        store.save(project, revision, index)
        reloaded = VectorStore(tmp_path).load(project, revision, 2)
        assert store.load(project, uuid4(), 2) is None
        assert store.load(project, revision, 3) is None
        store.remove(reloaded, [42])
        assert store.search(reloaded, query, 2) == [(9, pytest.approx(0.6))]
        store.remove(reloaded, [9])
        assert store.search(reloaded, query, 2) == []


def test_vector_lock_serializes_same_project_only(tmp_path):
    store = VectorStore(tmp_path)
    project = uuid4()

    def try_locks():
        with pytest.raises(Timeout), store.lock(project).acquire(timeout=0):
            pytest.fail("The same project was acquired by two callers")
        with store.lock(uuid4()).acquire(timeout=0):
            pass

    with ThreadPoolExecutor() as executor, store.lock(project):
        executor.submit(try_locks).result(timeout=5)
