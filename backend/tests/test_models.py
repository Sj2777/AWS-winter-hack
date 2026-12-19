"""Tests for domain Pydantic models and contract example round-tripping."""

from __future__ import annotations

import datetime as dt
import inspect
import json
from pathlib import Path
from typing import Any

import pytest
from app.domain import public_models
from app.domain.models import (
    MAX_CLUSTERS_PER_EVENT,
    MAX_GUEST_NOTE_LENGTH,
    MAX_GUESTS_PER_EVENT,
    MAX_NAME_LENGTH,
    Cluster,
    ClusterNeeds,
    Constraint,
    Dispute,
    Event,
    EventSummary,
    Guest,
    Invite,
    Phase,
    Settings,
    Table,
)
from app.domain.public_models import (
    PublicCluster,
    PublicClusterMember,
    PublicDirectoryGuest,
    PublicDisputeReceipt,
    PublicGuest,
    PublicInvite,
    PublicMeResponse,
)
from pydantic import BaseModel, TypeAdapter, ValidationError

EXAMPLES_DIR = Path(__file__).resolve().parents[2] / "contracts" / "examples"
NOW = dt.datetime(2027, 1, 10, 12, 30, 0, tzinfo=dt.UTC)
PRIVATE_FIELDS = {
    "phone",
    "pinHash",
    "pin_hash",
    "pinSalt",
    "pin_salt",
    "failedPinAttempts",
    "failed_pin_attempts",
    "pinLockedUntil",
    "pin_locked_until",
    "claimantPhone",
    "claimant_phone",
}


def test_constraint_uses_feud_type() -> None:
    data = {"id": "c_123456", "type": "feud", "memberIds": ["m_123456", "m_654321"]}
    assert Constraint.model_validate(data).type == "feud"
    with pytest.raises(ValidationError):
        Constraint.model_validate({**data, "type": "dispute"})


@pytest.mark.parametrize("filename", ["event.json", "event-full.json"])
def test_event_examples_round_trip(filename: str) -> None:
    raw = json.loads((EXAMPLES_DIR / filename).read_text(encoding="utf-8"))
    model = Event.model_validate(raw)
    serialized = model.model_dump(mode="json", by_alias=True)

    expected = {
        **raw,
        "settings": {
            "bufferSeats": 0,
            "sponsorLimit": 2,
            "maxClusterSize": 12,
            "deadline": None,
            "phase": "draft",
            **raw["settings"],
        },
    }
    assert serialized == expected


def test_events_list_example_round_trip() -> None:
    raw = json.loads((EXAMPLES_DIR / "events-list.json").read_text(encoding="utf-8"))
    adapter = TypeAdapter(list[EventSummary])
    models = adapter.validate_python(raw)
    serialized = adapter.dump_python(models, mode="json", by_alias=True)

    assert serialized == raw


def test_model_rejects_invalid_id_and_extra_fields() -> None:
    with pytest.raises(ValidationError):
        Table.model_validate(
            {
                "id": "bad_123",
                "label": "Table 1",
                "seats": 10,
                "tags": [],
            }
        )

    with pytest.raises(ValidationError):
        Table.model_validate(
            {
                "id": "t_123456",
                "label": "Table 1",
                "seats": 10,
                "tags": ["warm", "warm"],
            }
        )

    with pytest.raises(ValidationError):
        Table.model_validate(
            {
                "id": "t_123456",
                "label": "Table 1",
                "seats": 10,
                "tags": [],
                "unknownField": 123,
            }
        )


def test_redesign_limit_constants() -> None:
    assert MAX_GUESTS_PER_EVENT == 1000
    assert MAX_CLUSTERS_PER_EVENT == 200
    assert MAX_GUEST_NOTE_LENGTH == 200
    assert MAX_NAME_LENGTH == 80


def test_phase_enum_and_extended_settings() -> None:
    assert [p.value for p in Phase] == ["draft", "collecting", "frozen", "planned", "published"]
    assert Phase.DRAFT == "draft"

    defaults = Settings.model_validate({"expectedGuests": None, "defaultSeatsPerTable": 10})
    assert defaults.buffer_seats == 0
    assert defaults.sponsor_limit == 2
    assert defaults.max_cluster_size == 12
    assert defaults.deadline is None
    assert defaults.phase is Phase.DRAFT

    full = Settings.model_validate(
        {
            "expectedGuests": 250,
            "defaultSeatsPerTable": 10,
            "bufferSeats": 10,
            "sponsorLimit": 3,
            "maxClusterSize": 15,
            "deadline": "2027-01-10T18:00:00+05:30",
            "phase": "collecting",
        }
    )
    assert full.phase is Phase.COLLECTING
    assert full.buffer_seats == 10
    assert full.deadline is not None
    assert full.model_dump(mode="json", by_alias=True)["phase"] == "collecting"

    bad_payloads = [
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "bufferSeats": -1},
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "bufferSeats": 1001},
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "sponsorLimit": -1},
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "sponsorLimit": 21},
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "maxClusterSize": 0},
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "maxClusterSize": 1001},
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "phase": "open"},
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "deadline": "not-a-date"},
        {"expectedGuests": 10, "defaultSeatsPerTable": 10, "extraField": True},
    ]
    for payload in bad_payloads:
        with pytest.raises(ValidationError):
            Settings.model_validate(payload)


def _base_guest_payload(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "g_a1b2c3d4e5f6",
        "name": "Asha Mehta",
        "age": 72,
        "source": "csv",
        "status": "invited",
        "createdAt": NOW.isoformat(),
        "updatedAt": NOW.isoformat(),
    }
    base.update(overrides)
    return base


def test_guest_validation_and_limits() -> None:
    minimal = Guest.model_validate(_base_guest_payload())
    assert minimal.family_side is None
    assert minimal.vip_tier == 0
    assert minimal.wheelchair is False
    assert minimal.note == ""
    assert minimal.wants_to_sit_with == []
    assert minimal.phone is None
    assert minimal.pin_hash is None
    assert minimal.pin_salt is None
    assert minimal.failed_pin_attempts == 0
    assert minimal.pin_locked_until is None
    assert minimal.claimed_at is None
    assert minimal.cluster_id is None
    assert minimal.cluster_joined_at is None
    assert minimal.sponsor_id is None

    # Boundary values succeed.
    boundary = Guest.model_validate(
        _base_guest_payload(
            name="A" * 80,
            age=120,
            vipTier=5,
            note="N" * 200,
            wantsToSitWith=[f"g_{i:012x}" for i in range(1, 11)],
        )
    )
    assert len(boundary.name) == 80
    assert len(boundary.note) == 200
    assert len(boundary.wants_to_sit_with) == 10

    bad_cases = [
        {"id": "m_a1b2c3d4e5f6"},
        {"id": "g_short"},
        {"name": ""},
        {"name": "   "},
        {"name": "A" * 81},
        {"age": -1},
        {"age": 121},
        {"source": "referral"},
        {"status": "unknown"},
        {"familySide": "other"},
        {"vipTier": -1},
        {"vipTier": 6},
        {"note": "N" * 201},
        {"wantsToSitWith": [f"g_{i:012x}" for i in range(1, 12)]},
        {"wantsToSitWith": ["g_000000000001", "g_000000000001"]},
        {"wantsToSitWith": ["g_a1b2c3d4e5f6"]},
        {"sponsorId": "g_a1b2c3d4e5f6"},
        {"failedPinAttempts": -1},
        {"unexpected": "nope"},
    ]
    for overrides in bad_cases:
        with pytest.raises(ValidationError):
            Guest.model_validate(_base_guest_payload(**overrides))


def test_cluster_validation() -> None:
    cluster = Cluster.model_validate(
        {
            "id": "c_a1b2c3d4e5f6",
            "name": "Mehta Family",
            "ownerId": "g_a1b2c3d4e5f6",
            "createdAt": NOW.isoformat(),
        }
    )
    assert cluster.needs == ClusterNeeds(wheelchair=False, elders=False, kids=False)
    assert cluster.closed is False
    assert cluster.pinned_table_id is None
    assert cluster.version == 1

    bad_cases = [
        {"id": "x_a1b2c3d4e5f6"},
        {"ownerId": "m_a1b2c3d4e5f6"},
        {"name": ""},
        {"name": "   "},
        {"name": "C" * 81},
        {"pinnedTableId": "bad_table"},
        {"version": 0},
        {"needs": {"wheelchair": True, "unknown": False}},
        {"extra": 1},
    ]
    base = {
        "id": "c_a1b2c3d4e5f6",
        "name": "Mehta Family",
        "ownerId": "g_a1b2c3d4e5f6",
        "createdAt": NOW.isoformat(),
    }
    for overrides in bad_cases:
        with pytest.raises(ValidationError):
            Cluster.model_validate({**base, **overrides})


def test_invite_validation() -> None:
    invite = Invite.model_validate(
        {
            "id": "i_a1b2c3d4e5f6",
            "clusterId": "c_a1b2c3d4e5f6",
            "inviterId": "g_000000000001",
            "inviteeId": "g_000000000002",
            "createdAt": NOW.isoformat(),
        }
    )
    assert invite.status == "pending"
    assert invite.responded_at is None

    base = {
        "id": "i_a1b2c3d4e5f6",
        "clusterId": "c_a1b2c3d4e5f6",
        "inviterId": "g_000000000001",
        "inviteeId": "g_000000000002",
        "createdAt": NOW.isoformat(),
    }
    for overrides in (
        {"id": "inv_123456"},
        {"inviterId": "g_000000000002"},
        {"status": "expired"},
        {"extra": 1},
    ):
        with pytest.raises(ValidationError):
            Invite.model_validate({**base, **overrides})


def test_dispute_validation() -> None:
    open_dispute = Dispute.model_validate(
        {
            "id": "d_a1b2c3d4e5f6",
            "guestId": "g_000000000001",
            "claimantPhone": " +919876543210 ",
            "note": "This is actually my name.",
            "createdAt": NOW.isoformat(),
        }
    )
    assert open_dispute.status == "open"
    assert open_dispute.resolution is None
    assert open_dispute.claimant_phone == "+919876543210"

    resolved = Dispute.model_validate(
        {
            "id": "d_a1b2c3d4e5f6",
            "guestId": "g_000000000001",
            "claimantPhone": "+919876543210",
            "status": "resolved",
            "resolution": "claimant",
            "createdAt": NOW.isoformat(),
            "resolvedAt": NOW.isoformat(),
        }
    )
    assert resolved.resolution == "claimant"

    base = {
        "id": "d_a1b2c3d4e5f6",
        "guestId": "g_000000000001",
        "claimantPhone": "+919876543210",
        "createdAt": NOW.isoformat(),
    }
    for overrides in (
        {"id": "bad_123456"},
        {"claimantPhone": "   "},
        {"note": "X" * 201},
        {"status": "open", "resolution": "incumbent"},
        {"status": "resolved", "resolution": None},
        {"status": "closed"},
        {"extra": 1},
    ):
        with pytest.raises(ValidationError):
            Dispute.model_validate({**base, **overrides})


def _collect_schema_keys(node: Any) -> set[str]:
    keys: set[str] = set()
    if isinstance(node, dict):
        props = node.get("properties")
        if isinstance(props, dict):
            keys.update(props.keys())
        for value in node.values():
            keys.update(_collect_schema_keys(value))
    elif isinstance(node, list):
        for item in node:
            keys.update(_collect_schema_keys(item))
    return keys


def test_public_models_do_not_expose_private_fields() -> None:
    model_classes = [
        obj
        for _, obj in inspect.getmembers(public_models, inspect.isclass)
        if issubclass(obj, BaseModel)
        and obj.__module__ == public_models.__name__
    ]
    assert PublicGuest in model_classes
    assert PublicDirectoryGuest in model_classes
    assert PublicClusterMember in model_classes
    assert PublicCluster in model_classes
    assert PublicInvite in model_classes
    assert PublicDisputeReceipt in model_classes
    assert PublicMeResponse in model_classes

    for cls in model_classes:
        field_names = set(cls.model_fields.keys())
        aliases = {f.alias for f in cls.model_fields.values() if f.alias is not None}
        schema_keys = _collect_schema_keys(cls.model_json_schema())
        leaked = (field_names | aliases | schema_keys) & PRIVATE_FIELDS
        assert not leaked, f"{cls.__name__} leaks private fields: {sorted(leaked)}"

    secret_phone = "+919998887776"
    secret_hash = "SENTINEL_PIN_HASH_VALUE"
    secret_salt = "SENTINEL_PIN_SALT_VALUE"
    guest = Guest.model_validate(
        _base_guest_payload(
            phone=secret_phone,
            pinHash=secret_hash,
            pinSalt=secret_salt,
            failedPinAttempts=4,
            pinLockedUntil=NOW.isoformat(),
            claimedAt=NOW.isoformat(),
            clusterId="c_a1b2c3d4e5f6",
            clusterJoinedAt=NOW.isoformat(),
            wheelchair=True,
        )
    )
    cluster = Cluster.model_validate(
        {
            "id": "c_a1b2c3d4e5f6",
            "name": "Mehta Family",
            "ownerId": guest.id,
            "createdAt": NOW.isoformat(),
        }
    )
    invite = Invite.model_validate(
        {
            "id": "i_a1b2c3d4e5f6",
            "clusterId": cluster.id,
            "inviterId": guest.id,
            "inviteeId": "g_000000000002",
            "createdAt": NOW.isoformat(),
        }
    )
    dispute = Dispute.model_validate(
        {
            "id": "d_a1b2c3d4e5f6",
            "guestId": guest.id,
            "claimantPhone": secret_phone,
            "createdAt": NOW.isoformat(),
        }
    )

    me = PublicMeResponse(
        guest=PublicGuest.from_guest(guest),
        cluster=PublicCluster.from_cluster(cluster, [guest]),
        incomingInvites=[],
        outgoingInvites=[PublicInvite.from_invite(invite)],
    )
    directory_entry = PublicDirectoryGuest.from_guest(guest)
    dispute_receipt = PublicDisputeReceipt.from_dispute(dispute)

    for public_obj in (me, directory_entry, dispute_receipt):
        dumped = json.dumps(public_obj.model_dump(mode="json", by_alias=True))
        for secret in (secret_phone, secret_hash, secret_salt):
            assert secret not in dumped
        for key in PRIVATE_FIELDS:
            assert f'"{key}"' not in dumped

    # Strict extra="forbid" ensures raw Guest dicts cannot accidentally pass as PublicGuest.
    raw_guest = {**guest.model_dump(mode="json", by_alias=True), "claimed": True}
    with pytest.raises(ValidationError):
        PublicGuest.model_validate(raw_guest)
