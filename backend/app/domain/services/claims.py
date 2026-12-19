"""Guest claim and PIN authentication services."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
from dataclasses import dataclass

from app.auth.guest_token import sign_guest_token
from app.domain.models import Event, Guest, Phase
from app.domain.services.phase import require_phase
from app.errors import AppError, NotFoundError
from app.repo.base import ConditionFailed, EventRepository

_PBKDF2_ROUNDS = 240_000


@dataclass(frozen=True)
class ClaimResult:
    guest: Guest
    pin: str
    token: str


def _pin_hash(pin: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), _PBKDF2_ROUNDS).hex()


def claim_guest(
    repo: EventRepository,
    event: Event,
    guest_id: str,
    *,
    phone: str,
    wheelchair: bool = False,
    note: str = "",
    wants_to_sit_with: tuple[str, ...] | list[str] = (),
    token_secret: str = "local-dev-guest-token-secret",
) -> ClaimResult:
    require_phase(event, Phase.COLLECTING)
    guest = repo.get_guest(event.id, guest_id)
    if guest is None:
        raise NotFoundError("Guest not found.")
    pin = f"{secrets.randbelow(10000):04d}"
    salt = secrets.token_bytes(16).hex()
    now = dt.datetime.now(dt.UTC)
    try:
        updated = repo.update_guest(
            event.id,
            guest_id,
            {
                "phone": phone,
                "wheelchair": wheelchair,
                "note": note,
                "wantsToSitWith": list(wants_to_sit_with),
                "pinHash": _pin_hash(pin, salt),
                "pinSalt": salt,
                "failedPinAttempts": 0,
                "pinLockedUntil": None,
                "claimedAt": now,
                "updatedAt": now,
            },
            expect={"claimedAt": None},
        )
    except ConditionFailed:
        raise AppError(
            "This guest name has already been claimed.", code="already_claimed", status_code=409
        ) from None
    return ClaimResult(updated, pin, sign_guest_token(updated.id, event.id, token_secret))


def create_and_claim_guest(
    repo: EventRepository,
    event: Event,
    *,
    name: str,
    age: int,
    source: str,
    status: str,
    sponsor_id: str | None = None,
    token_secret: str = "local-dev-guest-token-secret",
    **form,
) -> ClaimResult:
    require_phase(event, Phase.COLLECTING)
    now = dt.datetime.now(dt.UTC)
    guest = Guest(
        id=f"g_{secrets.token_hex(6)}",
        name=name,
        age=age,
        source=source,
        status=status,
        sponsorId=sponsor_id,
        createdAt=now,
        updatedAt=now,
    )
    repo.put_guests(event.id, [guest])
    return claim_guest(
        repo,
        event,
        guest.id,
        phone=form.get("phone", ""),
        wheelchair=form.get("wheelchair", False),
        note=form.get("note", ""),
        wants_to_sit_with=form.get("wants_to_sit_with", form.get("wantsToSitWith", ())),
        token_secret=token_secret,
    )


def login_guest(
    repo: EventRepository,
    event: Event,
    guest_id: str,
    pin: str,
    *,
    token_secret: str = "local-dev-guest-token-secret",
) -> str:
    guest = repo.get_guest(event.id, guest_id)
    if (
        guest is None
        or guest.claimed_at is None
        or guest.pin_hash is None
        or guest.pin_salt is None
    ):
        raise AppError("PIN is invalid.", code="invalid_pin", status_code=401)
    now = dt.datetime.now(dt.UTC)
    if guest.pin_locked_until is not None and guest.pin_locked_until > now:
        raise AppError("PIN login is temporarily locked.", code="pin_locked", status_code=429)
    if not hmac.compare_digest(_pin_hash(pin, guest.pin_salt), guest.pin_hash):
        attempts = guest.failed_pin_attempts + 1
        patch: dict[str, object] = {"failedPinAttempts": attempts, "updatedAt": now}
        if attempts >= 5:
            patch["pinLockedUntil"] = now + dt.timedelta(minutes=15)
        repo.update_guest(
            event.id, guest_id, patch, expect={"failedPinAttempts": guest.failed_pin_attempts}
        )
        if attempts >= 5:
            raise AppError("PIN login is temporarily locked.", code="pin_locked", status_code=429)
        raise AppError("PIN is invalid.", code="invalid_pin", status_code=401)
    repo.update_guest(event.id, guest_id, {"failedPinAttempts": 0, "pinLockedUntil": None})
    return sign_guest_token(guest.id, event.id, token_secret)
