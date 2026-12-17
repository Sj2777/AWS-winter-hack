"""In-memory fake BlueprintStorage for local development and tests."""

from __future__ import annotations

from app.storage.base import BlueprintObjectHead, PresignedPost


class InMemoryBlueprintStorage:
    """In-memory fake storage mirroring S3 presigned POST/GET and object lifecycle."""

    def __init__(self, base_url: str = "http://localhost:8000/_fake-s3") -> None:
        self._base_url = base_url.rstrip("/")
        self._objects: dict[str, tuple[str, bytes]] = {}

    def put_object(self, key: str, data: bytes, content_type: str = "image/png") -> None:
        """Store an object directly (used in tests and local dev)."""
        self._objects[key] = (content_type, data)

    def create_presigned_post(
        self,
        key: str,
        content_type: str,
        max_bytes: int,
        expires_in: int = 300,
    ) -> PresignedPost:
        return PresignedPost(
            url=f"{self._base_url}/upload",
            fields={
                "key": key,
                "Content-Type": content_type,
                "x-amz-max-bytes": str(max_bytes),
                "x-amz-expires": str(expires_in),
            },
            key=key,
        )

    def head_and_read_prefix(
        self,
        key: str,
        prefix_bytes: int = 16,
    ) -> BlueprintObjectHead | None:
        entry = self._objects.get(key)
        if entry is None:
            return None
        _, data = entry
        return BlueprintObjectHead(size_bytes=len(data), prefix=data[:prefix_bytes])

    def create_signed_get(self, key: str, expires_in: int = 300) -> str:
        return f"{self._base_url}/objects/{key}?expires={expires_in}"

    def delete_object(self, key: str) -> None:
        self._objects.pop(key, None)

    def delete_prefix(self, prefix: str) -> None:
        keys = [k for k in self._objects if k.startswith(prefix)]
        for k in keys:
            del self._objects[k]
