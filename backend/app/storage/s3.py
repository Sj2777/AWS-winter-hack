"""Amazon S3 BlueprintStorage implementation using SigV4 regional endpoints."""

from __future__ import annotations

import os
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.storage.base import BlueprintObjectHead, PresignedPost


def _parse_total_size(content_range: str | None, fallback_len: int) -> int:
    if content_range and "/" in content_range:
        total_part = content_range.rsplit("/", 1)[-1]
        if total_part.isdigit():
            return int(total_part)
    return fallback_len


class S3BlueprintStorage:
    """S3-backed BlueprintStorage configured for regional SigV4 presigned URLs."""

    def __init__(
        self,
        bucket_name: str,
        *,
        region_name: str | None = None,
        client: Any | None = None,
    ) -> None:
        self._bucket = bucket_name
        if client is not None:
            self._client = client
        else:
            region = (
                region_name
                or os.environ.get("AWS_REGION")
                or os.environ.get("AWS_DEFAULT_REGION")
                or "ap-south-1"
            )
            self._client = boto3.client(
                "s3",
                region_name=region,
                endpoint_url=f"https://s3.{region}.amazonaws.com",
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "virtual"},
                ),
            )

    def create_presigned_post(
        self,
        key: str,
        content_type: str,
        max_bytes: int,
        expires_in: int = 300,
    ) -> PresignedPost:
        resp = self._client.generate_presigned_post(
            Bucket=self._bucket,
            Key=key,
            Fields={"Content-Type": content_type},
            Conditions=[
                {"Content-Type": content_type},
                ["content-length-range", 1, max_bytes],
            ],
            ExpiresIn=expires_in,
        )
        return PresignedPost(
            url=resp["url"],
            fields={str(k): str(v) for k, v in resp["fields"].items()},
            key=key,
        )

    def head_and_read_prefix(
        self,
        key: str,
        prefix_bytes: int = 16,
    ) -> BlueprintObjectHead | None:
        try:
            resp = self._client.get_object(
                Bucket=self._bucket,
                Key=key,
                Range=f"bytes=0-{prefix_bytes - 1}",
            )
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code", "")
            status_code = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if code in ("NoSuchKey", "404") or status_code == 404:
                return None
            if code == "InvalidRange" or status_code == 416:
                return BlueprintObjectHead(size_bytes=0, prefix=b"")
            raise

        body = resp["Body"].read(prefix_bytes)
        total_size = _parse_total_size(resp.get("ContentRange"), len(body))
        return BlueprintObjectHead(size_bytes=total_size, prefix=body)

    def create_signed_get(self, key: str, expires_in: int = 300) -> str:
        return self._client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self._bucket, "Key": key},
            ExpiresIn=expires_in,
        )

    def delete_object(self, key: str) -> None:
        self._client.delete_object(Bucket=self._bucket, Key=key)

    def delete_prefix(self, prefix: str) -> None:
        kwargs: dict[str, Any] = {"Bucket": self._bucket, "Prefix": prefix}
        while True:
            resp = self._client.list_objects_v2(**kwargs)
            objects = [{"Key": obj["Key"]} for obj in resp.get("Contents", [])]
            if objects:
                self._client.delete_objects(
                    Bucket=self._bucket,
                    Delete={"Objects": objects, "Quiet": True},
                )
            if not resp.get("IsTruncated"):
                break
            kwargs["ContinuationToken"] = resp["NextContinuationToken"]
