"""DynamoDB single-table EventRepository implementation."""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import ClientError

from app.domain.models import Blueprint, Event, EventSummary, Plan
from app.errors import LimitExceededError, NotFoundError, RevisionConflictError
from app.repo.base import UNSET, StoredEvent, _UnsetType

DYNAMODB_MAX_ITEM_BYTES = 400 * 1024
_INPUTS_SK = "INPUTS"
_PLAN_LATEST_SK = "PLAN#LATEST"

_serializer = TypeSerializer()
_deserializer = TypeDeserializer()


def _event_pk(event_id: str) -> str:
    return f"EVENT#{event_id}"


def _user_pk(user_id: str) -> str:
    return f"USER#{user_id}"


def _event_sk(event_id: str) -> str:
    return f"EVENT#{event_id}"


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
                ]
            )
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") == "TransactionCanceledException":
                return False
            raise
        return True

    def save_plan(self, event_id: str, plan: Plan) -> Plan:
        owner_id = self._get_owner_id(event_id)
        if owner_id is None:
            raise NotFoundError("Event not found.")
        payload = plan.model_dump(mode="json", by_alias=True)
        item: dict[str, Any] = {
            "PK": _event_pk(event_id),
            "SK": _PLAN_LATEST_SK,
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

    def get_latest_plan(self, event_id: str) -> Plan | None:
        resp = self._client.get_item(
            TableName=self._table_name,
            Key=_serialize_item({"PK": _event_pk(event_id), "SK": _PLAN_LATEST_SK}),
            ConsistentRead=True,
        )
        raw_item = resp.get("Item")
        if raw_item is None:
            return None
        data = _deserialize_item(raw_item)
        data.pop("PK", None)
        data.pop("SK", None)
        data.pop("ownerId", None)
        return Plan.model_validate(data)
