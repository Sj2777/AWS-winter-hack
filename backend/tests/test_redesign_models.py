"""Validation and privacy guarantees for RB-1 domain models."""

import datetime as dt
import json

import pytest
from app.domain.models import Cluster, Dispute, EventRoster, Guest, Invite, Phase, Settings
from app.domain.public_models import (
    GuestMeResponse,
    PublicClusterMember,
    PublicClusterWithMembers,
    PublicDirectoryEntry,
    PublicGuest,
    PublicOverview,
)
from pydantic import ValidationError

NOW = dt.datetime(2027, 1, 10, tzinfo=dt.UTC)
GUEST_ID = "g_000000000001"
PRIVATE = {"phone", "pinHash", "pinSalt", "failedPinAttempts"}


def guest_data(**changes):
    return {
        "id": GUEST_ID,
        "name": "Asha Rao",
        "source": "csv",
        "status": "invited",
        "createdAt": NOW,
        "updatedAt": NOW,
        **changes,
    }


def cluster_data(**changes):
    return {
        "id": "c_000001",
        "name": "Rao family",
        "ownerId": GUEST_ID,
        "createdAt": NOW,
        **changes,
    }


def test_defaults_and_aliases():
    settings = Settings(expectedGuests=None, defaultSeatsPerTable=10)
    assert (settings.buffer_seats, settings.sponsor_limit, settings.max_cluster_size) == (0, 2, 12)
    assert settings.phase is Phase.DRAFT
    assert settings.deadline is None
    assert settings.model_dump(by_alias=True)["maxClusterSize"] == 12
    assert Guest.model_validate(guest_data(name="  Asha Rao  ")).name == "Asha Rao"
    assert Cluster.model_validate(cluster_data()).needs.wheelchair is False


@pytest.mark.parametrize(
    "changes",
    [
        {"name": ""},
        {"name": "   "},
        {"name": "x" * 81},
        {"age": -1},
        {"age": 121},
        {"note": "x" * 201},
        {"vipTier": 6},
        {"source": "unknown"},
        {"status": "unknown"},
        {"id": "bad"},
        {"wantsToSitWith": [GUEST_ID] * 11},
        {"failedPinAttempts": -1},
    ],
)
def test_invalid_guest(changes):
    with pytest.raises(ValidationError):
        Guest.model_validate(guest_data(**changes))


def test_length_boundaries():
    guest = Guest.model_validate(guest_data(name="x" * 80, note="x" * 200, age=120))
    assert len(guest.name) == 80
    assert len(guest.note) == 200
    assert Guest.model_validate(guest_data(name="x", age=0)).age == 0


@pytest.mark.parametrize(
    "changes",
    [{"bufferSeats": -1}, {"sponsorLimit": -1}, {"maxClusterSize": 0}, {"phase": "bad"}],
)
def test_invalid_settings(changes):
    with pytest.raises(ValidationError):
        Settings.model_validate({"expectedGuests": None, "defaultSeatsPerTable": 10, **changes})


def test_invalid_related_models():
    with pytest.raises(ValidationError):
        Cluster.model_validate(cluster_data(version=-1))
    with pytest.raises(ValidationError):
        Cluster.model_validate(cluster_data(name=" "))
    with pytest.raises(ValidationError):
        Invite(
            id="i_1",
            clusterId="c_1",
            inviterId=GUEST_ID,
            inviteeId=GUEST_ID,
            status="unknown",
            createdAt=NOW,
        )
    with pytest.raises(ValidationError):
        Dispute(id="d_1", guestId=GUEST_ID, claimantPhone="555", note="x" * 201, createdAt=NOW)


def test_event_roster_limits_and_duplicates():
    guests = [Guest.model_validate(guest_data(id=f"g_{i:012x}")) for i in range(1001)]
    clusters = [Cluster.model_validate(cluster_data(id=f"c_{i:06x}")) for i in range(201)]
    assert len(EventRoster(guests=guests[:1000], clusters=clusters[:200]).guests) == 1000
    for data in ({"guests": guests}, {"clusters": clusters}, {"guests": [guests[0], guests[0]]}):
        with pytest.raises(ValidationError):
            EventRoster.model_validate(data)


def test_public_models_never_expose_private_guest_fields():
    guest = Guest.model_validate(
        guest_data(
            phone="private-phone",
            pinHash="private-hash",
            pinSalt="private-salt",
            failedPinAttempts=4,
        )
    )
    public = PublicGuest.from_guest(guest)
    response = GuestMeResponse(guest=public, cluster=None, incomingInvites=[], outgoingInvites=[])
    payload = response.model_dump(mode="json", by_alias=True)
    assert not PRIVATE.intersection(payload["guest"])
    assert "private-" not in json.dumps(payload)
    assert PublicDirectoryEntry.from_guest(guest).claimed is False
    assert PublicClusterMember.from_guest(guest).claimed is False
    for model in (
        PublicGuest,
        PublicDirectoryEntry,
        PublicClusterMember,
        PublicClusterWithMembers,
        GuestMeResponse,
        PublicOverview,
    ):
        schema = json.dumps(model.model_json_schema(by_alias=True))
        assert not any(f'"{field}"' in schema for field in PRIVATE)
    with pytest.raises(ValidationError):
        PublicGuest.model_validate({**public.model_dump(by_alias=True), "phone": "private-phone"})


@pytest.mark.parametrize("status", ["pending", "rejected"])
def test_non_directory_guests_are_excluded(status):
    guest = Guest.model_validate(guest_data(source="walkin", status=status))
    with pytest.raises(ValueError):
        PublicDirectoryEntry.from_guest(guest)
