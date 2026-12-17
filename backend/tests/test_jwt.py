"""Tests for Cognito RS256 access-token verification (no network)."""

from __future__ import annotations

import base64
import json
import time
from typing import Any

import jwt
import pytest
from app.auth import CurrentUser
from app.auth.jwt import CognitoJwtVerifier
from app.config import Settings
from app.errors import UnauthorizedError
from app.main import create_app
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import APIRouter
from fastapi.testclient import TestClient

ISSUER = "https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_TestPool"
CLIENT_ID = "testclientid123456"
KID = "test-kid-1"


def _generate_rsa_keypair() -> tuple[rsa.RSAPrivateKey, dict[str, Any]]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk_dict = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk_dict["kid"] = KID
    jwk_dict["use"] = "sig"
    jwk_dict["alg"] = "RS256"
    return private_key, jwk_dict


def _make_token(
    private_key: rsa.RSAPrivateKey,
    *,
    kid: str = KID,
    sub: str | None = "user-sub-123",
    iss: str = ISSUER,
    client_id: str | None = CLIENT_ID,
    token_use: str = "access",
    exp_offset: int = 300,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    now = int(time.time())
    payload: dict[str, Any] = {
        "iss": iss,
        "token_use": token_use,
        "exp": now + exp_offset,
        "iat": now,
    }
    if sub is not None:
        payload["sub"] = sub
    if client_id is not None:
        payload["client_id"] = client_id
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": kid})


def test_valid_access_token_and_jwks_caching() -> None:
    private_key, jwk = _generate_rsa_keypair()
    fetch_count = 0

    def fetcher(_url: str) -> dict[str, Any]:
        nonlocal fetch_count
        fetch_count += 1
        return {"keys": [jwk]}

    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=fetcher)
    token = _make_token(private_key)

    assert verifier.verify_access_token(token) == "user-sub-123"
    assert verifier.verify_access_token(token) == "user-sub-123"
    assert fetch_count == 1


def test_expired_token_rejected() -> None:
    private_key, jwk = _generate_rsa_keypair()
    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=lambda _u: {"keys": [jwk]})
    token = _make_token(private_key, exp_offset=-60)

    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_wrong_issuer_rejected() -> None:
    private_key, jwk = _generate_rsa_keypair()
    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=lambda _u: {"keys": [jwk]})
    token = _make_token(
        private_key,
        iss="https://cognito-idp.ap-south-1.amazonaws.com/ap-south-1_Other",
    )

    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_wrong_client_id_rejected() -> None:
    private_key, jwk = _generate_rsa_keypair()
    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=lambda _u: {"keys": [jwk]})
    token = _make_token(private_key, client_id="wrong-client")

    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_id_token_rejected() -> None:
    private_key, jwk = _generate_rsa_keypair()
    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=lambda _u: {"keys": [jwk]})
    token = _make_token(
        private_key,
        token_use="id",
        client_id=None,
        extra_claims={"aud": CLIENT_ID},
    )

    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_tampered_signature_rejected() -> None:
    private_key, jwk = _generate_rsa_keypair()
    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=lambda _u: {"keys": [jwk]})
    token = _make_token(private_key)
    header, payload, sig = token.split(".")
    tampered_sig = ("A" if sig[0] != "A" else "B") + sig[1:]
    tampered = f"{header}.{payload}.{tampered_sig}"

    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(tampered)


def test_alg_none_rejected() -> None:
    _, jwk = _generate_rsa_keypair()
    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=lambda _u: {"keys": [jwk]})
    header_b64 = (
        base64.urlsafe_b64encode(json.dumps({"alg": "none", "kid": KID}).encode())
        .decode()
        .rstrip("=")
    )
    now = int(time.time())
    payload_b64 = (
        base64.urlsafe_b64encode(
            json.dumps(
                {
                    "sub": "user-sub-123",
                    "iss": ISSUER,
                    "client_id": CLIENT_ID,
                    "token_use": "access",
                    "exp": now + 300,
                }
            ).encode()
        )
        .decode()
        .rstrip("=")
    )
    token = f"{header_b64}.{payload_b64}."

    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_unknown_kid_refetches_rate_limited_and_rejects() -> None:
    private_key, jwk = _generate_rsa_keypair()
    fetch_count = 0
    now = 100.0

    def fetcher(_url: str) -> dict[str, Any]:
        nonlocal fetch_count
        fetch_count += 1
        return {"keys": [jwk]}

    verifier = CognitoJwtVerifier(
        ISSUER,
        CLIENT_ID,
        jwks_fetcher=fetcher,
        min_refresh_interval_sec=60.0,
        clock=lambda: now,
    )
    # Initial valid token warms cache at t=100
    assert verifier.verify_access_token(_make_token(private_key)) == "user-sub-123"
    assert fetch_count == 1

    # Unknown kid within 60s window is rate-limited (no refetch)
    unknown_token = _make_token(private_key, kid="unknown-kid")
    now = 110.0
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(unknown_token)
    assert fetch_count == 1

    # After 60s window, unknown kid triggers 1 refetch, still rejects if still absent
    now = 161.0
    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(unknown_token)
    assert fetch_count == 2


def test_missing_sub_rejected() -> None:
    private_key, jwk = _generate_rsa_keypair()
    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=lambda _u: {"keys": [jwk]})
    token = _make_token(private_key, sub=None)

    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_jwks_fetch_failure_returns_unauthorized() -> None:
    private_key, _ = _generate_rsa_keypair()

    def failing_fetcher(_url: str) -> dict[str, Any]:
        raise OSError("network down")

    verifier = CognitoJwtVerifier(ISSUER, CLIENT_ID, jwks_fetcher=failing_fetcher)
    token = _make_token(private_key)

    with pytest.raises(UnauthorizedError):
        verifier.verify_access_token(token)


def test_malformed_header_and_bearer_dependency() -> None:
    private_key, jwk = _generate_rsa_keypair()
    app = create_app(
        Settings(
            env="prod",
            auth_mode="cognito",
            cognito_issuer=ISSUER,
            cognito_client_id=CLIENT_ID,
            table_name="test-events",
            blueprints_bucket="test-blueprints",
        )
    )
    app.state.jwt_verifier = CognitoJwtVerifier(
        ISSUER, CLIENT_ID, jwks_fetcher=lambda _u: {"keys": [jwk]}
    )
    router = APIRouter()

    @router.get("/_test/whoami")
    def _whoami(user_id: CurrentUser) -> dict[str, str]:
        return {"userId": user_id}

    app.include_router(router)
    client = TestClient(app)

    # Valid bearer token
    valid_token = _make_token(private_key)
    ok_resp = client.get("/_test/whoami", headers={"Authorization": f"Bearer {valid_token}"})
    assert ok_resp.status_code == 200
    assert ok_resp.json() == {"userId": "user-sub-123"}

    # Malformed token / header -> 401 envelope without internals
    for headers in (
        {},
        {"Authorization": "Basic abc123"},
        {"Authorization": "Bearer not-a-jwt"},
        {"Authorization": "Bearer !!!.@@@.###"},
    ):
        resp = client.get("/_test/whoami", headers=headers)
        assert resp.status_code == 401
        assert resp.json() == {
            "error": {
                "code": "unauthorized",
                "message": "A valid bearer token is required.",
                "details": {},
            }
        }
