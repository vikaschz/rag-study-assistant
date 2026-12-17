import os
import re
import uuid
from unittest.mock import MagicMock

os.environ["SMTP_USERNAME"] = "sender@example.com"
os.environ["SMTP_PASSWORD"] = "mock-smtp-password"
os.environ["SMTP_FROM_EMAIL"] = "sender@example.com"
os.environ["SMTP_HOST"] = "smtp.gmail.com"
os.environ["SMTP_PORT"] = "587"
os.environ["DATABASE_URL"] = "sqlite+pysqlite://"
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-that-is-not-used-outside-tests"
os.environ["JWT_ALGORITHM"] = "HS256"
os.environ["ACCESS_TOKEN_EXPIRE_MINUTES"] = "30"
os.environ["GEMINI_API_KEY"] = ""
# Keep synthetic throughput tests independent of the developer's account limits.
os.environ["GROQ_MAX_CONCURRENCY"] = "2"
os.environ["GROQ_TPM"] = "1000000"
os.environ["GROQ_RPM"] = "1000"
os.environ["LLM_PROVIDER"] = "groq"
os.environ["GROQ_API_KEY"] = ""
# Never use local task overrides or credentials in the mocked API suite.
for prefix in ("CHAT", "QUIZ", "SUMMARY", "SHORT_SUMMARY", "KEY_POINTS_SUMMARY", "DETAILED_SUMMARY", "EXAM"):
    for suffix in ("PROVIDER", "MODEL", "API_KEY"):
        os.environ[f"{prefix}_{suffix}"] = ""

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


@pytest.fixture(autouse=True)
def smtp(monkeypatch):
    factory = MagicMock()
    monkeypatch.setattr("smtplib.SMTP", factory)
    return factory.return_value.__enter__.return_value


@pytest.fixture
def client(groq_transport, smtp):
    with TestClient(app) as test_client:
        test_client.smtp = smtp
        yield test_client


def last_code(client):
    message = client.smtp.send_message.call_args.args[0]
    return re.search(r"\b[0-9]{6}\b", message.get_content()).group()


def register_user(client, payload):
    sent = client.post("/api/auth/register", json=payload)
    assert sent.status_code == 202
    verified = client.post("/api/auth/register/verify", json={
        "registration_id": sent.json()["registration_id"], "otp": last_code(client),
    })
    assert verified.status_code == 200
    profile = client.get("/api/auth/me", headers={"Authorization": f"Bearer {verified.json()['access_token']}"})
    assert profile.status_code == 200
    return profile.json()


@pytest.fixture
def registered_user(client):
    return register_user(client, {
        "username": f"learner_{uuid.uuid4().hex[:8]}", "email": f"{uuid.uuid4().hex}@example.com",
        "password": "Correct-Horse-123",
    })


@pytest.fixture
def auth_headers(client, registered_user):
    response = client.post(
        "/api/auth/login",
        json={"email": registered_user["email"], "password": "Correct-Horse-123"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
