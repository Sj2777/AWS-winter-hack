"""Frozen claim service interface for Step 0."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from app.domain.models import Event, Guest
from app.repo.base import EventRepository


@dataclass(frozen=True)
class ClaimResult:
    guest: Guest
    pin: str
    token: str


def claim_guest(
    repo: EventRepository,
    event: Event,
    guest_id: str,
    *,
    phone: str,
    wheelchair: bool = False,
    note: str = "",
    wants_to_sit_with: Sequence[str] = (),
) -> ClaimResult:
    raise NotImplementedError


def create_and_claim_guest(
    repo: EventRepository,
    event: Event,
    *,
    name: str,
    age: int,
    source: Literal["csv", "walkin", "plusone"],
    status: Literal["invited", "pending", "approved", "rejected"],
    sponsor_id: str | None = None,
    **form: Any,
) -> ClaimResult:
    raise NotImplementedError
