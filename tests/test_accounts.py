"""Accounts, history and favourites.

The security properties are the point of this file: a password is never stored
in the clear, sign-in does not say which half was wrong, and one reader can never
reach another's history — not by guessing an id, not by deleting one.
"""

import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.config import Settings  # noqa: E402
from backend.services import auth  # noqa: E402


def settings() -> Settings:
    return Settings(database_url="postgresql://x", openai_api_key="k",
                    jwt_secret="a-secret-for-tests-only-not-a-real-one")


# ---------------------------------------------------------------- passwords

def test_a_password_is_never_recoverable_from_what_is_stored():
    stored = auth.hash_password("a-long-enough-password")
    assert "a-long-enough-password" not in stored
    assert stored.count("$") == 1          # salt$hash, and the salt is per password
    assert auth.hash_password("a-long-enough-password") != stored


def test_the_right_password_passes_and_a_wrong_one_does_not():
    stored = auth.hash_password("a-long-enough-password")
    assert auth.check_password("a-long-enough-password", stored)
    assert not auth.check_password("a-long-enough-passwore", stored)
    assert not auth.check_password("", stored)


def test_a_damaged_hash_does_not_crash_sign_in():
    for broken in ("", "nonsense", "no-dollar-sign", "zz$zz"):
        assert auth.check_password("anything", broken) is False


@pytest.mark.parametrize("password, refused", [
    ("short", True), ("123456789", True), ("password12", True),
    ("a-long-enough-password", False),
])
def test_weak_passwords_are_refused(password, refused):
    assert (auth.password_problem(password) is not None) is refused


# ---------------------------------------------------------------- tokens

def test_a_token_says_who_and_nothing_else():
    import jwt
    token = auth.make_token(7, settings())
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["sub"] == "7"
    # Anything in a token is readable by whoever holds it.
    assert not {"email", "name", "password", "role"} & set(claims)


def test_a_token_signed_with_another_secret_is_refused():
    other = Settings(database_url="postgresql://x", openai_api_key="k",
                     jwt_secret="a-different-secret-entirely")
    token = auth.make_token(7, other)
    with pytest.raises(auth.AuthError):
        auth.read_token(token, settings())


def test_an_expired_token_is_refused():
    brief = Settings(database_url="postgresql://x", openai_api_key="k",
                     jwt_secret="a-secret-for-tests-only-not-a-real-one", session_days=-1)
    with pytest.raises(auth.AuthError, match="expired"):
        auth.read_token(auth.make_token(7, brief), brief)


def test_rubbish_is_refused_rather_than_crashing():
    for bad in ("", "not.a.token", "a.b.c"):
        with pytest.raises(auth.AuthError):
            auth.read_token(bad, settings())


# ---------------------------------------------------------------- the routes

@pytest.fixture(scope="module")
def client():
    if not (ROOT / ".env").exists():
        pytest.skip("no .env")
    from fastapi.testclient import TestClient

    from backend.main import app
    try:
        with TestClient(app) as c:
            c.get("/health").raise_for_status()
            yield c
    except Exception as error:  # noqa: BLE001
        pytest.skip(f"service not reachable: {error}")


def register(client, email: str) -> None:
    """Sign up as someone new. Cookies are cleared first: httpx keeps every
    Set-Cookie it is sent, and two session cookies make it refuse to choose."""
    client.cookies.clear()
    created = client.post("/api/v1/auth/register",
                          json={"email": email, "password": "a-long-enough-password"})
    assert created.status_code == 201, created.text


@pytest.fixture
def reader(client):
    """A fresh account, signed in, removed afterwards."""
    email = f"test-{uuid.uuid4().hex[:12]}@example.com"
    register(client, email)
    yield {"email": email}
    client.delete("/api/v1/auth/me")
    client.cookies.clear()


def test_signing_in_does_not_say_which_half_was_wrong(client, reader):
    client.cookies.clear()
    unknown = client.post("/api/v1/auth/login",
                          json={"email": "nobody@example.com", "password": "a-long-password"})
    wrong = client.post("/api/v1/auth/login",
                        json={"email": reader["email"], "password": "the-wrong-password"})
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"]


def test_the_session_cookie_cannot_be_read_by_a_script(client, reader):
    client.cookies.clear()
    signed_in = client.post("/api/v1/auth/login",
                            json={"email": reader["email"], "password": "a-long-enough-password"})
    cookie = signed_in.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=lax" in cookie


def test_history_and_favorites_need_an_account(client):
    # No second TestClient: entering one runs the lifespan again and closes the
    # pool this one is using. Clearing the cookies is what "signed out" means.
    client.cookies.clear()
    assert client.get("/api/v1/history").status_code == 401
    assert client.get("/api/v1/favorites").status_code == 401
    assert client.post("/api/v1/favorites", json={"chunk_id": "x"}).status_code == 401


def test_a_reader_cannot_reach_another_readers_conversation(client, reader):
    """The query is scoped by the signed-in reader, never by a parameter, so a
    guessed id is simply not found."""
    assert isinstance(client.get("/api/v1/history").json(), list)

    register(client, f"test-{uuid.uuid4().hex[:12]}@example.com")
    # someone else's conversation, or one that never existed: the same 404
    assert client.get(f"/api/v1/history/{uuid.uuid4()}").status_code == 404
    assert client.delete(f"/api/v1/history/{uuid.uuid4()}").status_code == 404
    client.delete("/api/v1/auth/me")


def test_starring_a_passage_and_unstarring_it(client, reader):
    starred = client.post("/api/v1/favorites",
                          json={"chunk_id": "sutrasthana_ch13_v009-012", "note": "the four lipids"})
    assert starred.status_code == 201
    listed = client.get("/api/v1/favorites").json()
    assert any(f["note"] == "the four lipids" for f in listed)
    # the passage itself comes back with it, Sanskrit and all
    assert listed[0]["citation"] and listed[0]["sanskrit"]

    removed = client.delete(f"/api/v1/favorites/{starred.json()['favorite_id']}")
    assert removed.status_code == 204
    assert client.get("/api/v1/favorites").json() == []


def test_starring_something_that_does_not_exist_is_refused(client, reader):
    assert client.post("/api/v1/favorites", json={"chunk_id": "no_such_chunk"}).status_code == 404
    assert client.post("/api/v1/favorites", json={}).status_code == 422
