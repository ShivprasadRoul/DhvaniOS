"""Vector Store service wrapper for provider-agnostic vector database operations."""

from typing import Any, Optional

from core.agent_orchestration.adapter.VectorStore.vectorStoreProvider import (
    SearchResult,
    VectorDocument,
    VectorStoreProvider,
)
from core.agent_orchestration.adapter.schema.vector_store_adapter_schema import VectorStoreAdapterSchema


class VectorStoreService:
    """Provider-agnostic entry point for vector database operations."""

    def __init__(self, config: VectorStoreAdapterSchema, provider: VectorStoreProvider):
        self.config = config
        self.provider = provider

    async def upsert(
        self,
        documents: list[VectorDocument],
        collection: Optional[str] = None,
    ) -> int:
        """Insert or update documents in the configured collection."""
        return await self.provider.upsert(
            collection=collection or self.config.collection,
            documents=documents,
        )

    async def search(
        self,
        query_embedding: list[float],
        top_k: int = 10,
        filter_metadata: Optional[dict[str, Any]] = None,
        collection: Optional[str] = None,
    ) -> list[SearchResult]:
        """Search for similar documents in the configured collection."""
        return await self.provider.search(
            collection=collection or self.config.collection,
            query_embedding=query_embedding,
            top_k=top_k,
            filter_metadata=filter_metadata,
        )

    async def delete(
        self,
        ids: Optional[list[str]] = None,
        filter_metadata: Optional[dict[str, Any]] = None,
        collection: Optional[str] = None,
    ) -> int:
        """Delete documents from the configured collection."""
        return await self.provider.delete(
            collection=collection or self.config.collection,
            ids=ids,
            filter_metadata=filter_metadata,
        )

    async def create_collection(
        self,
        collection: Optional[str] = None,
        dimension: Optional[int] = None,
    ) -> bool:
        """Create a new collection in the vector store."""
        return await self.provider.create_collection(
            collection=collection or self.config.collection,
            dimension=dimension or self.config.dimension,
        )

    async def list_collections(self) -> list[str]:
        """List all collections in the vector store."""
        return await self.provider.list_collections()

    async def close(self):
        """Close any resources used by the provider."""
        await self.provider.close()
