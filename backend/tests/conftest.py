import os
import re
import uuid

os.environ["DATABASE_URL"] = "sqlite+pysqlite://"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-that-is-not-used-outside-tests"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "30"
os.environ["GEMINI_API_KEY"] = ""

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app import main
from app.main import app
from app.services import document_storage
from app.services.embedding_service import embedding_service


class TestTokenizer:
    __test__ = False
    is_fast = True

    def num_special_tokens_to_add(self, pair=False):
        return 2

    def __call__(self, text, **kwargs):
        tokens = list(re.finditer(r"\w+|[^\w\s]", text))
        return {"input_ids": list(range(len(tokens))), "offset_mapping": [token.span() for token in tokens]}


class FakeEmbeddingModel:
    tokenizer = TestTokenizer()
    max_seq_length = 256

    def get_sentence_embedding_dimension(self):
        return 3

    def encode(self, texts, **kwargs):
        def vector(text):
            text = text.casefold()
            return [2, 0, 0] if "chlorophyll" in text else [0, 2, 0] if "tectonics" in text else [0, 0, 2]

        return np.asarray([vector(text) for text in texts])


test_engine = create_engine(
    "sqlite+pysqlite://",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(test_engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


TestingSessionLocal = sessionmaker(bind=test_engine, autoflush=False, autocommit=False, expire_on_commit=False)


def override_get_db():
    with TestingSessionLocal() as session:
        yield session


@pytest.fixture(autouse=True)
def isolated_database():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    app.dependency_overrides[get_db] = override_get_db
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(autouse=True)
def isolated_document_services(tmp_path, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "vector_storage_path", tmp_path / "vectors")
    monkeypatch.setattr(document_storage, "get_storage_root", lambda: tmp_path / "uploads")
    monkeypatch.setattr(embedding_service, "_model", FakeEmbeddingModel())
    monkeypatch.setattr(embedding_service, "_model_name", settings.embedding_model)


@pytest.fixture
def groq_transport(monkeypatch):
    handlers = {}

    async def dispatch(request):
        result = handlers["respond"](request)
        return await result if hasattr(result, "__await__") else result

    monkeypatch.setattr(main, "create_groq_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(dispatch)))
    return handlers


@pytest.fixture
def client(groq_transport):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def registered_user(client):
    response = client.post(
        "/api/auth/register",
        json={"username": f"learner_{uuid.uuid4().hex[:8]}", "email": f"{uuid.uuid4().hex}@example.com", "password": "Correct-Horse-123"},
    )
    assert response.status_code == 201
    return response.json()


@pytest.fixture
def auth_headers(client, registered_user):
    response = client.post(
        "/api/auth/login",
        json={"email": registered_user["email"], "password": "Correct-Horse-123"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
