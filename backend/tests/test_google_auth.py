from time import time
from unittest.mock import ANY, Mock

import pytest
from google.auth.exceptions import GoogleAuthError, TransportError

from app.config import get_settings
from app.services import google_auth
from app.services.security import decode_access_token


@pytest.fixture
def verifier(monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", "test-client")
    mock = Mock(return_value={
        "sub": "subject-1", "email": "Student@example.com", "email_verified": True,
        "name": "Jane Doe", "picture": "https://example.com/avatar",
        "aud": "test-client", "iss": "https://accounts.google.com", "exp": int(time()) + 3600,
    })
    monkeypatch.setattr(google_auth.id_token, "verify_oauth2_token", mock)
    return mock


def sign_in(client):
    return client.post("/api/auth/google", json={"credential": "mock-id-token"})


def test_google_registration_and_return_by_subject(client, verifier, smtp):
    response = sign_in(client)
    verifier.assert_called_once_with("mock-id-token", ANY, audience="test-client")
    assert response.status_code == 200
    session = response.json()
    assert session["token_type"] == "bearer"
    token = session["access_token"]
    profile = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert decode_access_token(token)["sub"] == profile["id"]
    assert profile["email"] == "student@example.com"
    assert profile["username"].startswith("jane_doe_")
    assert set(profile) == {"id", "username", "email", "created_at"}
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer mock-id-token"}).status_code == 401
    assert client.post("/api/auth/login", json={
        "email": profile["email"], "password": "mock-id-token",
    }).status_code == 401

    verifier.return_value["sub"] = "different-subject"
    assert sign_in(client).status_code == 409
    verifier.return_value.update(sub="subject-1", email="changed@example.com")
    again = sign_in(client).json()
    assert decode_access_token(again["access_token"])["sub"] == profile["id"]
    smtp.send_message.assert_not_called()


def test_no_link_by_email(client, verifier, registered_user):
    verifier.return_value["email"] = registered_user["email"].upper()
    assert sign_in(client).status_code == 409
    login = client.post("/api/auth/login", json={
        "email": registered_user["email"], "password": "Correct-Horse-123",
    })
    assert decode_access_token(login.json()["access_token"])["sub"] == registered_user["id"]
    verifier.return_value["email"] = "new@example.com"
    assert decode_access_token(sign_in(client).json()["access_token"])["sub"] != registered_user["id"]


@pytest.mark.parametrize("overrides", [
    {"exp": int(time()) - 1}, {"aud": "another-client"}, {"iss": "another-issuer"},
    {"email_verified": False}, {"email_verified": "true"}, {"sub": ""}, {"email": "invalid"},
])
def test_invalid_claims(client, verifier, overrides):
    verifier.return_value.update(overrides)
    assert sign_in(client).status_code == 401


@pytest.mark.parametrize("failure, status", [
    (ValueError, 401), (GoogleAuthError, 401), (TransportError, 503),
])
def test_verification_errors(client, verifier, failure, status):
    verifier.side_effect = failure("mock-id-token")
    response = sign_in(client)
    assert response.status_code == status
    assert "mock-id-token" not in response.text


def test_missing_configuration_and_spoofed_profile(client, verifier, monkeypatch):
    monkeypatch.setattr(get_settings(), "google_client_id", "")
    assert sign_in(client).status_code == 503
    assert client.post("/api/auth/google", json={
        "credential": "token", "email": "spoof@example.com",
    }).status_code == 422
    verifier.assert_not_called()


def test_google_user_cannot_read_password_users_documents(client, auth_headers, verifier):
    project = client.post("/api/projects/", headers=auth_headers, json={"name": "Private"}).json()
    path = f"/api/projects/{project['id']}/documents/"
    document = client.post(path, headers=auth_headers, files={"file": ("notes.txt", b"private text")}).json()
    resource = f"/api/documents/{document['id']}"
    google = {"Authorization": f"Bearer {sign_in(client).json()['access_token']}"}
    assert client.get(path, headers=google).status_code == 404
    assert client.get(resource, headers=google).status_code == 404
    assert client.get(resource, headers=auth_headers).status_code == 200
