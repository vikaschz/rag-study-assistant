from conftest import register_user


def test_register_returns_user_without_password_hash(client):
    profile = register_user(client, {"username": "Study_User", "email": "study@example.com", "password": "password123"})
    assert profile["username"] == "study_user"
    assert "hashed_password" not in profile


def test_duplicate_email_is_rejected(client):
    payload = {"username": "first_user", "email": "same@example.com", "password": "password123"}
    register_user(client, payload)
    payload["username"] = "second_user"
    assert client.post("/api/auth/register", json=payload).status_code == 409


def test_duplicate_username_is_rejected(client):
    payload = {"username": "same_user", "email": "first@example.com", "password": "password123"}
    register_user(client, payload)
    payload["email"] = "second@example.com"
    assert client.post("/api/auth/register", json=payload).status_code == 409


def test_duplicate_username_is_rejected_case_insensitively(client):
    register_user(client, {"username": "CaseSensitive", "email": "first-case@example.com", "password": "password123"})
    second = client.post("/api/auth/register", json={"username": "casesensitive", "email": "second-case@example.com", "password": "password123"})
    assert second.status_code == 409


def test_login_and_current_user(client, registered_user):
    login = client.post(
        "/api/auth/login", json={"email": registered_user["email"], "password": "Correct-Horse-123"}
    )
    assert login.status_code == 200
    assert login.json()["token_type"] == "bearer"
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert me.status_code == 200
    assert me.json()["id"] == registered_user["id"]


def test_incorrect_password_is_rejected(client, registered_user):
    response = client.post(
        "/api/auth/login", json={"email": registered_user["email"], "password": "wrong-password"}
    )
    assert response.status_code == 401


def test_invalid_and_missing_jwt_are_rejected(client):
    assert client.get("/api/auth/me").status_code == 401
    invalid = client.get("/api/auth/me", headers={"Authorization": "Bearer invalid.token.value"})
    assert invalid.status_code == 401
