"""Domain service for blueprint upload, attachment, signed GET, and deletion."""

from __future__ import annotations

import datetime as dt
import secrets

from app.domain.models import (
    MAX_BLUEPRINT_BYTES,
    Blueprint,
    BlueprintContentType,
    BlueprintUploadRequest,
    BlueprintUploadResponse,
    BlueprintUrlResponse,
    Event,
)
from app.domain.services.events import get_event_for_user
from app.errors import NotFoundError, PayloadTooLargeError, RequestFieldValidationError
from app.repo.base import EventRepository
from app.storage.base import BlueprintStorage

_EXT_BY_TYPE: dict[BlueprintContentType, str] = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
}

PRESIGNED_EXPIRES_SEC = 300


def _matches_magic_bytes(content_type: BlueprintContentType, prefix: bytes) -> bool:
    if content_type == "image/png":
        return prefix.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/jpeg":
        return prefix.startswith(b"\xff\xd8\xff")
    if content_type == "image/webp":
        return len(prefix) >= 12 and prefix[:4] == b"RIFF" and prefix[8:12] == b"WEBP"
    return False


def create_blueprint_upload(
    repo: EventRepository,
    storage: BlueprintStorage,
    user_id: str,
    event_id: str,
    body: BlueprintUploadRequest,
) -> BlueprintUploadResponse:
    """Create a 5-minute presigned S3 POST for a blueprint image."""
    get_event_for_user(repo, user_id, event_id)
    if body.size_bytes > MAX_BLUEPRINT_BYTES:
        raise PayloadTooLargeError("The blueprint exceeds 5 MB.")

    ext = _EXT_BY_TYPE[body.content_type]
    key = f"blueprints/{event_id}/{secrets.token_hex(8)}.{ext}"
    post = storage.create_presigned_post(
        key=key,
        content_type=body.content_type,
        max_bytes=MAX_BLUEPRINT_BYTES,
        expires_in=PRESIGNED_EXPIRES_SEC,
    )
    return BlueprintUploadResponse(url=post.url, fields=post.fields, key=post.key)


def attach_blueprint(
    repo: EventRepository,
    storage: BlueprintStorage,
    user_id: str,
    event_id: str,
    body: Blueprint,
) -> Event:
    """Verify uploaded object under event prefix and attach it without bumping revision."""
    event = get_event_for_user(repo, user_id, event_id)

    expected_prefix = f"blueprints/{event_id}/"
    if not body.key.startswith(expected_prefix):
        raise RequestFieldValidationError(
            "key",
            "Blueprint key must belong to this event.",
        )
    suffix = body.key[len(expected_prefix) :]
    if not suffix or "/" in suffix or ".." in suffix:
        raise RequestFieldValidationError(
            "key",
            "Blueprint key must be a valid object under the event prefix.",
        )

    head = storage.head_and_read_prefix(body.key, prefix_bytes=16)
    if head is None:
        raise RequestFieldValidationError("key", "Uploaded blueprint object was not found.")

    if head.size_bytes < 1:
        raise RequestFieldValidationError("key", "Uploaded blueprint object is empty.")
    if head.size_bytes > MAX_BLUEPRINT_BYTES:
        raise PayloadTooLargeError("The blueprint exceeds 5 MB.")

    if not _matches_magic_bytes(body.content_type, head.prefix):
        raise RequestFieldValidationError(
            "contentType",
            "Uploaded file content does not match declared contentType.",
        )

    previous_key = event.blueprint.key if event.blueprint is not None else None
    updated = repo.set_blueprint(
        event_id,
        body,
        updated_at=dt.datetime.now(dt.UTC).replace(microsecond=0),
    )
    if previous_key is not None and previous_key != body.key:
        storage.delete_object(previous_key)
    return updated


def get_blueprint_url(
    repo: EventRepository,
    storage: BlueprintStorage,
    user_id: str,
    event_id: str,
) -> BlueprintUrlResponse:
    """Return a short-lived signed GET URL for the attached blueprint, or 404."""
    event = get_event_for_user(repo, user_id, event_id)
    if event.blueprint is None:
        raise NotFoundError("Blueprint not found.")
    url = storage.create_signed_get(event.blueprint.key, expires_in=PRESIGNED_EXPIRES_SEC)
    return BlueprintUrlResponse(url=url)


def delete_blueprint(
    repo: EventRepository,
    storage: BlueprintStorage,
    user_id: str,
    event_id: str,
) -> None:
    """Detach the blueprint and delete its object without bumping revision."""
    event = get_event_for_user(repo, user_id, event_id)
    if event.blueprint is not None:
        storage.delete_object(event.blueprint.key)
        repo.set_blueprint(
            event_id,
            None,
            updated_at=dt.datetime.now(dt.UTC).replace(microsecond=0),
        )
