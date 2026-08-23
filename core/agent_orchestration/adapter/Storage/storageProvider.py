"""Storage provider adapter for object storage operations.

This module provides an abstraction layer for object storage services,
supporting S3-compatible providers like AWS S3, MinIO, and Cloudflare R2.
"""

from pathlib import Path
from typing import Any, BinaryIO, Optional, Protocol, Union, runtime_checkable


@runtime_checkable
class StorageProvider(Protocol):
    """Protocol defining the interface for storage providers."""

    async def upload(
        self,
        bucket: str,
        key: str,
        data: Union[bytes, BinaryIO],
        content_type: Optional[str] = None,
        metadata: Optional[dict[str, str]] = None,
    ) -> str:
        """Upload an object to storage.

        Args:
            bucket: The bucket/container name.
            key: The object key/path.
            data: The data to upload (bytes or file-like object).
            content_type: Optional MIME type of the object.
            metadata: Optional metadata to attach to the object.

        Returns:
            The URL or URI of the uploaded object.
        """
        ...

    async def download(
        self,
        bucket: str,
        key: str,
    ) -> bytes:
        """Download an object from storage.

        Args:
            bucket: The bucket/container name.
            key: The object key/path.

        Returns:
            The downloaded object data as bytes.
        """
        ...

    async def delete(
        self,
        bucket: str,
        key: str,
    ) -> bool:
        """Delete an object from storage.

        Args:
            bucket: The bucket/container name.
            key: The object key/path.

        Returns:
            True if the object was deleted, False otherwise.
        """
        ...

    async def presigned_url(
        self,
        bucket: str,
        key: str,
        expires_in: int = 3600,
    ) -> str:
        """Generate a presigned URL for an object.

        Args:
            bucket: The bucket/container name.
            key: The object key/path.
            expires_in: URL expiration time in seconds (default: 1 hour).

        Returns:
            A presigned URL string.
        """
        ...

    async def list_objects(
        self,
        bucket: str,
        prefix: Optional[str] = None,
        max_keys: int = 1000,
    ) -> list[str]:
        """List objects in a bucket with optional prefix filtering.

        Args:
            bucket: The bucket/container name.
            prefix: Optional prefix to filter objects by.
            max_keys: Maximum number of objects to return.

        Returns:
            A list of object keys.
        """
        ...

    async def close(self):
        """Close any resources used by the provider."""
        ...
