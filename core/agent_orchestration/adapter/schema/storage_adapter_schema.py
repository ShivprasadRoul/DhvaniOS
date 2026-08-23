from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator
from typing import Optional

"""
Schema for the Storage adapter. Defines the structure and validation rules for
configuring and interacting with any storage provider behind the provider interface.
"""


class StorageAdapterSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(..., description="The storage provider (e.g. 's3', 'minio', 'gcs', 'azure').")
    bucket: str = Field(..., description="Default bucket/container name.")
    region: Optional[str] = Field(None, description="Cloud region for the storage service.")

    endpoint_url: Optional[str] = Field(None, description="Custom endpoint URL for S3-compatible services.")
    access_key_id: Optional[SecretStr] = Field(None, description="Access key ID for authentication.")
    secret_access_key: Optional[SecretStr] = Field(None, description="Secret access key for authentication.")

    timeout: int = Field(30, gt=0, le=300, description="Timeout in seconds for storage operations.")

    default_acl: Optional[str] = Field(None, description="Default ACL for uploaded objects.")
    public_base_url: Optional[str] = Field(None, description="Public base URL for generating public links.")

    extra_params: dict = Field(default_factory=dict, description="Provider-specific overrides not covered by common fields.")

    @model_validator(mode="after")
    def _check_auth(self) -> "StorageAdapterSchema":
        if self.provider in ("s3", "minio") and not self.endpoint_url:
            if not self.access_key_id or not self.secret_access_key:
                raise ValueError("access_key_id and secret_access_key are required for S3/MinIO providers.")
        return self
