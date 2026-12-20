"""Focused coverage for phase, claim/PIN, and cluster invite contracts."""

from __future__ import annotations

import datetime as dt

import pytest
from app.config import Settings as AppSettings
from app.domain.models import Event, Guest, Invite, Phase, Settings, Table
from app.domain.services.claims import claim_guest, login_guest
from app.domain.services.clusters import add_member, create_cluster, respond_invite
from app.domain.services.phase import change_phase, effective_phase, require_phase
from app.errors import AppError
from app.main import create_app
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient

NOW = dt.datetime(2027, 1, 1, tzinfo=dt.UTC)


def _event() -> Event:
    return Event(
        id="e_redesign01",
        name="Test",
        revision=0,
        createdAt=NOW,
        updatedAt=NOW,
        settings=Settings(expectedGuests=None, defaultSeatsPerTable=10),
        tables=[Table(id="t_redesign01", label="T1", seats=10, tags=[])],
        blueprint=None,
        families=[],
        constraints=[],
    )


def _guest(guest_id: str, name: str, *, claimed: bool = False) -> Guest:
    return Guest(
        id=guest_id,
        name=name,
        age=30,
        source="csv",
        status="invited",
        claimedAt=NOW if claimed else None,
        createdAt=NOW,
        updatedAt=NOW,
    )


def test_phase_deadline_is_lazy_and_freeze_cancels_pending_invites() -> None:
    repo = InMemoryEventRepository()
    event = _event().model_copy(
        update={
            "settings": Settings(
                expectedGuests=None,
                defaultSeatsPerTable=10,
                deadline=NOW + dt.timedelta(hours=1),
                phase=Phase.COLLECTING,
            )
        }
    )
    repo.create("owner", event)
    repo.put_invite(
        event.id,
        Invite(
            id="i_000000000001",
            clusterId="c_000000000001",
            inviterId="g_000000000001",
            inviteeId="g_000000000002",
            status="pending",
            createdAt=NOW,
        ),
    )
    assert effective_phase(event, NOW + dt.timedelta(hours=1)) is Phase.FROZEN
    with pytest.raises(AppError) as exc:
        require_phase(event, Phase.COLLECTING, now=NOW + dt.timedelta(hours=1))
    assert exc.value.code == "phase_closed"
    frozen = change_phase(repo, event, "freeze", now=NOW)
    assert frozen.settings.phase is Phase.FROZEN
    assert frozen.revision == 1
    assert repo.get_invite(event.id, "i_000000000001").status == "cancelled"  # type: ignore[union-attr]


def test_phase_open_freeze_reopen_and_future_deadline_validation() -> None:
    repo = InMemoryEventRepository()
    event = _event()
    repo.create("owner", event)
    repo.put_guests(event.id, [_guest("g_000000000001", "Asha")])
    opened = change_phase(repo, event, "open", now=NOW)
    assert opened.settings.phase is Phase.COLLECTING
    frozen = change_phase(repo, opened, "freeze", now=NOW)
    reopened = change_phase(repo, frozen, "reopen", NOW + dt.timedelta(days=1), now=NOW)
    assert reopened.settings.phase is Phase.COLLECTING
    assert reopened.settings.deadline == NOW + dt.timedelta(days=1)
    with pytest.raises(AppError) as exc:
        change_phase(repo, frozen, "reopen", NOW - dt.timedelta(seconds=1), now=NOW)
    assert exc.value.code == "validation_error"


def test_claim_returns_pin_and_token_login_enforces_lockout() -> None:
    repo = InMemoryEventRepository()
    event = _event().model_copy(
        update={
            "settings": Settings(
                expectedGuests=None,
                defaultSeatsPerTable=10,
                phase=Phase.COLLECTING,
            )
        }
    )
    repo.create("owner", event)
    repo.put_guests(event.id, [_guest("g_000000000001", "Asha")])
    result = claim_guest(repo, event, "g_000000000001", phone="+911234567890")
    assert len(result.pin) == 4
    assert login_guest(repo, event, result.guest.id, result.pin).count(".") == 1
    assert result.guest.phone == "+911234567890"


def test_five_wrong_pins_lock_login_for_fifteen_minutes() -> None:
    repo = InMemoryEventRepository()
    event = _event().model_copy(
        update={
            "settings": Settings(
                expectedGuests=None, defaultSeatsPerTable=10, phase=Phase.COLLECTING
            )
        }
    )
    repo.create("owner", event)
    repo.put_guests(event.id, [_guest("g_000000000001", "Asha")])
    result = claim_guest(repo, event, "g_000000000001", phone="+911234567890")
    for attempt in range(5):
        with pytest.raises(AppError) as exc:
            login_guest(repo, event, result.guest.id, "0000")
        assert exc.value.code == ("pin_locked" if attempt == 4 else "invalid_pin")
    with pytest.raises(AppError) as exc:
        login_guest(repo, event, result.guest.id, result.pin)
    assert exc.value.code == "pin_locked"


def test_claim_route_returns_phase_closed_after_lazy_deadline() -> None:
    repo = InMemoryEventRepository()
    event = _event().model_copy(
        update={
            "settings": Settings(
                expectedGuests=None,
                defaultSeatsPerTable=10,
                phase=Phase.COLLECTING,
                deadline=dt.datetime.now(dt.UTC) - dt.timedelta(seconds=1),
            )
        }
    )
    repo.create("owner", event)
    repo.put_guests(event.id, [_guest("g_000000000001", "Asha")])
    app = create_app(AppSettings(env="local", auth_mode="dev"))
    app.state.event_repo = repo
    response = TestClient(app).post(
        f"/api/v1/public/events/{event.id}/guests/g_000000000001/claim",
        json={"phone": "+911234567890"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "phase_closed"


def test_unclaimed_guest_direct_add_then_claimed_guest_invite_accepts_move() -> None:
    repo = InMemoryEventRepository()
    event = _event().model_copy(
        update={
            "settings": Settings(
                expectedGuests=None,
                defaultSeatsPerTable=10,
                phase=Phase.COLLECTING,
            )
        }
    )
    repo.create("owner", event)
    owner, direct, claimed = (
        _guest("g_000000000001", "Owner", claimed=True),
        _guest("g_000000000002", "Grandma"),
        _guest("g_000000000003", "Cousin", claimed=True),
    )
    repo.put_guests(event.id, [owner, direct, claimed])
    cluster = create_cluster(repo, event, owner, "Family", [direct.id])
    invite = add_member(repo, event, owner, cluster.id, claimed.id)
    assert invite["result"] == "invited"
    invite_record = repo.get_invite(event.id, invite["inviteId"])
    assert invite_record is not None
    result = respond_invite(repo, event, claimed, invite_record.id, True)
    assert result.status == "accepted"
    assert repo.get_guest(event.id, claimed.id).cluster_id == cluster.id  # type: ignore[union-attr]


def test_create_cluster_and_plus_one_serialize_in_get_me() -> None:
    from app.api.public import PlusOneRequest, create_plus_one, get_me
    from app.domain.public_models import PublicCluster

    repo = InMemoryEventRepository()
    event = _event().model_copy(
        update={
            "settings": Settings(
                expectedGuests=None,
                defaultSeatsPerTable=10,
                phase=Phase.COLLECTING,
            )
        }
    )
    repo.create("owner", event)
    guest = _guest("g_000000000001", "Shreya", claimed=True)
    repo.put_guests(event.id, [guest])

    cluster = create_cluster(repo, event, guest, None, [])
    updated_guest = repo.get_guest(event.id, guest.id)
    assert updated_guest is not None
    public_cluster = PublicCluster.from_cluster(cluster, [updated_guest])
    assert public_cluster.version == 0

    plus_one = create_plus_one(
        event.id,
        PlusOneRequest(name="Plus One", age=28),
        updated_guest,
        repo,
        AppSettings(env="local", auth_mode="dev"),
    )
    assert plus_one.sponsor_id == guest.id

    me = get_me(event.id, repo, updated_guest)
    assert me.cluster is not None
    assert me.cluster.id == cluster.id
    assert [p.id for p in me.plus_ones] == [plus_one.id]
