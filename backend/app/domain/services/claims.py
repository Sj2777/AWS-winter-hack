"""Guest claim and PIN authentication services."""

from __future__ import annotations

import datetime as dt
import hashlib
import hmac
import secrets
from dataclasses import dataclass

from app.auth.guest_token import sign_guest_token
from app.domain.models import Event, Guest, Phase, WeddingSide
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
    family_side: WeddingSide = "bride",
    wheelchair: bool = False,
    note: str = "",
    wants_to_sit_with: tuple[str, ...] | list[str] = (),
    children: tuple[dict[str, str], ...] | list[dict[str, str]] = (),
    token_secret: str = "local-dev-guest-token-secret",
) -> ClaimResult:
    require_phase(event, Phase.COLLECTING)
    guest = repo.get_guest(event.id, guest_id)
    if guest is None:
        raise NotFoundError("Guest not found.")
    existing_children: list[str] = []
    new_child_names: list[str] = []
    for child in children:
        child_id = child.get("guestId", "").strip()
        child_name = child.get("name", "").strip()
        if child_id:
            child_guest = repo.get_guest(event.id, child_id)
            if child_guest is None or child_guest.age >= 10:
                raise AppError("Choose a listed child under age 10.", code="validation_error", status_code=422)
            existing_children.append(child_guest.id)
        elif child_name:
            if len(child_name) > 80:
                raise AppError("Child names must be 80 characters or fewer.", code="validation_error", status_code=422)
            new_child_names.append(child_name)
        else:
            raise AppError("Each child needs a listed guest or a name.", code="validation_error", status_code=422)
    if len(set(existing_children)) != len(existing_children) or len(set(n.lower() for n in new_child_names)) != len(new_child_names):
        raise AppError("Children cannot be selected more than once.", code="validation_error", status_code=422)
    if len(existing_children) + len(new_child_names) + len(wants_to_sit_with) > 10:
        raise AppError("Select no more than 10 seating companions.", code="limit_exceeded", status_code=422)
    pin = f"{secrets.randbelow(10000):04d}"
    salt = secrets.token_bytes(16).hex()
    now = dt.datetime.now(dt.UTC)
    try:
        updated = repo.update_guest(
            event.id,
            guest_id,
            {
                "phone": phone,
                "familySide": family_side,
                "wheelchair": wheelchair,
                "note": note,
                "wantsToSitWith": list(dict.fromkeys([*wants_to_sit_with, *existing_children])),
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
    if new_child_names:
        child_guests = [
            Guest(
                id=f"g_{secrets.token_hex(6)}",
                name=name,
                age=5,
                source="plusone",
                status="approved",
                familySide=family_side,
                sponsorId=updated.id,
                createdAt=now,
                updatedAt=now,
            )
            for name in new_child_names
        ]
        repo.put_guests(event.id, child_guests)
        updated = repo.update_guest(
            event.id,
            guest_id,
            {"wantsToSitWith": list(dict.fromkeys([*updated.wants_to_sit_with, *(child.id for child in child_guests)])), "updatedAt": now},
        )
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
