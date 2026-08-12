from pydantic import BaseModel, Field, SecretStr
from typing import Optional

'''
This is a schema for the TTS adapter. It defines the structure and validation rules for the data used to configure and interact with the TTS adapter.
'''


from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

"""
Schema for the TTS adapter. Defines the structure and validation rules for
configuring and interacting with any TTS provider behind the provider interface.
"""

TTSOutputFormat = Literal["mp3", "wav", "pcm16", "opus", "flac", "mulaw"]


class TTSAdapterSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_name: str = Field(..., description="The name of the TTS model to be used.")
    model_provider: str = Field(..., description="The provider of the TTS model (e.g. 'elevenlabs', 'azure', 'cartesia', 'piper').")
    api_key: Optional[SecretStr] = Field(None, description="API key for the TTS provider, if required.")
    base_url: Optional[str] = Field(None, description="Base URL for the TTS API, e.g. for self-hosted providers.")
    timeout: int = Field(30, gt=0, le=300, description="Timeout in seconds for API requests to the TTS model.")

    voice_id: Optional[str] = Field(None, description="Voice/speaker identifier for the provider.")
    language: str = Field("en-US", description="Target language/locale for synthesis, BCP-47 code (e.g. 'en-US', 'hi-IN').")

    sample_rate: Optional[int] = Field(None, gt=0, description="Output audio sample rate in Hz (e.g. 8000, 16000, 24000, 44100).")
    output_format: TTSOutputFormat = Field("pcm16", description="Audio encoding for the synthesized output.")

    stream: bool = Field(False, description="Whether to request streaming synthesis (chunked audio) instead of a single buffered response.")
    chunk_size_ms: Optional[int] = Field(None, gt=0, description="Target audio chunk duration in ms when streaming. Ignored if stream=False.")

    speaking_rate: Optional[float] = Field(None, gt=0, description="Playback speed multiplier, e.g. 1.0 = normal, 1.25 = 25% faster.")
    pitch: Optional[float] = Field(None, description="Pitch adjustment, in provider-defined units (e.g. semitones or -1.0..1.0).")

    extra_params: dict = Field(default_factory=dict, description="Provider-specific overrides not covered by common fields.")

    @model_validator(mode="after")
    def _check_auth_or_endpoint(self) -> "TTSAdapterSchema":
        if not self.api_key and not self.base_url:
            raise ValueError("Either api_key or base_url must be provided.")
        return self

    @model_validator(mode="after")
    def _check_chunk_size_only_with_stream(self) -> "TTSAdapterSchema":
        if self.chunk_size_ms is not None and not self.stream:
            raise ValueError("chunk_size_ms is only valid when stream=True.")
        return self