import smtplib
import uuid

import pytest
from sqlalchemy import select

from app.models import PendingRegistration, User
from app.services import registration
from app.services.security import decode_access_token, verify_password
from conftest import TestingSessionLocal, last_code

URL = "/api/auth/register"
SIGNUP = {"name": "Alex Rivera", "email": "Alex@example.com", "password": "example-password"}


@pytest.fixture
def clock(monkeypatch):
    now = [1000]
    monkeypatch.setattr(registration, "time", lambda: now[0])
    return now


def start(client):
    sent = client.post(URL, json=SIGNUP)
    assert sent.status_code == 202
    data = sent.json()
    assert set(data) == {"registration_id", "expires_in", "resend_in"}
    assert data["resend_in"] == 60 and data["expires_in"] == 300
    return {"registration_id": data["registration_id"]}


def verify(client, challenge, otp):
    return client.post(URL + "/verify", json={**challenge, "otp": otp})


def test_smtp_and_session_only_after_verification(client, smtp, monkeypatch, caplog):
    monkeypatch.setattr(registration.secrets, "randbelow", lambda bound: 42)
    challenge = start(client)
    code = last_code(client)
    assert code == "000042"
    assert [call[0] for call in smtp.method_calls] == ["starttls", "login", "send_message"]
    assert smtp.starttls.call_args.kwargs["context"].check_hostname
    message = smtp.send_message.call_args.args[0]
    assert message["To"] == "alex@example.com"
    assert message["From"] == "sender@example.com"
    assert SIGNUP["password"] not in message.get_content()
    credentials = {key: SIGNUP[key] for key in ("email", "password")}
    assert client.post("/api/auth/login", json=credentials).status_code == 401
    with TestingSessionLocal() as db:
        assert db.scalar(select(User)) is None
        row = db.scalar(select(PendingRegistration))
        assert row.otp_hash != code and len(row.otp_hash) == 64
        assert verify_password(SIGNUP["password"], row.hashed_password)
    verified = verify(client, challenge, code)
    assert verified.status_code == 200
    token = verified.json()["access_token"]
    profile = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    assert profile["username"] == SIGNUP["name"]
    assert profile["id"] == decode_access_token(token)["sub"]
    assert verify(client, challenge, code).status_code == 410
    assert client.post("/api/auth/login", json=credentials).status_code == 200
    assert client.post(URL, json={**SIGNUP, "email": "alex@example.com"}).status_code == 409
    smtp.send_message.assert_called_once()
    assert code not in caplog.text and SIGNUP["password"] not in caplog.text


def test_cooldown_rotation_and_expiry(client, clock):
    challenge = start(client)
    old = last_code(client)
    clock[0] += 59
    assert client.post(URL, json=SIGNUP).status_code == 429
    blocked = client.post(URL + "/resend", json=challenge)
    assert blocked.status_code == 429 and blocked.headers["retry-after"] == "1"
    clock[0] += 1
    assert client.post(URL + "/resend", json=challenge).status_code == 202
    new = last_code(client)
    assert old != new
    assert verify(client, challenge, old).status_code == 400
    clock[0] += 299
    assert verify(client, challenge, new).status_code == 200


def test_expiry_removes_pending_account(client, clock):
    challenge = start(client)
    clock[0] += 300
    assert verify(client, challenge, last_code(client)).status_code == 410
    with TestingSessionLocal() as db:
        assert db.scalar(select(PendingRegistration)) is None
        assert db.scalar(select(User)) is None
    assert start(client) != challenge


def test_five_attempts_per_code(client, clock):
    challenge = start(client)
    correct = last_code(client)
    wrong = "111111" if correct != "111111" else "222222"
    assert verify(client, challenge, "12345").status_code == 422
    for _ in range(4):
        assert verify(client, challenge, wrong).status_code == 400
    assert verify(client, challenge, wrong).status_code == 429
    assert verify(client, challenge, correct).status_code == 429
    clock[0] += 60
    assert client.post(URL + "/resend", json=challenge).status_code == 202
    assert verify(client, challenge, last_code(client)).status_code == 200


def test_smtp_failure_rolls_back_initial_and_resend(client, smtp, clock):
    smtp.send_message.side_effect = smtplib.SMTPException("private failure")
    response = client.post(URL, json=SIGNUP)
    assert response.status_code == 503 and "private failure" not in response.text
    with TestingSessionLocal() as db:
        assert db.scalar(select(PendingRegistration)) is None
        assert db.scalar(select(User)) is None
    smtp.send_message.side_effect = None
    challenge = start(client)
    code = last_code(client)
    clock[0] += 60
    smtp.login.side_effect = OSError()
    assert client.post(URL + "/resend", json=challenge).status_code == 503
    assert verify(client, challenge, code).status_code == 200


def test_new_registration_replaces_previous_challenge_and_password(client, clock):
    old = start(client)
    clock[0] += 60
    new = client.post(URL, json={**SIGNUP, "password": "different-password"}).json()
    code = last_code(client)
    assert verify(client, old, code).status_code == 410
    assert verify(client, {"registration_id": new["registration_id"]}, code).status_code == 200
    assert client.post("/api/auth/login", json=SIGNUP).status_code == 401


@pytest.mark.parametrize("path,limit", [("/verify", 20), ("/resend", 10)])
def test_otp_ip_limits(client, path, limit):
    payload = {"registration_id": str(uuid.uuid4()), "otp": "123456"}
    for _ in range(limit):
        assert client.post(URL + path, json=payload).status_code == 410
    assert client.post(URL + path, json=payload).status_code == 429


def test_unconfigured_smtp_does_not_create_a_user(client, smtp, monkeypatch):
    monkeypatch.setattr(registration.get_settings(), "smtp_username", "")
    assert client.post(URL, json=SIGNUP).status_code == 503
    smtp.login.assert_not_called()
    with TestingSessionLocal() as db:
        assert db.scalar(select(PendingRegistration)) is None
        assert db.scalar(select(User)) is None


@pytest.mark.parametrize("invalid", [{"name": "   "}, {"email": "invalid"}, {"password": "short"}])
def test_invalid_registration_never_sends_mail(client, smtp, invalid):
    assert client.post(URL, json={**SIGNUP, **invalid}).status_code == 422
    smtp.send_message.assert_not_called()
