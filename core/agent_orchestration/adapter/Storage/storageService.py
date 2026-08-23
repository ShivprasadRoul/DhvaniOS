"""Storage service wrapper for provider-agnostic object storage."""

from typing import Any, BinaryIO, Optional, Union

from core.agent_orchestration.adapter.Storage.storageProvider import StorageProvider
from core.agent_orchestration.adapter.schema.storage_adapter_schema import StorageAdapterSchema


class StorageService:
    """Provider-agnostic entry point for object storage operations."""

    def __init__(self, config: StorageAdapterSchema, provider: StorageProvider):
        self.config = config
        self.provider = provider

    async def upload(
        self,
        key: str,
        data: Union[bytes, BinaryIO],
        bucket: Optional[str] = None,
        content_type: Optional[str] = None,
        metadata: Optional[dict[str, str]] = None,
    ) -> str:
        """Upload an object to the configured bucket."""
        return await self.provider.upload(
            bucket=bucket or self.config.bucket,
            key=key,
            data=data,
            content_type=content_type,
            metadata=metadata,
        )

    async def download(
        self,
        key: str,
        bucket: Optional[str] = None,
    ) -> bytes:
        """Download an object from the configured bucket."""
        return await self.provider.download(
            bucket=bucket or self.config.bucket,
            key=key,
        )

    async def delete(
        self,
        key: str,
        bucket: Optional[str] = None,
    ) -> bool:
        """Delete an object from the configured bucket."""
        return await self.provider.delete(
            bucket=bucket or self.config.bucket,
            key=key,
        )

    async def presigned_url(
        self,
        key: str,
        bucket: Optional[str] = None,
        expires_in: int = 3600,
    ) -> str:
        """Generate a presigned URL for an object."""
        return await self.provider.presigned_url(
            bucket=bucket or self.config.bucket,
            key=key,
            expires_in=expires_in,
        )

    async def list_objects(
        self,
        prefix: Optional[str] = None,
        bucket: Optional[str] = None,
        max_keys: int = 1000,
    ) -> list[str]:
        """List objects in the configured bucket."""
        return await self.provider.list_objects(
            bucket=bucket or self.config.bucket,
            prefix=prefix,
            max_keys=max_keys,
        )

    async def close(self):
        """Close any resources used by the provider."""
        await self.provider.close()
