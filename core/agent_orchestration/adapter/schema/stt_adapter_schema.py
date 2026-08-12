from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, SecretStr, model_validator

"""
Schema for the STT adapter. Defines the structure and validation rules for
configuring and interacting with any STT provider behind the provider interface.
"""

STTAudioEncoding = Literal["pcm16", "mulaw", "opus", "flac", "mp3", "wav"]


class STTAdapterSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_name: str = Field(..., description="The name of the STT model to be used.")
    model_provider: str = Field(..., description="The provider of the STT model (e.g. 'deepgram', 'assemblyai', 'whisper', 'azure').")
    api_key: Optional[SecretStr] = Field(None, description="API key for the STT provider, if required.")
    base_url: Optional[str] = Field(None, description="Base URL for the STT API, e.g. for self-hosted providers.")
    timeout: int = Field(30, gt=0, le=300, description="Timeout in seconds for API requests to the STT model.")

    language: str = Field("en-US", description="Expected input language/locale, BCP-47 code (e.g. 'en-US', 'hi-IN'). Use 'auto' if the provider supports language detection.")

    sample_rate: Optional[int] = Field(None, gt=0, description="Input audio sample rate in Hz (e.g. 8000, 16000, 24000, 44100).")
    encoding: STTAudioEncoding = Field("pcm16", description="Audio encoding of the input stream/file.")
    channels: int = Field(1, gt=0, le=2, description="Number of audio channels in the input (1=mono, 2=stereo).")

    stream: bool = Field(False, description="Whether to use streaming (real-time, chunked) transcription instead of batch transcription of a complete audio file.")
    interim_results: bool = Field(False, description="Whether to emit partial/in-progress transcripts while streaming. Ignored if stream=False.")
    endpointing_ms: Optional[int] = Field(None, gt=0, description="Silence duration in ms after which the provider finalizes an utterance. Ignored if stream=False.")

    punctuate: bool = Field(True, description="Whether to auto-insert punctuation into the transcript.")
    diarize: bool = Field(False, description="Whether to attempt speaker diarization (speaker labels) on the transcript.")

    extra_params: dict = Field(default_factory=dict, description="Provider-specific overrides not covered by common fields.")

    @model_validator(mode="after")
    def _check_auth_or_endpoint(self) -> "STTAdapterSchema":
        if not self.api_key and not self.base_url:
            raise ValueError("Either api_key or base_url must be provided.")
        return self

    @model_validator(mode="after")
    def _check_streaming_only_fields(self) -> "STTAdapterSchema":
        if not self.stream:
            if self.interim_results:
                raise ValueError("interim_results is only valid when stream=True.")
            if self.endpointing_ms is not None:
                raise ValueError("endpointing_ms is only valid when stream=True.")
        return self