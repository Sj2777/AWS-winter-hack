"""Organizer guest CRUD and identity dispute routes."""

from __future__ import annotations

import datetime as dt

from app.config import Settings as AppSettings
from app.domain.models import Cluster, Guest, Invite, Phase, Table
from app.main import create_app
from app.repo.memory import InMemoryEventRepository
from fastapi.testclient import TestClient

NOW = dt.datetime.now(dt.UTC)


def _client_repo() -> tuple[TestClient, InMemoryEventRepository, dict[str, str]]:
    app = create_app(AppSettings(env="local", auth_mode="dev"))
    repo = InMemoryEventRepository()
    app.state.event_repo = repo
    return TestClient(app), repo, {"X-Dev-User": "organizer"}


def _create_event(client: TestClient, headers: dict[str, str], *, collecting: bool = False) -> str:
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Admin Test"}).json()[
        "id"
    ]
    if collecting:
        stored = client.app.state.event_repo.get(event_id)
        changed = stored.event.model_copy(
            update={
                "settings": stored.event.settings.model_copy(update={"phase": Phase.COLLECTING}),
                "tables": [Table(id="t_admin01", label="T1", seats=10, tags=[])],
            }
        )
        client.app.state.event_repo.save_inputs(changed, stored.event.revision)
    return event_id


def test_organizer_guest_crud_revision_counts_and_private_fields() -> None:
    client, repo, headers = _client_repo()
    event_id = _create_event(client, headers)
    base = f"/api/v1/events/{event_id}"
    added = client.post(
        f"{base}/guests",
        headers=headers,
        json={"name": "Asha", "age": 34, "familySide": "bride", "vipTier": 2},
    )
    assert added.status_code == 201
    guest = added.json()
    assert "pinHash" not in guest and "pinSalt" not in guest
    revision = repo.get(event_id).event.revision
    assert revision == 1

    updated = client.patch(
        f"{base}/guests/{guest['id']}",
        headers=headers,
        json={"name": "Asha Sharma", "wheelchair": True},
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Asha Sharma"
    assert repo.get(event_id).event.revision == 2
    listed = client.get(f"{base}/guests", headers=headers)
    assert listed.status_code == 200 and len(listed.json()) == 1
    assert client.get(f"{base}/responses", headers=headers).json() == {
        "total": 1,
        "claimed": 0,
        "unclaimed": 1,
        "inCluster": 0,
        "unclustered": 1,
        "pendingQueue": 0,
        "openDisputes": 0,
    }
    deleted = client.delete(f"{base}/guests/{guest['id']}", headers=headers)
    assert deleted.status_code == 204
    assert repo.get(event_id).event.revision == 3


def test_organizer_delete_transfers_cluster_ownership() -> None:
    client, repo, headers = _client_repo()
    event_id = _create_event(client, headers)
    base = f"/api/v1/events/{event_id}/guests"
    owner = client.post(
        base, headers=headers, json={"name": "Owner", "age": 40}
    ).json()
    member = client.post(
        base, headers=headers, json={"name": "Member", "age": 30}
    ).json()
    cluster = Cluster(
        id="c_000000000009", name="Family", ownerId=owner["id"], createdAt=NOW
    )
    repo.create_cluster(event_id, cluster, owner["id"], [member["id"]])
    deleted = client.delete(f"{base}/{owner['id']}", headers=headers)
    assert deleted.status_code == 204
    assert repo.get_cluster(event_id, cluster.id).owner_id == member["id"]  # type: ignore[union-attr]


def test_dispute_claimant_resolution_resets_guest_and_preserves_phone_evidence() -> None:
    client, repo, headers = _client_repo()
    event_id = _create_event(client, headers, collecting=True)
    now = NOW
    disputed = Guest(
        id="g_000000000001",
        name="Riya",
        age=30,
        source="csv",
        status="invited",
        phone="+910000000001",
        pinHash="hash",
        pinSalt="salt",
        claimedAt=now,
        createdAt=now,
        updatedAt=now,
    )
    member = Guest(
        id="g_000000000002",
        name="Asha",
        age=32,
        source="csv",
        status="invited",
        createdAt=now,
        updatedAt=now,
    )
    repo.put_guests(event_id, [disputed, member])
    cluster = Cluster(id="c_000000000001", name="Family", ownerId=disputed.id, createdAt=now)
    repo.create_cluster(event_id, cluster, disputed.id, [member.id])
    repo.put_invite(
        event_id,
        Invite(
            id="i_000000000001",
            clusterId=cluster.id,
            inviterId=disputed.id,
            inviteeId="g_000000000003",
            status="pending",
            createdAt=now,
        ),
    )

    base = f"/api/v1/events/{event_id}"
    dispute_response = client.post(
        f"/api/v1/public/events/{event_id}/guests/{disputed.id}/disputes",
        json={"phone": "+919999999999", "note": "Identity check"},
    )
    assert dispute_response.status_code == 201
    dispute_id = dispute_response.json()["id"]
    before = client.get(f"{base}/disputes", headers=headers).json()[0]
    assert before["incumbentPhone"] == "+910000000001"
    assert before["claimantPhone"] == "+919999999999"

    resolved = client.post(
        f"{base}/disputes/{dispute_id}/resolve",
        headers=headers,
        json={"winner": "claimant"},
    )
    assert resolved.status_code == 200
    reset = repo.get_guest(event_id, disputed.id)
    assert reset is not None
    assert reset.claimed_at is None and reset.phone is None and reset.pin_hash is None
    assert reset.cluster_id is None and reset.wants_to_sit_with == [] and reset.note == ""
    assert repo.get_cluster(event_id, cluster.id).owner_id == member.id  # type: ignore[union-attr]
    assert repo.get_invite(event_id, "i_000000000001").status == "cancelled"  # type: ignore[union-attr]
    after = client.get(f"{base}/disputes", headers=headers).json()[0]
    assert after["incumbentPhone"] == "+910000000001"
    assert after["claimantPhone"] == "+919999999999"

    reclaim = client.post(
        f"/api/v1/public/events/{event_id}/guests/{disputed.id}/claim",
        json={"phone": "+918888888888"},
    )
    assert reclaim.status_code == 201


def test_dispute_incumbent_resolution_leaves_claim_unchanged() -> None:
    client, repo, headers = _client_repo()
    event_id = _create_event(client, headers, collecting=True)
    now = NOW
    guest = Guest(
        id="g_000000000004",
        name="Mina",
        age=30,
        source="csv",
        status="invited",
        phone="+910000000004",
        claimedAt=now,
        createdAt=now,
        updatedAt=now,
    )
    repo.put_guests(event_id, [guest])
    dispute = client.post(
        f"/api/v1/public/events/{event_id}/guests/{guest.id}/disputes",
        json={"phone": "+919999999998"},
    ).json()
    response = client.post(
        f"/api/v1/events/{event_id}/disputes/{dispute['id']}/resolve",
        headers=headers,
        json={"winner": "incumbent"},
    )
    assert response.status_code == 200
    unchanged = repo.get_guest(event_id, guest.id)
    assert unchanged is not None
    assert unchanged.claimed_at == now and unchanged.phone == "+910000000004"
