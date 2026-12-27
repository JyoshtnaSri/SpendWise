from app.extensions import db
from app.models import Category, User
from tests.helpers import csrf_token, register_user, sign_in


def test_registration_hashes_password_and_seeds_default_categories(client, app):
    response = register_user(client)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard")
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        assert user.password_hash != "correct-horse-battery"
        assert user.check_password("correct-horse-battery")
        assert Category.query.filter_by(user_id=user.id, is_default=True).count() == 11


def test_registration_saves_selected_country_and_currency(client, app):
    token = csrf_token(client, "/auth/register")
    response = client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "username": "maya",
            "email": "maya@example.test",
            "full_name": "Maya",
            "country_code": "US",
            "currency_code": "USD",
            "password": "correct-horse-battery",
            "confirm_password": "correct-horse-battery",
        },
    )
    assert response.status_code == 302
    with app.app_context():
        user = User.query.filter_by(username="maya").one()
        assert user.country_code == "US"
        assert user.currency_code == "USD"
        assert user.timezone_name == "America/New_York"
        assert user.date_format == "MM-DD-YYYY"


def test_registration_rejects_duplicate_username(client, app):
    assert register_user(client).status_code == 302
    other_client = app.test_client()
    response = register_user(other_client, username="RIYA", email="other@example.test")

    assert response.status_code == 200
    assert b"username is already in use" in response.data


def test_registration_rejects_duplicate_email(client, app):
    assert register_user(client).status_code == 302
    other_client = app.test_client()
    response = register_user(
        other_client, username="different", email="RIYA@example.test"
    )
    assert response.status_code == 200
    assert b"account with this email already exists" in response.data


def test_registration_accepts_eight_character_password_and_flexible_username(client):
    response = register_user(
        client,
        username="Riya Finance!",
        email="flexible@example.test",
        password="12345678",
    )
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard")


def test_registration_rejects_password_shorter_than_eight_characters(client):
    response = register_user(
        client,
        username="shortpass",
        email="short@example.test",
        password="1234567",
    )
    assert response.status_code == 200
    assert b"Password must be at least 8 characters" in response.data


def test_login_success_failure_and_logout(client):
    assert register_user(client).status_code == 302
    client.post("/auth/logout", data={"csrf_token": csrf_token(client, "/transactions")})

    failed = sign_in(client, "riya", password="incorrect-password")
    assert failed.status_code == 200
    assert b"incorrect" in failed.data

    success = sign_in(client, "RIYA")
    assert success.status_code == 302
    assert client.get("/transactions").status_code == 200
    client.post("/auth/logout", data={"csrf_token": csrf_token(client, "/transactions")})
    assert client.get("/transactions").status_code == 302


def test_password_change_requires_current_password_and_rehashes(client, app):
    register_user(client)
    token = csrf_token(client, "/auth/password")
    response = client.post(
        "/auth/password",
        data={
            "csrf_token": token,
            "current_password": "correct-horse-battery",
            "new_password": "a-new-secure-password",
            "confirm_password": "a-new-secure-password",
        },
    )

    assert response.status_code == 302
    assert client.get("/transactions").status_code == 302
    with app.app_context():
        user = User.query.filter_by(username="riya").one()
        assert user.check_password("a-new-secure-password")
        assert not user.check_password("correct-horse-battery")


def test_password_change_accepts_eight_characters_without_complexity_rules(client):
    register_user(client)
    token = csrf_token(client, "/auth/password")
    response = client.post(
        "/auth/password",
        data={
            "csrf_token": token,
            "current_password": "correct-horse-battery",
            "new_password": "abcdefgh",
            "confirm_password": "abcdefgh",
        },
    )
    assert response.status_code == 302


def test_csrf_rejects_state_change_without_token(client):
    response = client.post(
        "/auth/register",
        data={
            "username": "riya",
            "email": "riya@example.test",
            "country_code": "IN",
            "currency_code": "INR",
            "password": "correct-horse-battery",
            "confirm_password": "correct-horse-battery",
        },
    )
    assert response.status_code == 400


def test_next_url_cannot_redirect_to_external_site(client):
    register_user(client)
    client.post("/auth/logout", data={"csrf_token": csrf_token(client, "/transactions")})
    token = csrf_token(client, "/auth/login")
    response = client.post(
        "/auth/login?next=https://example.com",
        data={
            "csrf_token": token,
            "identity": "riya",
            "password": "correct-horse-battery",
        },
    )
    assert response.headers["Location"].endswith("/dashboard")