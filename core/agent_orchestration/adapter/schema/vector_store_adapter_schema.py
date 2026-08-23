from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

"""
Schema for the Vector Store adapter. Defines the structure and validation rules for
configuring and interacting with any vector store provider behind the provider interface.
"""


class VectorStoreAdapterSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(..., description="The vector store provider (e.g. 'qdrant', 'pinecone', 'weaviate', 'pgvector').")
    collection: str = Field(..., description="Default collection/index name.")
    dimension: int = Field(..., gt=0, description="Dimension of the embedding vectors.")

    host: Optional[str] = Field(None, description="Host URL for the vector database service.")
    port: Optional[int] = Field(None, gt=0, le=65535, description="Port number for the vector database service.")
    api_key: Optional[SecretStr] = Field(None, description="API key for authentication.")
    url: Optional[str] = Field(None, description="Full URL for cloud-hosted vector databases.")

    timeout: int = Field(30, gt=0, le=300, description="Timeout in seconds for vector store operations.")

    distance_metric: str = Field("cosine", description="Distance metric for similarity search (e.g. 'cosine', 'euclidean', 'dot').")

    extra_params: dict = Field(default_factory=dict, description="Provider-specific overrides not covered by common fields.")

    @model_validator(mode="after")
    def _check_connection(self) -> "VectorStoreAdapterSchema":
        if not self.host and not self.url and self.provider not in ("pgvector",):
            raise ValueError("Either host or url must be provided for the vector store.")
        return self
