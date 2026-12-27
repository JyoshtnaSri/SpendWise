import re


def csrf_token(client, path):
    response = client.get(path)
    assert response.status_code == 200, (
        f"GET {path} returned {response.status_code}: {response.headers.get('Location')}"
    )
    match = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', response.data)
    assert match is not None
    return match.group(1).decode()


def register_user(client, username="riya", email=None, password="correct-horse-battery"):
    email = email or f"{username}@example.test"
    token = csrf_token(client, "/auth/register")
    return client.post(
        "/auth/register",
        data={
            "csrf_token": token,
            "username": username,
            "email": email,
            "full_name": "Test User",
            "country_code": "IN",
            "currency_code": "INR",
            "password": password,
            "confirm_password": password,
        },
    )


def sign_in(client, identity, password="correct-horse-battery"):
    token = csrf_token(client, "/auth/login")
    return client.post(
        "/auth/login",
        data={"csrf_token": token, "identity": identity, "password": password},
    )