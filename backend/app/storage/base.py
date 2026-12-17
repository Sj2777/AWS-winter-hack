"""Blueprint object storage protocol and shared types."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PresignedPost:
    """Presigned S3 POST upload parameters."""

    url: str
    fields: dict[str, str]
    key: str


@dataclass(frozen=True)
class BlueprintObjectHead:
    """Size and leading bytes of an uploaded blueprint object."""

    size_bytes: int
    prefix: bytes


class BlueprintStorage(Protocol):
    """Object storage contract for hall blueprints."""

    def create_presigned_post(
        self,
        key: str,
        content_type: str,
        max_bytes: int,
        expires_in: int = 300,
    ) -> PresignedPost:
        """Generate a presigned POST for browser direct upload."""
        ...

    def head_and_read_prefix(
        self,
        key: str,
        prefix_bytes: int = 16,
    ) -> BlueprintObjectHead | None:
        """Return object total size and leading bytes, or None if missing."""
        ...

    def create_signed_get(self, key: str, expires_in: int = 300) -> str:
        """Generate a short-lived signed GET URL for the blueprint."""
        ...

    def delete_object(self, key: str) -> None:
        """Delete a single blueprint object if it exists."""
        ...

    def delete_prefix(self, prefix: str) -> None:
        """Delete all blueprint objects under the given key prefix."""
        ...
