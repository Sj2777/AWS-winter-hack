"""Public RSVP persistence, duplicate handling and CSV snapshots."""

import csv
import io

import boto3
import pytest
from app.config import Settings
from app.errors import AppError
from app.main import create_app
from app.repo.dynamodb import DynamoDBEventRepository
from app.repo.local_csv import LocalCsvEventRepository
from app.storage.guest_csv import S3GuestCsvStorage
from fastapi.testclient import TestClient
from moto import mock_aws


def submission(first_id="m_guest01", second_id="m_guest02"):
    return {
        "primaryName": "Riya Shah",
        "side": "bride",
        "relation": "Cousin",
        "familyName": "Shah family",
        "members": [
            {
                "id": first_id,
                "name": "Riya Shah",
                "age": 32,
                "uncertain": False,
                "wheelchair": False,
                "warmPreferred": False,
            },
            {
                "id": second_id,
                "name": "Meera Shah",
                "age": 65,
                "uncertain": False,
                "wheelchair": True,
                "warmPreferred": True,
            },
        ],
        "specialNote": "Step-free route",
    }


@pytest.fixture
def local_app(tmp_path, monkeypatch):
    monkeypatch.setattr("app.main.seed_redesign_demo_event", lambda *args: None)
    monkeypatch.setattr("app.main.seed_sample_event_4", lambda *args: None)
    app = create_app(Settings(env="local", auth_mode="dev"))
    app.state.event_repo = LocalCsvEventRepository(tmp_path)
    return app


def test_rsvp_updates_local_csv_and_deduplicates(local_app, tmp_path):
    client = TestClient(local_app)
    headers = {"X-Dev-User": "owner"}
    event_id = client.post("/api/v1/events", headers=headers, json={"name": "Wedding"}).json()["id"]
    url = f"/api/v1/public/events/{event_id}/rsvp"
    assert client.post(url, json=submission()).json() == {"memberId": "m_guest01"}
    # A second form submission has fresh IDs but the same people.
    assert client.post(url, json=submission("m_other01", "m_other02")).json() == {
        "memberId": "m_guest01"
    }
    rows = list(
        csv.DictReader(io.StringIO((tmp_path / f"{event_id}.csv").read_text(encoding="utf-8")))
    )
    assert [r["Name"] for r in rows] == ["Riya Shah", "Meera Shah"]
    restored = LocalCsvEventRepository(tmp_path).get(event_id).event
    assert len(restored.families) == 1
    exported = client.get(f"/api/v1/events/{event_id}/guests.csv", headers=headers)
    assert exported.status_code == 200
    assert len(list(csv.DictReader(io.StringIO(exported.text)))) == 2

    updated = submission("m_other01", "m_other02")
    updated["members"].append(
        {
            "id": "m_guest03",
            "name": "Dev Shah",
            "age": 12,
            "uncertain": False,
            "wheelchair": False,
            "warmPreferred": False,
        }
    )
    assert client.post(url, json=updated).json() == {"memberId": "m_guest01"}
    restored = LocalCsvEventRepository(tmp_path).get(event_id).event
    assert len(restored.families) == 1
    assert len(restored.families[0].members) == 3


def test_csv_failure_can_be_retried_without_duplicate_guests(local_app):
    class FailingStorage:
        def save(self, event):
            raise AppError("CSV sync failed", status_code=503, code="csv_sync_unavailable")

    local_app.state.guest_csv_storage = FailingStorage()
    client = TestClient(local_app)
    event_id = client.post(
        "/api/v1/events", headers={"X-Dev-User": "owner"}, json={"name": "Wedding"}
    ).json()["id"]
    url = f"/api/v1/public/events/{event_id}/rsvp"
    assert client.post(url, json=submission()).status_code == 503
    local_app.state.guest_csv_storage = None
    assert client.post(url, json=submission("m_other01", "m_other02")).status_code == 200
    event = local_app.state.event_repo.get(event_id).event
    assert sum(len(f.members) for f in event.families) == 2


def test_rsvp_dynamodb_and_private_s3_csv(local_app):
    with mock_aws():
        dynamo = boto3.client("dynamodb", region_name="ap-south-1")
        dynamo.create_table(
            TableName="events",
            BillingMode="PAY_PER_REQUEST",
            AttributeDefinitions=[
                {"AttributeName": "PK", "AttributeType": "S"},
                {"AttributeName": "SK", "AttributeType": "S"},
            ],
            KeySchema=[
                {"AttributeName": "PK", "KeyType": "HASH"},
                {"AttributeName": "SK", "KeyType": "RANGE"},
            ],
        )
        s3 = boto3.client("s3", region_name="ap-south-1")
        s3.create_bucket(
            Bucket="rsvp-private-test",
            CreateBucketConfiguration={"LocationConstraint": "ap-south-1"},
        )
        local_app.state.event_repo = DynamoDBEventRepository("events", client=dynamo)
        store = S3GuestCsvStorage("rsvp-private-test", client=s3)
        local_app.state.guest_csv_storage = store
        client = TestClient(local_app)
        headers = {"X-Dev-User": "owner"}
        event_id = client.post("/api/v1/events", headers=headers, json={"name": "Wedding"}).json()[
            "id"
        ]
        before = local_app.state.event_repo.get(event_id).event
        url = f"/api/v1/public/events/{event_id}/rsvp"
        response = client.post(url, json=submission())
        assert response.status_code == 200, response.text
        assert client.post(url, json=submission("m_other01", "m_other02")).status_code == 200
        # An older concurrent snapshot cannot replace the latest CSV.
        store.save(before)
        obj = s3.get_object(Bucket="rsvp-private-test", Key=store.key(event_id))
        rows = list(csv.DictReader(io.StringIO(obj["Body"].read().decode("utf-8"))))
        assert [r["Name"] for r in rows] == ["Riya Shah", "Meera Shah"]
        assert client.delete(f"/api/v1/events/{event_id}", headers=headers).status_code == 204
        assert not s3.list_objects_v2(Bucket="rsvp-private-test").get("Contents")
