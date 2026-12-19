"""Private, revisioned CSV snapshots for hosted RSVP submissions."""

from __future__ import annotations

import os
from typing import Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.domain.models import Event
from app.domain.services.guest_csv import export_guests_csv
from app.errors import AppError


class S3GuestCsvStorage:
    def __init__(self, bucket: str, client: Any | None = None) -> None:
        self.bucket = bucket
        self.client = (
            client
            if client is not None
            else boto3.client(
                "s3",
                region_name=os.environ.get("AWS_REGION")
                or os.environ.get("AWS_DEFAULT_REGION")
                or "ap-south-1",
            )
        )

    @staticmethod
    def key(event_id: str) -> str:
        return f"guest-lists/{event_id}.csv"

    def save(self, event: Event) -> None:
        """Never replace a newer snapshot with an older concurrent RSVP."""
        key = self.key(event.id)
        try:
            for _ in range(5):
                try:
                    head = self.client.head_object(Bucket=self.bucket, Key=key)
                    if int(head.get("Metadata", {}).get("revision", "-1")) >= event.revision:
                        return
                    condition = {"IfMatch": head["ETag"]}
                except ClientError as exc:
                    if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") != 404:
                        raise
                    condition = {"IfNoneMatch": "*"}
                try:
                    self.client.put_object(
                        Bucket=self.bucket,
                        Key=key,
                        Body=export_guests_csv(event).encode("utf-8"),
                        ContentType="text/csv; charset=utf-8",
                        Metadata={"revision": str(event.revision)},
                        **condition,
                    )
                    return
                except ClientError as exc:
                    if exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode") in (409, 412):
                        continue
                    raise
        except (BotoCoreError, ClientError) as exc:
            raise AppError(
                "Your RSVP was recorded, but the CSV could not be updated. Please retry.",
                status_code=503,
                code="csv_sync_unavailable",
            ) from exc
        raise AppError(
            "Your RSVP was recorded, but the CSV could not be updated. Please retry.",
            status_code=503,
            code="csv_sync_unavailable",
        )

    def delete(self, event_id: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self.key(event_id))
