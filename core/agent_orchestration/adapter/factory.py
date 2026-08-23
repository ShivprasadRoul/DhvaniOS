"""Adapter factory and registry for dynamic provider resolution.

This module provides a centralized registry for managing provider adapters,
enabling dynamic registration and instantiation of providers based on configuration.
"""

from typing import Any, Dict, Optional, Type, Union

from core.agent_orchestration.adapter.LLM.llmProvider import LLMProvider
from core.agent_orchestration.adapter.LLM.llmService import LLMService
from core.agent_orchestration.adapter.STT.sttProvider import STTProvider
from core.agent_orchestration.adapter.STT.sttService import STTService
from core.agent_orchestration.adapter.TTS.ttsProvider import TTSProvider
from core.agent_orchestration.adapter.TTS.ttsService import TTSService
from core.agent_orchestration.adapter.Storage.storageProvider import StorageProvider
from core.agent_orchestration.adapter.Storage.storageService import StorageService
from core.agent_orchestration.adapter.VectorStore.vectorStoreProvider import VectorStoreProvider
from core.agent_orchestration.adapter.VectorStore.vectorStoreService import VectorStoreService


class AdapterRegistry:
    """Central registry for provider adapters.

    This class maintains a mapping of provider names to their implementations,
    allowing dynamic registration and instantiation of providers.
    """

    _llm_providers: Dict[str, Type[LLMProvider]] = {}
    _stt_providers: Dict[str, Type[STTProvider]] = {}
    _tts_providers: Dict[str, Type[TTSProvider]] = {}
    _storage_providers: Dict[str, Type[StorageProvider]] = {}
    _vector_store_providers: Dict[str, Type[VectorStoreProvider]] = {}

    @classmethod
    def register_llm(cls, name: str, provider_cls: Type[LLMProvider]) -> None:
        """Register an LLM provider implementation."""
        cls._llm_providers[name.lower()] = provider_cls

    @classmethod
    def register_stt(cls, name: str, provider_cls: Type[STTProvider]) -> None:
        """Register an STT provider implementation."""
        cls._stt_providers[name.lower()] = provider_cls

    @classmethod
    def register_tts(cls, name: str, provider_cls: Type[TTSProvider]) -> None:
        """Register a TTS provider implementation."""
        cls._tts_providers[name.lower()] = provider_cls

    @classmethod
    def register_storage(cls, name: str, provider_cls: Type[StorageProvider]) -> None:
        """Register a Storage provider implementation."""
        cls._storage_providers[name.lower()] = provider_cls

    @classmethod
    def register_vector_store(cls, name: str, provider_cls: Type[VectorStoreProvider]) -> None:
        """Register a Vector Store provider implementation."""
        cls._vector_store_providers[name.lower()] = provider_cls

    @classmethod
    def get_llm_provider(cls, name: str) -> Optional[Type[LLMProvider]]:
        """Retrieve a registered LLM provider by name."""
        return cls._llm_providers.get(name.lower())

    @classmethod
    def get_stt_provider(cls, name: str) -> Optional[Type[STTProvider]]:
        """Retrieve a registered STT provider by name."""
        return cls._stt_providers.get(name.lower())

    @classmethod
    def get_tts_provider(cls, name: str) -> Optional[Type[TTSProvider]]:
        """Retrieve a registered TTS provider by name."""
        return cls._tts_providers.get(name.lower())

    @classmethod
    def get_storage_provider(cls, name: str) -> Optional[Type[StorageProvider]]:
        """Retrieve a registered Storage provider by name."""
        return cls._storage_providers.get(name.lower())

    @classmethod
    def get_vector_store_provider(cls, name: str) -> Optional[Type[VectorStoreProvider]]:
        """Retrieve a registered Vector Store provider by name."""
        return cls._vector_store_providers.get(name.lower())

    @classmethod
    def list_llm_providers(cls) -> list[str]:
        """List all registered LLM provider names."""
        return list(cls._llm_providers.keys())

    @classmethod
    def list_stt_providers(cls) -> list[str]:
        """List all registered STT provider names."""
        return list(cls._stt_providers.keys())

    @classmethod
    def list_tts_providers(cls) -> list[str]:
        """List all registered TTS provider names."""
        return list(cls._tts_providers.keys())

    @classmethod
    def list_storage_providers(cls) -> list[str]:
        """List all registered Storage provider names."""
        return list(cls._storage_providers.keys())

    @classmethod
    def list_vector_store_providers(cls) -> list[str]:
        """List all registered Vector Store provider names."""
        return list(cls._vector_store_providers.keys())


class AdapterFactory:
    """Factory for creating adapter service instances.

    This factory uses the AdapterRegistry to resolve provider implementations
    and create properly configured service instances.
    """

    @staticmethod
    def create_llm_service(provider: LLMProvider) -> LLMService:
        """Create an LLM service from a provider instance."""
        return LLMService(provider=provider)

    @staticmethod
    def create_stt_service(config: Any, provider: STTProvider) -> STTService:
        """Create an STT service from configuration and provider."""
        return STTService(config=config, provider=provider)

    @staticmethod
    def create_tts_service(config: Any, provider: TTSProvider) -> TTSService:
        """Create a TTS service from configuration and provider."""
        return TTSService(config=config, provider=provider)

    @staticmethod
    def create_storage_service(config: Any, provider: StorageProvider) -> StorageService:
        """Create a Storage service from configuration and provider."""
        return StorageService(config=config, provider=provider)

    @staticmethod
    def create_vector_store_service(config: Any, provider: VectorStoreProvider) -> VectorStoreService:
        """Create a Vector Store service from configuration and provider."""
        return VectorStoreService(config=config, provider=provider)
