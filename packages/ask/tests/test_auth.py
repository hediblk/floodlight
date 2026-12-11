import asyncio
import time
from types import SimpleNamespace

import pytest

jwt = pytest.importorskip("jwt")
auth_module = pytest.importorskip("floodlight_ask.auth")
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402

ISSUER = "https://clerk.floodlightstats.com"
ORIGIN = "https://floodlightstats.com"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def auth(monkeypatch):
    monkeypatch.setenv("CLERK_ISSUER", ISSUER)
    monkeypatch.delenv("ASK_DEV_TOKEN", raising=False)
    monkeypatch.delenv("RENDER", raising=False)
    checker = auth_module.Auth([ORIGIN])
    keys = {"kid1": KEY.public_key()}
    checker.keys = SimpleNamespace(get_signing_key=lambda kid: SimpleNamespace(key=keys[kid]))
    return checker


def token(key=KEY, kid="kid1", alg="RS256", **changes):
    now = int(time.time())
    claims = {"iss": ISSUER, "sub": "user_2abc", "azp": ORIGIN, "iat": now, "nbf": now, "exp": now + 60,
              "sid": "sess_1"}
    claims.update(changes)
    claims = {name: value for name, value in claims.items() if value is not None}
    return jwt.encode(claims, key, algorithm=alg, headers={"kid": kid})


def check(auth, value):
    return asyncio.run(auth.user(f"Bearer {value}"))


def test_accepts_a_valid_clerk_token(auth):
    assert check(auth, token()) == "user_2abc"


@pytest.mark.parametrize("changes", [
    {"exp": int(time.time()) - 60},
    {"nbf": int(time.time()) + 60},
    {"iss": "https://clerk.example.com"},
    {"azp": "https://evil.example.com"},
    {"azp": None},
    {"sub": "2abc"},
    {"sub": None},
])
def test_rejects_bad_claims(auth, changes):
    assert check(auth, token(**changes)) is None


def test_rejects_wrong_signature_unknown_key_and_hmac(auth):
    assert check(auth, token(key=OTHER)) is None
    assert check(auth, token(kid="missing")) is None
    assert check(auth, jwt.encode({"sub": "user_2abc"}, "x" * 32, algorithm="HS256",
                                  headers={"kid": "kid1"})) is None


def test_rejects_malformed_headers(auth):
    assert asyncio.run(auth.user(None)) is None
    assert asyncio.run(auth.user(f"Basic {token()}")) is None
    assert check(auth, "not-a-token") is None


def test_dev_token_only_off_render(monkeypatch):
    monkeypatch.delenv("CLERK_ISSUER", raising=False)
    monkeypatch.setenv("ASK_DEV_TOKEN", "local-secret")
    monkeypatch.delenv("RENDER", raising=False)
    assert asyncio.run(auth_module.Auth([ORIGIN]).user("Bearer local-secret")) == auth_module.DEV_USER
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(RuntimeError):
        auth_module.Auth([ORIGIN])


def test_render_requires_https_issuer(monkeypatch):
    monkeypatch.delenv("ASK_DEV_TOKEN", raising=False)
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.setenv("CLERK_ISSUER", "http://clerk.floodlightstats.com")
    with pytest.raises(RuntimeError):
        auth_module.Auth([ORIGIN])
