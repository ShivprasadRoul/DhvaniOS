"""Vector Store provider adapter for vector database operations.

This module provides an abstraction layer for vector database services,
supporting providers like Qdrant, Pinecone, Weaviate, and pgvector.
"""

from dataclasses import dataclass, field
from typing import Any, Optional, Protocol, runtime_checkable


@dataclass
class VectorDocument:
    """A document with its embedding vector and metadata."""

    id: str
    text: str
    embedding: list[float]
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class SearchResult:
    """A search result with similarity score."""

    document: VectorDocument
    score: float


@runtime_checkable
class VectorStoreProvider(Protocol):
    """Protocol defining the interface for vector store providers."""

    async def upsert(
        self,
        collection: str,
        documents: list[VectorDocument],
    ) -> int:
        """Insert or update documents in the vector store.

        Args:
            collection: The collection/index name.
            documents: List of VectorDocument objects to upsert.

        Returns:
            The number of documents successfully upserted.
        """
        ...

    async def search(
        self,
        collection: str,
        query_embedding: list[float],
        top_k: int = 10,
        filter_metadata: Optional[dict[str, Any]] = None,
    ) -> list[SearchResult]:
        """Search for similar documents using vector similarity.

        Args:
            collection: The collection/index name.
            query_embedding: The query vector to search against.
            top_k: Number of results to return.
            filter_metadata: Optional metadata filters.

        Returns:
            A list of SearchResult objects sorted by similarity score.
        """
        ...

    async def delete(
        self,
        collection: str,
        ids: Optional[list[str]] = None,
        filter_metadata: Optional[dict[str, Any]] = None,
    ) -> int:
        """Delete documents from the vector store.

        Args:
            collection: The collection/index name.
            ids: Optional list of document IDs to delete.
            filter_metadata: Optional metadata filters for deletion.

        Returns:
            The number of documents deleted.
        """
        ...

    async def create_collection(
        self,
        collection: str,
        dimension: int,
        **kwargs: Any,
    ) -> bool:
        """Create a new collection/index.

        Args:
            collection: The collection/index name.
            dimension: The dimension of the embedding vectors.
            **kwargs: Additional provider-specific options.

        Returns:
            True if the collection was created, False if it already exists.
        """
        ...

    async def list_collections(self) -> list[str]:
        """List all collections/indexes in the vector store.

        Returns:
            A list of collection names.
        """
        ...

    async def close(self):
        """Close any resources used by the provider."""
        ...
