from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

"""
Schema for the LLM adapter. Defines the structure and validation rules for
configuring and interacting with any LLM provider behind the provider interface.
"""


class LLMAdapterSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_name: str = Field(..., description="The name of the LLM model to be used.")
    model_provider: str = Field(..., description="The provider of the LLM model (e.g. 'openai', 'anthropic', 'huggingface').")
    api_key: Optional[SecretStr] = Field(None, description="API key for accessing the LLM model, if required.")
    base_url: Optional[str] = Field(None, description="Base URL for the LLM API, e.g. for self-hosted/local providers.")
    timeout: int = Field(30, gt=0, le=300, description="Timeout in seconds for API requests to the LLM model.")

    temperature: float = Field(0.7, ge=0.0, le=2.0, description="Sampling temperature controlling randomness in responses.")
    top_p: float = Field(1.0, gt=0.0, le=1.0, description="Nucleus sampling threshold controlling diversity in responses.")
    max_tokens: int = Field(500, gt=0, description="Maximum number of tokens to generate in a response.")
    n: int = Field(1, gt=0, description="Number of response candidates to generate.")

    frequency_penalty: float = Field(0.0, ge=-2.0, le=2.0, description="Penalizes tokens based on their existing frequency in the response so far.")
    presence_penalty: float = Field(0.0, ge=-2.0, le=2.0, description="Penalizes tokens that have already appeared, encouraging new topics.")
    stop: Optional[List[str]] = Field(None, description="Sequences at which the model should stop generating further tokens.")

    stream: bool = Field(True, description="Whether to stream tokens incrementally rather than waiting for the full completion. Defaults to True since the STT→LLM→TTS loop needs low time-to-first-token.")
    supports_tool_calling: bool = Field(False, description="Whether this model/provider combination supports function/tool calling, so orchestration can gate tool use accordingly.")
    system_prompt: Optional[str] = Field(None, description="Default system/instruction prompt for the model, if the provider supports it as a distinct field.")

    extra_params: dict = Field(default_factory=dict, description="Provider-specific overrides not covered by common fields.")

    @model_validator(mode="after")
    def _check_auth_or_endpoint(self) -> "LLMAdapterSchema":
        if not self.api_key and not self.base_url:
            raise ValueError("Either api_key or base_url must be provided.")
        return self

    @model_validator(mode="after")
    def _check_n_with_stream(self) -> "LLMAdapterSchema":
        if self.stream and self.n > 1:
            raise ValueError("n > 1 is not supported with stream=True (most providers only stream a single candidate).")
        return self