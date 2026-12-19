"""Signed, event-scoped guest tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from app.errors import UnauthorizedError


def sign_guest_token(guest_id: str, event_id: str, secret: str, *, now: int | None = None) -> str:
    if not secret:
        raise RuntimeError("GUEST_TOKEN_SECRET must be configured.")
    payload = {"gid": guest_id, "eid": event_id, "exp": (now or int(time.time())) + 90 * 86400}
    body = _b64(json.dumps(payload, separators=(",", ":")).encode())
    signature = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{signature}"


def verify_guest_token(token: str, secret: str, *, now: int | None = None) -> dict[str, str]:
    try:
        body, signature = token.split(".", 1)
        expected = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(signature, expected):
            raise ValueError
        payload = json.loads(_unb64(body))
        if not isinstance(payload.get("gid"), str) or not isinstance(payload.get("eid"), str):
            raise ValueError
        if not isinstance(payload.get("exp"), int) or payload["exp"] <= (now or int(time.time())):
            raise ValueError
        return {"gid": payload["gid"], "eid": payload["eid"]}
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        raise UnauthorizedError(
            "A valid guest token is required.", code="guest_token_required"
        ) from None


def _b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode()


def _unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
