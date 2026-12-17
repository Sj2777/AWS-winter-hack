"""Blueprint upload, attach, signed GET, and delete endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.events import EventIdPath, EventRepoDep
from app.auth import CurrentUser
from app.domain.models import (
    Blueprint,
    BlueprintUploadRequest,
    BlueprintUploadResponse,
    BlueprintUrlResponse,
    Event,
)
from app.domain.services import blueprint as blueprint_service
from app.storage.base import BlueprintStorage

router = APIRouter(prefix="/events/{event_id}/blueprint", tags=["blueprint"])


def get_blueprint_storage(request: Request) -> BlueprintStorage:
    """Resolve the configured BlueprintStorage from application state."""
    return request.app.state.blueprint_storage


BlueprintStorageDep = Annotated[BlueprintStorage, Depends(get_blueprint_storage)]


@router.post("/upload", response_model=BlueprintUploadResponse)
def create_blueprint_upload(
    event_id: EventIdPath,
    body: BlueprintUploadRequest,
    user_id: CurrentUser,
    repo: EventRepoDep,
    storage: BlueprintStorageDep,
) -> BlueprintUploadResponse:
    """Return a presigned POST for uploading a blueprint image."""
    return blueprint_service.create_blueprint_upload(repo, storage, user_id, event_id, body)


@router.put("", response_model=Event)
def attach_blueprint(
    event_id: EventIdPath,
    body: Blueprint,
    user_id: CurrentUser,
    repo: EventRepoDep,
    storage: BlueprintStorageDep,
) -> Event:
    """Attach an uploaded blueprint object to the event."""
    return blueprint_service.attach_blueprint(repo, storage, user_id, event_id, body)


@router.get("", response_model=BlueprintUrlResponse)
def get_blueprint_url(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    storage: BlueprintStorageDep,
) -> BlueprintUrlResponse:
    """Return a short-lived signed GET URL for the event's blueprint."""
    return blueprint_service.get_blueprint_url(repo, storage, user_id, event_id)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def delete_blueprint(
    event_id: EventIdPath,
    user_id: CurrentUser,
    repo: EventRepoDep,
    storage: BlueprintStorageDep,
) -> Response:
    """Detach and delete the event's blueprint."""
    blueprint_service.delete_blueprint(repo, storage, user_id, event_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
