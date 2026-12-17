"""Cognito RS256 access-token verification with cached, rate-limited JWKS."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol

import jwt
from jwt.algorithms import RSAAlgorithm

from app.errors import UnauthorizedError

_UNAUTHORIZED_MSG = "A valid bearer token is required."


class JwksFetcher(Protocol):
    """Callable that fetches a JWKS JSON dictionary from a URL."""

    def __call__(self, url: str) -> dict[str, Any]: ...


def default_jwks_fetcher(url: str) -> dict[str, Any]:
    """Fetch JWKS JSON over HTTPS with a short timeout."""
    with urllib.request.urlopen(url, timeout=5.0) as response:
        return json.loads(response.read().decode("utf-8"))


class CognitoJwtVerifier:
    """Verify Cognito RS256 access tokens with in-memory JWKS caching."""

    def __init__(
        self,
        issuer: str,
        client_id: str,
        *,
        jwks_fetcher: JwksFetcher | None = None,
        min_refresh_interval_sec: float = 60.0,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._issuer = issuer.rstrip("/")
        self._client_id = client_id
        self._jwks_url = f"{self._issuer}/.well-known/jwks.json"
        self._fetcher = jwks_fetcher if jwks_fetcher is not None else default_jwks_fetcher
        self._min_refresh_interval_sec = min_refresh_interval_sec
        self._clock = clock if clock is not None else time.monotonic

        self._lock = threading.Lock()
        self._keys_by_kid: dict[str, Any] = {}
        self._last_fetch_at: float | None = None

    def _refresh_jwks(self, *, force: bool = False) -> None:
        now = self._clock()
        if (
            not force
            and self._last_fetch_at is not None
            and (now - self._last_fetch_at) < self._min_refresh_interval_sec
        ):
            return

        if (
            force
            and self._last_fetch_at is not None
            and (now - self._last_fetch_at) < self._min_refresh_interval_sec
        ):
            return

        self._last_fetch_at = now
        try:
            jwks = self._fetcher(self._jwks_url)
        except Exception as exc:
            raise UnauthorizedError(_UNAUTHORIZED_MSG) from exc

        keys = jwks.get("keys")
        if not isinstance(keys, list):
            raise UnauthorizedError(_UNAUTHORIZED_MSG)

        parsed: dict[str, Any] = {}
        for jwk_dict in keys:
            if not isinstance(jwk_dict, dict):
                continue
            kid = jwk_dict.get("kid")
            if isinstance(kid, str) and kid:
                try:
                    parsed[kid] = RSAAlgorithm.from_jwk(json.dumps(jwk_dict))
                except Exception:
                    continue

        self._keys_by_kid = parsed

    def _get_signing_key(self, kid: str) -> Any:
        with self._lock:
            if kid in self._keys_by_kid:
                return self._keys_by_kid[kid]
            self._refresh_jwks(force=True)
            key = self._keys_by_kid.get(kid)
            if key is None:
                raise UnauthorizedError(_UNAUTHORIZED_MSG)
            return key

    def verify_access_token(self, token: str) -> str:
        """Verify a Cognito access token and return its subject (sub)."""
        try:
            header = jwt.get_unverified_header(token)
        except Exception as exc:
            raise UnauthorizedError(_UNAUTHORIZED_MSG) from exc

        if header.get("alg") != "RS256":
            raise UnauthorizedError(_UNAUTHORIZED_MSG)

        kid = header.get("kid")
        if not isinstance(kid, str) or not kid:
            raise UnauthorizedError(_UNAUTHORIZED_MSG)

        signing_key = self._get_signing_key(kid)

        try:
            claims = jwt.decode(
                token,
                key=signing_key,
                algorithms=["RS256"],
                issuer=self._issuer,
                options={
                    "require": ["exp", "iss", "sub", "token_use", "client_id"],
                    "verify_aud": False,
                },
            )
        except Exception as exc:
            raise UnauthorizedError(_UNAUTHORIZED_MSG) from exc

        if claims.get("token_use") != "access":
            raise UnauthorizedError(_UNAUTHORIZED_MSG)
        if claims.get("client_id") != self._client_id:
            raise UnauthorizedError(_UNAUTHORIZED_MSG)

        sub = claims.get("sub")
        if not isinstance(sub, str) or not sub.strip():
            raise UnauthorizedError(_UNAUTHORIZED_MSG)

        return sub
