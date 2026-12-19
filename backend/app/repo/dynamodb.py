"""DynamoDB single-table EventRepository implementation."""

from __future__ import annotations

import datetime as dt
import time
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

from app.domain.models import (
    MAX_CLUSTERS_PER_EVENT,
    MAX_GUESTS_PER_EVENT,
    Blueprint,
    Cluster,
    Dispute,
    Event,
    EventSummary,
    Guest,
    Invite,
    Plan,
)
from app.errors import LimitExceededError, NotFoundError, RevisionConflictError
from app.repo.base import (
    UNSET,
    ConditionFailed,
    StoredEvent,
    _UnsetType,
    normalize_model_fields,
    utc_now_precise,
)

DYNAMODB_MAX_ITEM_BYTES = 400 * 1024
_BATCH_WRITE_CHUNK = 25
_MAX_BATCH_RETRIES = 6
_MAX_TX_RETRIES = 4
_INPUTS_SK = "INPUTS"
_PLAN_LATEST_SK = "PLAN#LATEST"
_PLAN_PUBLISHED_SK = "PLAN#PUBLISHED"
_GUEST_SK_PREFIX = "GUEST#"
_CLUSTER_SK_PREFIX = "CLUSTER#"
_INVITE_SK_PREFIX = "INVITE#"
_DISPUTE_SK_PREFIX = "DISPUTE#"
_CLUSTER_MEMBER_COUNT_ATTR = "memberCount"

_serializer = TypeSerializer()
_deserializer = TypeDeserializer()


def _event_pk(event_id: str) -> str:
    return f"EVENT#{event_id}"


def _user_pk(user_id: str) -> str:
    return f"USER#{user_id}"


def _event_sk(event_id: str) -> str:
    return f"EVENT#{event_id}"


def _guest_sk(guest_id: str) -> str:
    return f"{_GUEST_SK_PREFIX}{guest_id}"


def _cluster_sk(cluster_id: str) -> str:
    return f"{_CLUSTER_SK_PREFIX}{cluster_id}"


def _invite_sk(invite_id: str) -> str:
    return f"{_INVITE_SK_PREFIX}{invite_id}"


def _dispute_sk(dispute_id: str) -> str:
    return f"{_DISPUTE_SK_PREFIX}{dispute_id}"


def _format_utc_iso(ts: dt.datetime) -> str:
    aware = ts if ts.tzinfo is not None else ts.replace(tzinfo=dt.UTC)
    return aware.astimezone(dt.UTC).isoformat().replace("+00:00", "Z")


def _strip_meta(data: dict[str, Any], *extra_keys: str) -> dict[str, Any]:
    data.pop("PK", None)
    data.pop("SK", None)
    for key in extra_keys:
        data.pop(key, None)
    return data


def _to_ddb_python(value: Any) -> Any:
    """Convert Python floats to Decimal while preserving bools, ints, strs, and None."""
    if value is None or isinstance(value, (bool, str, int)):
        return value
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, list):
        return [_to_ddb_python(item) for item in value]
    if isinstance(value, dict):
        return {k: _to_ddb_python(v) for k, v in value.items()}
    return value


def _from_ddb_python(value: Any) -> Any:
    """Convert DynamoDB Decimals back to int (when integral) or float."""
    if isinstance(value, Decimal):
        if value == value.to_integral_value():
            return int(value)
        return float(value)
    if isinstance(value, list):
        return [_from_ddb_python(item) for item in value]
    if isinstance(value, dict):
        return {k: _from_ddb_python(v) for k, v in value.items()}
    return value


def _serialize_item(item: dict[str, Any]) -> dict[str, dict[str, Any]]:
    converted = _to_ddb_python(item)
    return {k: _serializer.serialize(v) for k, v in converted.items()}


def _deserialize_item(raw_item: dict[str, dict[str, Any]]) -> dict[str, Any]:
    unpacked = {k: _deserializer.deserialize(v) for k, v in raw_item.items()}
    return _from_ddb_python(unpacked)


def _estimate_attr_bytes(attr: dict[str, Any]) -> int:
    """Estimate DynamoDB AttributeValue storage size in bytes."""
    if "S" in attr:
        return len(attr["S"].encode("utf-8"))
    if "N" in attr:
        # DynamoDB stores numbers in variable length up to 21 bytes.
        digits = attr["N"].lstrip("-").replace(".", "")
        return min(21, (len(digits) + 1) // 2 + 2)
    if "B" in attr:
        return len(attr["B"])
    if "BOOL" in attr or "NULL" in attr:
        return 1
    if "L" in attr:
        return 3 + sum(1 + _estimate_attr_bytes(el) for el in attr["L"])
    if "M" in attr:
        return 3 + sum(
            len(k.encode("utf-8")) + _estimate_attr_bytes(v) + 2 for k, v in attr["M"].items()
        )
    return 0


def estimate_dynamodb_item_bytes(item: dict[str, Any]) -> int:
    """Estimate the DynamoDB item size in bytes for a Python dict."""
    serialized = _serialize_item(item)
    return sum(len(k.encode("utf-8")) + _estimate_attr_bytes(v) for k, v in serialized.items())


def _build_inputs_item(user_id: str, event: Event) -> dict[str, Any]:
    payload = event.model_dump(mode="json", by_alias=True)
    return {
        "PK": _event_pk(event.id),
        "SK": _INPUTS_SK,
        "ownerId": user_id,
        **payload,
    }


def _build_summary_item(user_id: str, event: Event) -> dict[str, Any]:
    member_count = sum(len(family.members) for family in event.families)
    return {
        "PK": _user_pk(user_id),
        "SK": _event_sk(event.id),
        "id": event.id,
        "name": event.name,
        "date": event.date.isoformat() if event.date is not None else None,
        "updatedAt": event.model_dump(mode="json", by_alias=True)["updatedAt"],
        "memberCount": member_count,
        "tableCount": len(event.tables),
        "revision": event.revision,
    }


class DynamoDBEventRepository:
    """Single-table DynamoDB EventRepository using TransactWriteItems."""

    def __init__(self, table_name: str, client: Any | None = None) -> None:
        self._table_name = table_name
        self._client = client if client is not None else boto3.client("dynamodb")

    def _get_owner_id(self, event_id: str) -> str | None:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _INPUTS_SK}),
            ConsistentRead=True,
            ProjectionExpression="ownerId",
        )
        raw = resp.get("Item")
        if not raw:
            return None
        return _deserialize_item(raw).get("ownerId")

    def create(self, user_id: str, event: Event) -> Event:
        inputs_item = _build_inputs_item(user_id, event)
        item_bytes = estimate_dynamodb_item_bytes(inputs_item)
        if item_bytes > DYNAMODB_MAX_ITEM_BYTES:
            raise LimitExceededError(
                limit="event_item_bytes",
                max_value=DYNAMODB_MAX_ITEM_BYTES,
                actual=item_bytes,
                message="Event data exceeds the maximum item size.",
            )

        summary_item = _build_summary_item(user_id, event)
        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Put": {
                            "TableName": self._table_name,
                            "Item": _serialize_item(inputs_item),
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                    {
                        "Put": {
                            "TableName": self._table_name,
                            "Item": _serialize_item(summary_item),
                            "ConditionExpression": "attribute_not_exists(PK)",
                        }
                    },
                ]
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                raise ValueError(f"Event {event.id!r} already exists.") from exc
            raise

        stored = self.get(event.id)
        if stored is None:
            raise RuntimeError(f"Created event {event.id!r} could not be read back.")
        return stored.event

    def get(self, event_id: str) -> StoredEvent | None:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _INPUTS_SK}),
            ConsistentRead=True,
        )
        raw = resp.get("Item")
        if not raw:
            return None
        data = _deserialize_item(raw)
        owner_id = data.pop("ownerId")
        data.pop("PK", None)
        data.pop("SK", None)
        return StoredEvent(owner_id=owner_id, event=Event.model_validate(data))

    def list_by_user(self, user_id: str) -> list[EventSummary]:
        summaries: list[EventSummary] = []
        kwargs: dict[str, Any] = {
            "TableName": self._table_name,
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :sk_prefix)",
            "ExpressionAttributeValues": _serialize_item(
                {":pk": _user_pk(user_id), ":sk_prefix": "EVENT#"}
            ),
        }
        while True:
            resp = self._client.query(**kwargs)
            for raw in resp.get("Items", []):
                data = _deserialize_item(raw)
                summaries.append(
                    EventSummary(
                        id=data["id"],
                        name=data["name"],
                        date=data.get("date"),
                        updatedAt=data["updatedAt"],
                        memberCount=data["memberCount"],
                        tableCount=data["tableCount"],
                    )
                )
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            kwargs["ExclusiveStartKey"] = last_key

        summaries.sort(key=lambda s: s.updated_at, reverse=True)
        return summaries

    def save_inputs(self, event: Event, expected_revision: int) -> Event:
        existing = self.get(event.id)
        if existing is None:
            raise NotFoundError("Event not found.")
        owner_id = existing.owner_id
        new_revision = expected_revision + 1

        merged_event = existing.event.model_copy(
            update={
                "settings": event.settings,
                "tables": event.tables,
                "families": event.families,
                "constraints": event.constraints,
                "updated_at": event.updated_at,
                "revision": new_revision,
            }
        )
        item_bytes = estimate_dynamodb_item_bytes(_build_inputs_item(owner_id, merged_event))
        if item_bytes > DYNAMODB_MAX_ITEM_BYTES:
            raise LimitExceededError(
                limit="event_item_bytes",
                max_value=DYNAMODB_MAX_ITEM_BYTES,
                actual=item_bytes,
                message="Event data exceeds the maximum item size.",
            )

        payload = merged_event.model_dump(mode="json", by_alias=True)
        member_count = sum(len(family.members) for family in merged_event.families)
        table_count = len(merged_event.tables)

        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": _serialize_item({"PK": _event_pk(event.id), "SK": _INPUTS_SK}),
                            "ConditionExpression": "revision = :expected_rev",
                            "UpdateExpression": (
                                "SET settings = :settings, tables = :tables, "
                                "families = :families, #constraints = :constraints, "
                                "revision = :new_rev, updatedAt = :ua"
                            ),
                            "ExpressionAttributeNames": {"#constraints": "constraints"},
                            "ExpressionAttributeValues": _serialize_item(
                                {
                                    ":expected_rev": expected_revision,
                                    ":settings": payload["settings"],
                                    ":tables": payload["tables"],
                                    ":families": payload["families"],
                                    ":constraints": payload["constraints"],
                                    ":new_rev": new_revision,
                                    ":ua": payload["updatedAt"],
                                }
                            ),
                        }
                    },
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": _serialize_item(
                                {"PK": _user_pk(owner_id), "SK": _event_sk(event.id)}
                            ),
                            "ConditionExpression": "attribute_exists(PK)",
                            "UpdateExpression": (
                                "SET updatedAt = :ua, memberCount = :mc, "
                                "tableCount = :tc, revision = :new_rev"
                            ),
                            "ExpressionAttributeValues": _serialize_item(
                                {
                                    ":ua": payload["updatedAt"],
                                    ":mc": member_count,
                                    ":tc": table_count,
                                    ":new_rev": new_revision,
                                }
                            ),
                        }
                    },
                ]
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                current = self.get(event.id)
                if current is None:
                    raise NotFoundError("Event not found.") from exc
                raise RevisionConflictError(current_revision=current.event.revision) from exc
            raise

        stored = self.get(event.id)
        if stored is None:
            raise NotFoundError("Event not found.")
        return stored.event

    def update_metadata(
        self,
        event_id: str,
        *,
        name: str | _UnsetType = UNSET,
        date: dt.date | None | _UnsetType = UNSET,
        updated_at: dt.datetime,
    ) -> Event:
        owner_id = self._get_owner_id(event_id)
        if owner_id is None:
            raise NotFoundError("Event not found.")

        ua_str = updated_at.astimezone(dt.UTC).isoformat().replace("+00:00", "Z")
        set_clauses = ["updatedAt = :ua"]
        attr_names: dict[str, str] = {}
        attr_values: dict[str, Any] = {":ua": ua_str}

        if not isinstance(name, _UnsetType):
            attr_names["#name"] = "name"
            attr_values[":name"] = name
            set_clauses.append("#name = :name")
        if not isinstance(date, _UnsetType):
            attr_names["#date"] = "date"
            attr_values[":date"] = date.isoformat() if date is not None else None
            set_clauses.append("#date = :date")

        update_expr = "SET " + ", ".join(set_clauses)
        serialized_values = _serialize_item(attr_values)

        common_update: dict[str, Any] = {
            "TableName": self._table_name,
            "ConditionExpression": "attribute_exists(PK)",
            "UpdateExpression": update_expr,
            "ExpressionAttributeValues": serialized_values,
        }
        if attr_names:
            common_update["ExpressionAttributeNames"] = attr_names

        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            **common_update,
                            "Key": _serialize_item({"PK": _event_pk(event_id), "SK": _INPUTS_SK}),
                        }
                    },
                    {
                        "Update": {
                            **common_update,
                            "Key": _serialize_item(
                                {"PK": _user_pk(owner_id), "SK": _event_sk(event_id)}
                            ),
                        }
                    },
                ]
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                raise NotFoundError("Event not found.") from exc
            raise

        stored = self.get(event_id)
        if stored is None:
            raise NotFoundError("Event not found.")
        return stored.event

    def set_blueprint(
        self,
        event_id: str,
        blueprint: Blueprint | None,
        *,
        updated_at: dt.datetime,
    ) -> Event:
        owner_id = self._get_owner_id(event_id)
        if owner_id is None:
            raise NotFoundError("Event not found.")

        ua_str = updated_at.astimezone(dt.UTC).isoformat().replace("+00:00", "Z")
        bp_val = blueprint.model_dump(mode="json", by_alias=True) if blueprint is not None else None

        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": _serialize_item({"PK": _event_pk(event_id), "SK": _INPUTS_SK}),
                            "ConditionExpression": "attribute_exists(PK)",
                            "UpdateExpression": "SET blueprint = :bp, updatedAt = :ua",
                            "ExpressionAttributeValues": _serialize_item(
                                {":bp": bp_val, ":ua": ua_str}
                            ),
                        }
                    },
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": _serialize_item(
                                {"PK": _user_pk(owner_id), "SK": _event_sk(event_id)}
                            ),
                            "ConditionExpression": "attribute_exists(PK)",
                            "UpdateExpression": "SET updatedAt = :ua",
                            "ExpressionAttributeValues": _serialize_item({":ua": ua_str}),
                        }
                    },
                ]
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                raise NotFoundError("Event not found.") from exc
            raise

        stored = self.get(event_id)
        if stored is None:
            raise NotFoundError("Event not found.")
        return stored.event

    def delete(self, event_id: str) -> bool:
        owner_id = self._get_owner_id(event_id)
        if owner_id is None:
            return False

        try:
            self._client.transact_write_items(
                TransactItems=[
                    {
                        "Delete": {
                            "TableName": self._table_name,
                            "Key": _serialize_item({"PK": _event_pk(event_id), "SK": _INPUTS_SK}),
                            "ConditionExpression": "attribute_exists(PK)",
                        }
                    },
                    {
                        "Delete": {
                            "TableName": self._table_name,
                            "Key": _serialize_item(
                                {"PK": _user_pk(owner_id), "SK": _event_sk(event_id)}
                            ),
                            "ConditionExpression": "attribute_exists(PK)",
                        }
                    },
                    {
                        "Delete": {
                            "TableName": self._table_name,
                            "Key": _serialize_item(
                                {"PK": _event_pk(event_id), "SK": _PLAN_LATEST_SK}
                            ),
                        }
                    },
                    {
                        "Delete": {
                            "TableName": self._table_name,
                            "Key": _serialize_item(
                                {"PK": _event_pk(event_id), "SK": _PLAN_PUBLISHED_SK}
                            ),
                        }
                    },
                ]
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                return False
            raise

        delete_requests: list[dict[str, Any]] = []
        for prefix in (_GUEST_SK_PREFIX, _CLUSTER_SK_PREFIX, _INVITE_SK_PREFIX, _DISPUTE_SK_PREFIX):
            for item in self._query_prefix(event_id, prefix):
                delete_requests.append(
                    {
                        "DeleteRequest": {
                            "Key": _serialize_item({"PK": item["PK"], "SK": item["SK"]})
                        }
                    }
                )
        if delete_requests:
            self._batch_write_all(delete_requests)
        return True

    def _require_owner_id(self, event_id: str) -> str:
        owner_id = self._get_owner_id(event_id)
        if owner_id is None:
            raise NotFoundError("Event not found.")
        return owner_id

    def _query_prefix(self, event_id: str, sk_prefix: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        kwargs: dict[str, Any] = {
            "TableName": self._table_name,
            "ConsistentRead": True,
            "KeyConditionExpression": "PK = :pk AND begins_with(SK, :sk_prefix)",
            "ExpressionAttributeValues": _serialize_item(
                {":pk": _event_pk(event_id), ":sk_prefix": sk_prefix}
            ),
        }
        while True:
            resp = self._client.query(**kwargs)
            for raw in resp.get("Items", []):
                items.append(_deserialize_item(raw))
            last_key = resp.get("LastEvaluatedKey")
            if not last_key:
                break
            kwargs["ExclusiveStartKey"] = last_key
        return items

    def _batch_write_all(self, requests: list[dict[str, Any]]) -> None:
        for start in range(0, len(requests), _BATCH_WRITE_CHUNK):
            pending: list[dict[str, Any]] = requests[start : start + _BATCH_WRITE_CHUNK]
            for attempt in range(_MAX_BATCH_RETRIES):
                resp = self._client.batch_write_item(RequestItems={self._table_name: pending})
                unprocessed = resp.get("UnprocessedItems", {}).get(self._table_name, [])
                if not unprocessed:
                    break
                if attempt == _MAX_BATCH_RETRIES - 1:
                    raise RuntimeError(
                        f"batch_write_item left {len(unprocessed)} unprocessed items "
                        f"after {_MAX_BATCH_RETRIES} attempts."
                    )
                pending = unprocessed
                time.sleep(0.01 * (2**attempt))

    def _build_set_and_condition(
        self,
        patch: dict[str, Any],
        expect: dict[str, Any] | None = None,
    ) -> tuple[str, str, dict[str, str], dict[str, dict[str, Any]]]:
        names: dict[str, str] = {}
        values: dict[str, Any] = {}
        set_parts: list[str] = []
        for idx, (key, val) in enumerate(patch.items()):
            nk = f"#u{idx}"
            vk = f":u{idx}"
            names[nk] = key
            values[vk] = val
            set_parts.append(f"{nk} = {vk}")

        cond_parts = ["attribute_exists(PK)"]
        if expect:
            for idx, (key, expected_val) in enumerate(expect.items()):
                nk = f"#e{idx}"
                vk = f":e{idx}"
                names[nk] = key
                values[vk] = expected_val
                if expected_val is None:
                    cond_parts.append(f"(attribute_not_exists({nk}) OR {nk} = {vk})")
                else:
                    cond_parts.append(f"{nk} = {vk}")

        return (
            "SET " + ", ".join(set_parts),
            " AND ".join(cond_parts),
            names,
            _serialize_item(values),
        )

    def _get_raw_cluster(self, event_id: str, cluster_id: str) -> dict[str, Any] | None:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _cluster_sk(cluster_id)}),
            ConsistentRead=True,
        )
        raw = resp.get("Item")
        if raw is None:
            return None
        return _deserialize_item(raw)

    # --- guests ---

    def put_guests(self, event_id: str, guests: list[Guest]) -> None:
        self._require_owner_id(event_id)
        if not guests:
            return
        deduped: dict[str, Guest] = {}
        for guest in guests:
            deduped[guest.id] = guest

        existing_ids = {item["id"] for item in self._query_prefix(event_id, _GUEST_SK_PREFIX)}
        projected = len(existing_ids | deduped.keys())
        if projected > MAX_GUESTS_PER_EVENT:
            raise LimitExceededError(
                limit="guests_per_event",
                max_value=MAX_GUESTS_PER_EVENT,
                actual=projected,
                message=f"Event cannot have more than {MAX_GUESTS_PER_EVENT} guests.",
            )

        requests: list[dict[str, Any]] = []
        pk = _event_pk(event_id)
        for guest in deduped.values():
            payload = guest.model_dump(mode="json", by_alias=True)
            item = {"PK": pk, "SK": _guest_sk(guest.id), **payload}
            requests.append({"PutRequest": {"Item": _serialize_item(item)}})
        self._batch_write_all(requests)

    def get_guest(self, event_id: str, guest_id: str) -> Guest | None:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _guest_sk(guest_id)}),
            ConsistentRead=True,
        )
        raw = resp.get("Item")
        if raw is None:
            return None
        data = _strip_meta(_deserialize_item(raw))
        return Guest.model_validate(data)

    def list_guests(self, event_id: str) -> list[Guest]:
        guests = [
            Guest.model_validate(_strip_meta(item))
            for item in self._query_prefix(event_id, _GUEST_SK_PREFIX)
        ]
        guests.sort(key=lambda g: g.id)
        return guests

    def update_guest(
        self,
        event_id: str,
        guest_id: str,
        patch: dict[str, Any],
        *,
        expect: dict[str, Any] | None = None,
    ) -> Guest:
        norm_patch = normalize_model_fields(Guest, patch, forbidden_keys=frozenset({"id"}))
        if "updatedAt" not in norm_patch:
            norm_patch["updatedAt"] = _format_utc_iso(utc_now_precise())
        norm_expect = normalize_model_fields(Guest, expect) if expect else None

        existing = self.get_guest(event_id, guest_id)
        if existing is None:
            raise NotFoundError("Guest not found.")
        merged = {**existing.model_dump(mode="json", by_alias=True), **norm_patch}
        Guest.model_validate(merged)

        update_expr, cond_expr, names, values = self._build_set_and_condition(
            norm_patch,
            norm_expect,
        )
        try:
            resp = self._client.update_item(
                TableName=self._table_name,
                Key=_serialize_item({"PK": _event_pk(event_id), "SK": _guest_sk(guest_id)}),
                UpdateExpression=update_expr,
                ConditionExpression=cond_expr,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                if self.get_guest(event_id, guest_id) is None:
                    raise NotFoundError("Guest not found.") from exc
                raise ConditionFailed(
                    "Guest update condition failed.",
                    reason="expect_mismatch",
                ) from exc
            raise

        data = _strip_meta(_deserialize_item(resp["Attributes"]))
        return Guest.model_validate(data)

    def delete_guest(self, event_id: str, guest_id: str) -> None:
        self._client.delete_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _guest_sk(guest_id)}),
        )

    # --- clusters ---

    def get_cluster(self, event_id: str, cluster_id: str) -> Cluster | None:
        raw = self._get_raw_cluster(event_id, cluster_id)
        if raw is None:
            return None
        return Cluster.model_validate(_strip_meta(raw, _CLUSTER_MEMBER_COUNT_ATTR))

    def list_clusters(self, event_id: str) -> list[Cluster]:
        clusters = [
            Cluster.model_validate(_strip_meta(item, _CLUSTER_MEMBER_COUNT_ATTR))
            for item in self._query_prefix(event_id, _CLUSTER_SK_PREFIX)
        ]
        clusters.sort(key=lambda c: c.id)
        return clusters

    def create_cluster(
        self,
        event_id: str,
        cluster: Cluster,
        owner_id: str,
        add_guest_ids: list[str],
    ) -> Cluster:
        stored = self.get(event_id)
        if stored is None:
            raise NotFoundError("Event not found.")
        cap = stored.event.settings.max_cluster_size

        existing_clusters = self._query_prefix(event_id, _CLUSTER_SK_PREFIX)
        if len(existing_clusters) >= MAX_CLUSTERS_PER_EVENT:
            raise LimitExceededError(
                limit="clusters_per_event",
                max_value=MAX_CLUSTERS_PER_EVENT,
                actual=len(existing_clusters) + 1,
                message=f"Event cannot have more than {MAX_CLUSTERS_PER_EVENT} clusters.",
            )

        member_ids = [owner_id]
        for gid in add_guest_ids:
            if gid not in member_ids:
                member_ids.append(gid)

        if len(member_ids) > cap:
            raise ConditionFailed(
                f"Cluster size {len(member_ids)} exceeds maxClusterSize {cap}.",
                reason="cluster_full",
            )
        if len(member_ids) + 1 > 100:
            raise ConditionFailed(
                "Cluster transaction exceeds DynamoDB 100-item transaction limit.",
                reason="cluster_full",
            )

        stored_cluster = cluster.model_copy(update={"owner_id": owner_id})
        cluster_item = {
            "PK": _event_pk(event_id),
            "SK": _cluster_sk(stored_cluster.id),
            _CLUSTER_MEMBER_COUNT_ATTR: len(member_ids),
            **stored_cluster.model_dump(mode="json", by_alias=True),
        }

        now = utc_now_precise()
        tx_items: list[dict[str, Any]] = [
            {
                "Put": {
                    "TableName": self._table_name,
                    "Item": _serialize_item(cluster_item),
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            }
        ]
        for offset, gid in enumerate(member_ids):
            joined_iso = _format_utc_iso(now + dt.timedelta(microseconds=offset))
            tx_items.append(
                {
                    "Update": {
                        "TableName": self._table_name,
                        "Key": _serialize_item({"PK": _event_pk(event_id), "SK": _guest_sk(gid)}),
                        "ConditionExpression": (
                            "attribute_exists(PK) AND "
                            "(attribute_not_exists(clusterId) OR clusterId = :null)"
                        ),
                        "UpdateExpression": (
                            "SET clusterId = :cid, clusterJoinedAt = :ja, updatedAt = :ja"
                        ),
                        "ExpressionAttributeValues": _serialize_item(
                            {":null": None, ":cid": stored_cluster.id, ":ja": joined_iso}
                        ),
                    }
                }
            )

        try:
            self._client.transact_write_items(TransactItems=tx_items)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                if self.get_cluster(event_id, stored_cluster.id) is not None:
                    raise ConditionFailed(
                        f"Cluster {stored_cluster.id!r} already exists.",
                        reason="cluster_exists",
                    ) from exc
                for gid in member_ids:
                    g = self.get_guest(event_id, gid)
                    if g is None:
                        raise NotFoundError(f"Guest {gid!r} not found.") from exc
                    if g.cluster_id is not None:
                        raise ConditionFailed(
                            f"Guest {gid!r} is already in cluster {g.cluster_id!r}.",
                            reason="already_in_cluster",
                        ) from exc
                raise ConditionFailed(
                    "Cluster creation transaction failed.",
                    reason="concurrency_conflict",
                ) from exc
            raise

        return stored_cluster

    def update_cluster(
        self,
        event_id: str,
        cluster_id: str,
        patch: dict[str, Any],
        *,
        expected_version: int,
    ) -> Cluster:
        existing_raw = self._get_raw_cluster(event_id, cluster_id)
        if existing_raw is None:
            raise NotFoundError("Cluster not found.")
        existing = Cluster.model_validate(
            _strip_meta(dict(existing_raw), _CLUSTER_MEMBER_COUNT_ATTR)
        )

        norm_patch = normalize_model_fields(
            Cluster,
            patch,
            forbidden_keys=frozenset({"id", "version", "createdAt"}),
        )
        merged = {
            **existing.model_dump(mode="json", by_alias=True),
            **norm_patch,
            "version": expected_version + 1,
        }
        Cluster.model_validate(merged)

        update_payload = {**norm_patch, "version": expected_version + 1}
        update_expr, cond_expr, names, values = self._build_set_and_condition(
            update_payload,
            {"version": expected_version},
        )
        try:
            resp = self._client.update_item(
                TableName=self._table_name,
                Key=_serialize_item({"PK": _event_pk(event_id), "SK": _cluster_sk(cluster_id)}),
                UpdateExpression=update_expr,
                ConditionExpression=cond_expr,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                if self.get_cluster(event_id, cluster_id) is None:
                    raise NotFoundError("Cluster not found.") from exc
                raise ConditionFailed(
                    f"Cluster version mismatch (expected {expected_version}).",
                    reason="version_mismatch",
                ) from exc
            raise

        return Cluster.model_validate(
            _strip_meta(_deserialize_item(resp["Attributes"]), _CLUSTER_MEMBER_COUNT_ATTR)
        )

    def _old_cluster_tx_item(
        self,
        event_id: str,
        old_cluster_raw: dict[str, Any],
        leaving_guest_id: str,
        all_guests: list[Guest],
    ) -> dict[str, Any]:
        old_cid = old_cluster_raw["id"]
        old_ver = int(old_cluster_raw["version"])
        old_key = _serialize_item({"PK": _event_pk(event_id), "SK": _cluster_sk(old_cid)})
        remaining = [
            g for g in all_guests if g.cluster_id == old_cid and g.id != leaving_guest_id
        ]
        if not remaining:
            return {
                "Delete": {
                    "TableName": self._table_name,
                    "Key": old_key,
                    "ConditionExpression": (
                        "attribute_exists(PK) AND #ver = :old_ver AND #mc = :one"
                    ),
                    "ExpressionAttributeNames": {
                        "#ver": "version",
                        "#mc": _CLUSTER_MEMBER_COUNT_ATTR,
                    },
                    "ExpressionAttributeValues": _serialize_item({":old_ver": old_ver, ":one": 1}),
                }
            }

        if old_cluster_raw["ownerId"] == leaving_guest_id:
            remaining.sort(key=lambda g: (g.cluster_joined_at or g.created_at, g.id))
            return {
                "Update": {
                    "TableName": self._table_name,
                    "Key": old_key,
                    "ConditionExpression": (
                        "attribute_exists(PK) AND #ver = :old_ver AND #mc > :one"
                    ),
                    "UpdateExpression": (
                        "SET ownerId = :new_owner, #ver = :new_ver, #mc = #mc - :one"
                    ),
                    "ExpressionAttributeNames": {
                        "#ver": "version",
                        "#mc": _CLUSTER_MEMBER_COUNT_ATTR,
                    },
                    "ExpressionAttributeValues": _serialize_item(
                        {
                            ":old_ver": old_ver,
                            ":new_ver": old_ver + 1,
                            ":one": 1,
                            ":new_owner": remaining[0].id,
                        }
                    ),
                }
            }

        return {
            "Update": {
                "TableName": self._table_name,
                "Key": old_key,
                "ConditionExpression": (
                    "attribute_exists(PK) AND #ver = :old_ver AND #mc > :one"
                ),
                "UpdateExpression": "SET #ver = :new_ver, #mc = #mc - :one",
                "ExpressionAttributeNames": {
                    "#ver": "version",
                    "#mc": _CLUSTER_MEMBER_COUNT_ATTR,
                },
                "ExpressionAttributeValues": _serialize_item(
                    {":old_ver": old_ver, ":new_ver": old_ver + 1, ":one": 1}
                ),
            }
        }

    def join_cluster(self, event_id: str, guest_id: str, cluster_id: str) -> Cluster:
        for attempt in range(_MAX_TX_RETRIES):
            stored = self.get(event_id)
            if stored is None:
                raise NotFoundError("Event not found.")
            cap = stored.event.settings.max_cluster_size

            guest = self.get_guest(event_id, guest_id)
            if guest is None:
                raise NotFoundError("Guest not found.")
            target_raw = self._get_raw_cluster(event_id, cluster_id)
            if target_raw is None:
                raise NotFoundError("Cluster not found.")

            target_cluster = Cluster.model_validate(
                _strip_meta(dict(target_raw), _CLUSTER_MEMBER_COUNT_ATTR)
            )
            if guest.cluster_id == cluster_id:
                return target_cluster
            if target_cluster.closed:
                raise ConditionFailed("Cluster is closed.", reason="cluster_closed")
            target_mc = int(target_raw.get(_CLUSTER_MEMBER_COUNT_ATTR, 0))
            if target_mc >= cap:
                raise ConditionFailed("Cluster is full.", reason="cluster_full")

            now_iso = _format_utc_iso(utc_now_precise())
            tx_items: list[dict[str, Any]] = [
                {
                    "Update": {
                        "TableName": self._table_name,
                        "Key": _serialize_item(
                            {"PK": _event_pk(event_id), "SK": _cluster_sk(cluster_id)}
                        ),
                        "ConditionExpression": (
                            "attribute_exists(PK) AND #ver = :t_ver "
                            "AND #closed = :false AND #mc < :cap"
                        ),
                        "UpdateExpression": "SET #ver = :t_new_ver, #mc = #mc + :one",
                        "ExpressionAttributeNames": {
                            "#ver": "version",
                            "#closed": "closed",
                            "#mc": _CLUSTER_MEMBER_COUNT_ATTR,
                        },
                        "ExpressionAttributeValues": _serialize_item(
                            {
                                ":t_ver": target_cluster.version,
                                ":t_new_ver": target_cluster.version + 1,
                                ":false": False,
                                ":cap": cap,
                                ":one": 1,
                            }
                        ),
                    }
                }
            ]

            if guest.cluster_id is None:
                tx_items.append(
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": _serialize_item(
                                {"PK": _event_pk(event_id), "SK": _guest_sk(guest_id)}
                            ),
                            "ConditionExpression": (
                                "attribute_exists(PK) AND "
                                "(attribute_not_exists(clusterId) OR clusterId = :null)"
                            ),
                            "UpdateExpression": (
                                "SET clusterId = :cid, clusterJoinedAt = :ja, updatedAt = :ja"
                            ),
                            "ExpressionAttributeValues": _serialize_item(
                                {":null": None, ":cid": cluster_id, ":ja": now_iso}
                            ),
                        }
                    }
                )
            else:
                old_raw = self._get_raw_cluster(event_id, guest.cluster_id)
                tx_items.append(
                    {
                        "Update": {
                            "TableName": self._table_name,
                            "Key": _serialize_item(
                                {"PK": _event_pk(event_id), "SK": _guest_sk(guest_id)}
                            ),
                            "ConditionExpression": "attribute_exists(PK) AND clusterId = :old_cid",
                            "UpdateExpression": (
                                "SET clusterId = :cid, clusterJoinedAt = :ja, updatedAt = :ja"
                            ),
                            "ExpressionAttributeValues": _serialize_item(
                                {":old_cid": guest.cluster_id, ":cid": cluster_id, ":ja": now_iso}
                            ),
                        }
                    }
                )
                if old_raw is not None:
                    all_guests = self.list_guests(event_id)
                    tx_items.append(
                        self._old_cluster_tx_item(event_id, old_raw, guest_id, all_guests)
                    )

            try:
                self._client.transact_write_items(TransactItems=tx_items)
                return target_cluster.model_copy(update={"version": target_cluster.version + 1})
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                    raise
                if attempt == _MAX_TX_RETRIES - 1:
                    raise ConditionFailed(
                        "Failed to join cluster due to concurrent updates.",
                        reason="concurrency_conflict",
                    ) from exc
                time.sleep(0.005 * (attempt + 1))

        raise ConditionFailed(
            "Failed to join cluster due to concurrent updates.",
            reason="concurrency_conflict",
        )

    def leave_cluster(self, event_id: str, guest_id: str) -> None:
        for attempt in range(_MAX_TX_RETRIES):
            guest = self.get_guest(event_id, guest_id)
            if guest is None:
                raise NotFoundError("Guest not found.")
            if guest.cluster_id is None:
                return

            old_cid = guest.cluster_id
            old_raw = self._get_raw_cluster(event_id, old_cid)
            now_iso = _format_utc_iso(utc_now_precise())

            tx_items: list[dict[str, Any]] = [
                {
                    "Update": {
                        "TableName": self._table_name,
                        "Key": _serialize_item(
                            {"PK": _event_pk(event_id), "SK": _guest_sk(guest_id)}
                        ),
                        "ConditionExpression": "attribute_exists(PK) AND clusterId = :old_cid",
                        "UpdateExpression": (
                            "SET clusterId = :null, clusterJoinedAt = :null, updatedAt = :ua"
                        ),
                        "ExpressionAttributeValues": _serialize_item(
                            {":old_cid": old_cid, ":null": None, ":ua": now_iso}
                        ),
                    }
                }
            ]
            if old_raw is not None:
                all_guests = self.list_guests(event_id)
                tx_items.append(
                    self._old_cluster_tx_item(event_id, old_raw, guest_id, all_guests)
                )

            try:
                self._client.transact_write_items(TransactItems=tx_items)
                return
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") != "TransactionCanceledException":
                    raise
                if attempt == _MAX_TX_RETRIES - 1:
                    raise ConditionFailed(
                        "Failed to leave cluster due to concurrent updates.",
                        reason="concurrency_conflict",
                    ) from exc
                time.sleep(0.005 * (attempt + 1))

    def delete_cluster(self, event_id: str, cluster_id: str) -> None:
        self._client.delete_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _cluster_sk(cluster_id)}),
        )

    # --- invites ---

    def put_invite(self, event_id: str, invite: Invite) -> None:
        self._require_owner_id(event_id)
        item = {
            "PK": _event_pk(event_id),
            "SK": _invite_sk(invite.id),
            **invite.model_dump(mode="json", by_alias=True),
        }
        self._client.put_item(TableName=self._table_name, Item=_serialize_item(item))

    def get_invite(self, event_id: str, invite_id: str) -> Invite | None:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _invite_sk(invite_id)}),
            ConsistentRead=True,
        )
        raw = resp.get("Item")
        if raw is None:
            return None
        return Invite.model_validate(_strip_meta(_deserialize_item(raw)))

    def list_invites(
        self,
        event_id: str,
        *,
        guest_id: str | None = None,
        cluster_id: str | None = None,
        status: str | None = None,
    ) -> list[Invite]:
        invites: list[Invite] = []
        for item in self._query_prefix(event_id, _INVITE_SK_PREFIX):
            inv = Invite.model_validate(_strip_meta(item))
            if guest_id is not None and guest_id not in (inv.inviter_id, inv.invitee_id):
                continue
            if cluster_id is not None and inv.cluster_id != cluster_id:
                continue
            if status is not None and inv.status != status:
                continue
            invites.append(inv)
        invites.sort(key=lambda x: x.id)
        return invites

    def update_invite(
        self,
        event_id: str,
        invite_id: str,
        patch: dict[str, Any],
    ) -> Invite:
        existing = self.get_invite(event_id, invite_id)
        if existing is None:
            raise NotFoundError("Invite not found.")
        norm_patch = normalize_model_fields(
            Invite,
            patch,
            forbidden_keys=frozenset({"id", "clusterId", "inviterId", "inviteeId", "createdAt"}),
        )
        merged = {**existing.model_dump(mode="json", by_alias=True), **norm_patch}
        Invite.model_validate(merged)

        update_expr, cond_expr, names, values = self._build_set_and_condition(norm_patch)
        try:
            resp = self._client.update_item(
                TableName=self._table_name,
                Key=_serialize_item({"PK": _event_pk(event_id), "SK": _invite_sk(invite_id)}),
                UpdateExpression=update_expr,
                ConditionExpression=cond_expr,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise NotFoundError("Invite not found.") from exc
            raise
        return Invite.model_validate(_strip_meta(_deserialize_item(resp["Attributes"])))

    # --- disputes ---

    def put_dispute(self, event_id: str, dispute: Dispute) -> None:
        self._require_owner_id(event_id)
        item = {
            "PK": _event_pk(event_id),
            "SK": _dispute_sk(dispute.id),
            **dispute.model_dump(mode="json", by_alias=True),
        }
        self._client.put_item(TableName=self._table_name, Item=_serialize_item(item))

    def list_disputes(
        self,
        event_id: str,
        status: str | None = None,
    ) -> list[Dispute]:
        disputes: list[Dispute] = []
        for item in self._query_prefix(event_id, _DISPUTE_SK_PREFIX):
            dispute = Dispute.model_validate(_strip_meta(item))
            if status is not None and dispute.status != status:
                continue
            disputes.append(dispute)
        disputes.sort(key=lambda x: x.id)
        return disputes

    def update_dispute(
        self,
        event_id: str,
        dispute_id: str,
        patch: dict[str, Any],
    ) -> Dispute:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _dispute_sk(dispute_id)}),
            ConsistentRead=True,
        )
        raw = resp.get("Item")
        if raw is None:
            raise NotFoundError("Dispute not found.")
        existing = Dispute.model_validate(_strip_meta(_deserialize_item(raw)))

        norm_patch = normalize_model_fields(
            Dispute,
            patch,
            forbidden_keys=frozenset({"id", "guestId", "createdAt"}),
        )
        merged = {**existing.model_dump(mode="json", by_alias=True), **norm_patch}
        Dispute.model_validate(merged)

        update_expr, cond_expr, names, values = self._build_set_and_condition(norm_patch)
        try:
            updated_resp = self._client.update_item(
                TableName=self._table_name,
                Key=_serialize_item({"PK": _event_pk(event_id), "SK": _dispute_sk(dispute_id)}),
                UpdateExpression=update_expr,
                ConditionExpression=cond_expr,
                ExpressionAttributeNames=names,
                ExpressionAttributeValues=values,
                ReturnValues="ALL_NEW",
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
                raise NotFoundError("Dispute not found.") from exc
            raise
        return Dispute.model_validate(_strip_meta(_deserialize_item(updated_resp["Attributes"])))

    def _save_plan_at_sk(self, event_id: str, sk: str, plan: Plan) -> Plan:
        owner_id = self._get_owner_id(event_id)
        if owner_id is None:
            raise NotFoundError("Event not found.")
        payload = plan.model_dump(mode="json", by_alias=True)
        item: dict[str, Any] = {
            "PK": _event_pk(event_id),
            "SK": sk,
            "ownerId": owner_id,
            **payload,
        }
        item_bytes = estimate_dynamodb_item_bytes(item)
        if item_bytes > DYNAMODB_MAX_ITEM_BYTES:
            raise LimitExceededError(
                limit="plan_item_bytes",
                max_value=DYNAMODB_MAX_ITEM_BYTES,
                actual=item_bytes,
                message="Plan data exceeds the maximum item size.",
            )
        self._client.put_item(
            TableName=self._table_name,
            Item=_serialize_item(item),
        )
        return plan

    def _get_plan_at_sk(self, event_id: str, sk: str) -> Plan | None:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": sk}),
            ConsistentRead=True,
        )
        raw_item = resp.get("Item")
        if raw_item is None:
            return None
        data = _strip_meta(_deserialize_item(raw_item), "ownerId")
        return Plan.model_validate(data)

    def save_plan(self, event_id: str, plan: Plan) -> Plan:
        return self._save_plan_at_sk(event_id, _PLAN_LATEST_SK, plan)

    def get_latest_plan(self, event_id: str) -> Plan | None:
        return self._get_plan_at_sk(event_id, _PLAN_LATEST_SK)

    def save_published_plan(self, event_id: str, plan: Plan) -> Plan:
        return self._save_plan_at_sk(event_id, _PLAN_PUBLISHED_SK, plan)

    def get_published_plan(self, event_id: str) -> Plan | None:
        return self._get_plan_at_sk(event_id, _PLAN_PUBLISHED_SK)
