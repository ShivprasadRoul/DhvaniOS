"""Agent Pipeline for DhvaniOS.

The core realtime execution engine that implements the STT → LLM → TTS loop.
"""

import asyncio
import logging
import time
import uuid
from typing import Any, Callable, Optional

from core.agent_orchestration.adapter import (
    LLMService,
    STTService,
    TTSService,
)
from core.agent_orchestration.adapter.schema.llm_types import (
    AssistantMessage,
    LLMRequest,
    Message,
    SystemMessage,
    TextDeltaEvent,
    ToolCall,
    ToolChoice,
    ToolDefinition,
    ToolMessage,
    UserMessage,
    CompletedEvent as LLMCompletedEvent,
    ErrorEvent as LLMErrorEvent,
    ToolCallStartedEvent as LLMToolCallStartedEvent,
    ToolCallCompletedEvent as LLMToolCallCompletedEvent,
    ToolCallDeltaEvent as LLMToolCallDeltaEvent,
)
from core.agent_orchestration.adapter.schema.stt_types import (
    STTConfig,
    AudioConfig,
    AudioEncoding,
    EndpointingConfig,
    SpeechStartedEvent,
    TranscriptPartialEvent,
    TranscriptFinalEvent,
    SpeechEndedEvent,
)
from core.agent_orchestration.adapter.schema.tts_types import (
    TTSConfig,
    VoiceConfig,
    AudioOutputConfig,
    AudioChunkEvent,
    SynthesisStartedEvent,
    SynthesisCompletedEvent,
    ErrorEvent as TTSErrorEvent,
)
from core.agent_orchestration.pipeline.types import (
    AgentResponse,
    AudioChunk,
    AudioChunkEvent as PipelineAudioChunkEvent,
    AudioFrame,
    InterruptedEvent,
    LLMCompletedEvent as PipelineLLMCompletedEvent,
    LLMDeltaEvent,
    LLMStartedEvent,
    ListeningStartedEvent,
    PipelineConfig,
    PipelineErrorEvent,
    PipelineEvent,
    PipelineStartedEvent,
    PipelineState,
    PipelineStoppedEvent,
    ProcessingStartedEvent,
    SpeakingCompletedEvent,
    SpeakingStartedEvent,
    StateChangedEvent,
    TokenUsage,
    Transcript,
    TranscriptDelta,
    TranscriptFinalEvent as PipelineTranscriptFinalEvent,
    TranscriptPartialEvent as PipelineTranscriptPartialEvent,
    ToolCall as PipelineToolCall,
    ToolCallCompletedEvent,
    ToolCallStartedEvent,
    ToolResult,
)
from core.agent_orchestration.pipeline.speech_chunker import SpeechChunker

logger = logging.getLogger(__name__)


class AgentPipeline:
    """The core realtime execution engine for DhvaniOS.

    Implements the STT → LLM → TTS loop with interruption support.

    State Machine:
        READY → LISTENING → PROCESSING → GENERATING → SPEAKING → LISTENING
                                  ↑                        │
                                  └────────────────────────┘
                                           (tool loop)

    Usage:
        pipeline = AgentPipeline(
            stt_service=stt,
            llm_service=llm,
            tts_service=tts,
            config=PipelineConfig(...),
        )

        await pipeline.start()

        # Feed audio from WebRTC/microphone
        await pipeline.push_audio(audio_frame)

        # Listen for events
        async for event in pipeline.events():
            handle_event(event)

        await pipeline.stop()
    """

    def __init__(
        self,
        stt_service: STTService,
        llm_service: LLMService,
        tts_service: TTSService,
        config: Optional[PipelineConfig] = None,
        tools: Optional[list[ToolDefinition]] = None,
        tool_executor: Optional[Callable] = None,
    ):
        self.stt = stt_service
        self.llm = llm_service
        self.tts = tts_service
        self.config = config or PipelineConfig()
        self.tools = tools or []
        self.tool_executor = tool_executor

        self._state = PipelineState.READY
        self._session_id = str(uuid.uuid4())
        self._messages: list[Message] = []
        self._event_queue: asyncio.Queue[PipelineEvent] = asyncio.Queue()
        self._audio_queue: asyncio.Queue[AudioChunk] = asyncio.Queue()

        self._chunker = SpeechChunker()
        self._current_tool_calls: dict[str, PipelineToolCall] = {}
        self._tool_loop_count = 0

        self._interrupt_event = asyncio.Event()
        self._processing_task: Optional[asyncio.Task] = None
        self._tts_task: Optional[asyncio.Task] = None
        self._stt_task: Optional[asyncio.Task] = None

        self._last_interrupt_time: float = 0
        self._is_speaking = False

    @property
    def state(self) -> PipelineState:
        """Current pipeline state."""
        return self._state

    @property
    def session_id(self) -> str:
        """Current session ID."""
        return self._session_id

    async def start(self) -> None:
        """Start the pipeline and begin listening for audio."""
        if self._state != PipelineState.READY:
            raise RuntimeError(f"Cannot start pipeline in state {self._state}")

        logger.info(f"Starting pipeline session {self._session_id}")

        # Initialize STT
        stt_config = STTConfig(
            model=self.config.stt_model,
            language=self.config.stt_language,
            interim_results=self.config.stt_interim_results,
            endpointing=EndpointingConfig(
                silence_duration_ms=self.config.stt_endpointing_ms,
            ),
            audio_config=AudioConfig(
                encoding=AudioEncoding.PCM16,
                sample_rate=self.config.input_sample_rate,
            ),
        )
        await self.stt.connect(stt_config)

        # Add system prompt if provided
        if self.config.llm_system_prompt:
            self._messages.append(SystemMessage(content=self.config.llm_system_prompt))

        self._change_state(PipelineState.LISTENING)
        await self._emit(PipelineStartedEvent(session_id=self._session_id))
        await self._emit(ListeningStartedEvent())

        # Start STT event listener
        self._stt_task = asyncio.create_task(self._listen_stt())

    async def push_audio(self, chunk: AudioFrame) -> None:
        """Push an audio frame to the pipeline for processing.

        Args:
            chunk: AudioFrame with audio data.
        """
        if self._state == PipelineState.READY:
            raise RuntimeError("Pipeline not started. Call start() first.")

        if self._state in (PipelineState.STOPPED, PipelineState.ERROR):
            return

        await self.stt.send_audio(chunk.data)

    async def interrupt(self) -> None:
        """Interrupt the current execution (barge-in).

        Cancels LLM generation and TTS synthesis,
        clears queued audio, and returns to LISTENING state.
        """
        now = time.time() * 1000
        if now - self._last_interrupt_time < self.config.interrupt_cooldown_ms:
            return

        self._last_interrupt_time = now
        self._interrupt_event.set()

        logger.info(f"Pipeline {self._session_id} interrupted")

        # Cancel LLM if processing/generating
        if self._state in (PipelineState.PROCESSING, PipelineState.GENERATING):
            if self._processing_task and not self._processing_task.done():
                self._processing_task.cancel()

        # Cancel TTS if speaking
        if self._state == PipelineState.SPEAKING:
            self._is_speaking = False
            if self._tts_task and not self._tts_task.done():
                self._tts_task.cancel()

        # Clear audio queue
        while not self._audio_queue.empty():
            try:
                self._audio_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

        await self._emit(InterruptedEvent(timestamp_ms=int(now)))
        self._change_state(PipelineState.LISTENING)
        await self._emit(ListeningStartedEvent())

        self._interrupt_event.clear()

    async def stop(self) -> None:
        """Stop the pipeline and clean up resources."""
        logger.info(f"Stopping pipeline {self._session_id}")

        self._change_state(PipelineState.STOPPED)

        # Cancel tasks
        if self._stt_task and not self._stt_task.done():
            self._stt_task.cancel()
        if self._processing_task and not self._processing_task.done():
            self._processing_task.cancel()
        if self._tts_task and not self._tts_task.done():
            self._tts_task.cancel()

        # Close adapters
        await self.stt.close()
        await self.llm.close()
        await self.tts.close()

        await self._emit(PipelineStoppedEvent(reason="user_stop"))

    async def events(self):
        """Yield pipeline events."""
        while True:
            event = await self._event_queue.get()
            yield event
            if isinstance(event, PipelineStoppedEvent):
                break

    async def audio_chunks(self):
        """Yield audio chunks for playback."""
        while True:
            chunk = await self._audio_queue.get()
            yield chunk
            if chunk.is_final:
                break

    async def say(self, text: str) -> None:
        """Speak arbitrary text through TTS without an LLM round-trip.

        Used for agent greetings and proactive announcements.
        """
        await self._generate_speech(text)

    # -----------------------------------------------------------------------
    # Internal: STT Listener
    # -----------------------------------------------------------------------

    async def _listen_stt(self) -> None:
        """Listen to STT events and trigger processing."""
        try:
            async for event in self.stt.events():
                if self._interrupt_event.is_set():
                    continue

                if isinstance(event, SpeechStartedEvent):
                    # User started speaking - interrupt if we're speaking
                    if self._is_speaking:
                        await self.interrupt()
                    continue

                if isinstance(event, TranscriptPartialEvent):
                    await self._emit(PipelineTranscriptPartialEvent(
                        transcript=event.transcript,
                        timestamp_ms=event.timestamp_ms,
                    ))
                    continue

                if isinstance(event, TranscriptFinalEvent):
                    if event.transcript.strip():
                        await self._emit(PipelineTranscriptFinalEvent(
                            transcript=event.transcript,
                            confidence=(
                                event.alternatives[0].confidence
                                if event.alternatives else 1.0
                            ),
                            timestamp_ms=event.timestamp_ms,
                        ))
                        # Trigger agent processing
                        self._processing_task = asyncio.create_task(
                            self._process_transcript(event.transcript)
                        )
                    continue

                if isinstance(event, SpeechEndedEvent):
                    continue

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"STT listener error: {e}")
            await self._emit(PipelineErrorEvent(
                error=str(e),
                stage="stt",
            ))

    # -----------------------------------------------------------------------
    # Internal: Agent Processing
    # -----------------------------------------------------------------------

    async def _process_transcript(self, transcript: str) -> None:
        """Process a final transcript through the LLM and tool loop."""
        if self._interrupt_event.is_set():
            return

        self._change_state(PipelineState.PROCESSING)
        await self._emit(ProcessingStartedEvent(transcript=transcript))

        # Add user message
        self._messages.append(UserMessage(content=transcript))

        # Trim context if needed
        self._trim_context()

        # Tool execution loop
        self._tool_loop_count = 0
        while self._tool_loop_count < self.config.max_tool_loops:
            if self._interrupt_event.is_set():
                return

            response = await self._call_llm()

            if self._interrupt_event.is_set():
                return

            if response.tool_calls:
                # Execute tools and continue loop
                await self._execute_tools(response.tool_calls)
                self._tool_loop_count += 1
            else:
                # No tool calls - generate speech
                if response.content:
                    await self._generate_speech(response.content)
                return

        logger.warning(f"Max tool loops ({self.config.max_tool_loops}) reached")

    async def _call_llm(self) -> AgentResponse:
        """Call the LLM with current messages."""
        self._change_state(PipelineState.GENERATING)

        request = LLMRequest(
            model=self.config.llm_model,
            messages=self._messages,
            temperature=self.config.llm_temperature,
            max_tokens=self.config.llm_max_tokens,
            tools=self.tools if self.tools else None,
            tool_choice=ToolChoice(type="auto") if self.tools else None,
            stream=True,
        )

        await self._emit(LLMStartedEvent(model=self.config.llm_model))

        content = ""
        tool_calls: list[PipelineToolCall] = []
        finish_reason = "stop"

        try:
            async for event in self.llm.stream(request):
                if self._interrupt_event.is_set():
                    break

                if isinstance(event, TextDeltaEvent):
                    content += event.delta
                    await self._emit(LLMDeltaEvent(delta=event.delta))

                elif isinstance(event, LLMToolCallStartedEvent):
                    tc = PipelineToolCall(
                        id=event.tool_call.id,
                        name=event.tool_call.name,
                        arguments=event.tool_call.arguments,
                        index=event.tool_call.index,
                    )
                    self._current_tool_calls[event.tool_call.id] = tc
                    await self._emit(ToolCallStartedEvent(
                        tool_name=tc.name,
                        tool_call_id=tc.id,
                    ))

                elif isinstance(event, LLMToolCallDeltaEvent):
                    if event.tool_call.id in self._current_tool_calls:
                        self._current_tool_calls[event.tool_call.id].arguments = (
                            event.tool_call.arguments
                        )

                elif isinstance(event, LLMToolCallCompletedEvent):
                    if event.tool_call.id in self._current_tool_calls:
                        tc = self._current_tool_calls.pop(event.tool_call.id)
                        tool_calls.append(tc)
                        await self._emit(ToolCallCompletedEvent(
                            tool_name=tc.name,
                            tool_call_id=tc.id,
                        ))

                elif isinstance(event, LLMCompletedEvent):
                    finish_reason = event.response.finish_reason.value if event.response else "stop"

                elif isinstance(event, LLMErrorEvent):
                    await self._emit(PipelineErrorEvent(
                        error=event.error,
                        stage="llm",
                    ))
                    return AgentResponse(content="", finish_reason="error")

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"LLM error: {e}")
            await self._emit(PipelineErrorEvent(
                error=str(e),
                stage="llm",
            ))
            return AgentResponse(content="", finish_reason="error")

        await self._emit(PipelineLLMCompletedEvent(finish_reason=finish_reason))

        # Add assistant message
        if content or tool_calls:
            assistant_msg = AssistantMessage(content=content if content else None)
            if tool_calls:
                assistant_msg.tool_calls = [
                    ToolCall(
                        id=tc.id,
                        name=tc.name,
                        arguments=tc.arguments,
                        index=tc.index,
                    )
                    for tc in tool_calls
                ]
            self._messages.append(assistant_msg)

        return AgentResponse(
            content=content,
            tool_calls=tool_calls,
            finish_reason=finish_reason,
        )

    async def _execute_tools(self, tool_calls: list[PipelineToolCall]) -> None:
        """Execute tool calls and add results to messages."""
        if not self.tool_executor:
            logger.warning("No tool executor configured, skipping tool calls")
            for tc in tool_calls:
                self._messages.append(ToolMessage(
                    content='{"error": "No tool executor configured"}',
                    tool_call_id=tc.id,
                ))
            return

        for tc in tool_calls:
            if self._interrupt_event.is_set():
                break

            try:
                result = await self.tool_executor(tc.name, tc.arguments)
                self._messages.append(ToolMessage(
                    content=str(result),
                    tool_call_id=tc.id,
                ))
            except Exception as e:
                logger.error(f"Tool execution error: {e}")
                self._messages.append(ToolMessage(
                    content=f'{{"error": "{str(e)}"}}',
                    tool_call_id=tc.id,
                ))

    # -----------------------------------------------------------------------
    # Internal: Speech Generation
    # -----------------------------------------------------------------------

    async def _generate_speech(self, text: str) -> None:
        """Generate speech from text using TTS."""
        if self._interrupt_event.is_set():
            return

        self._change_state(PipelineState.SPEAKING)
        self._is_speaking = True
        await self._emit(SpeakingStartedEvent())

        self._chunker.reset()

        tts_config = TTSConfig(
            model=self.config.tts_model,
            voice=VoiceConfig(
                voice_id=self.config.tts_voice_id,
                language=self.config.tts_language,
                speaking_rate=self.config.tts_speaking_rate,
            ),
            output_config=AudioOutputConfig(
                sample_rate=self.config.tts_sample_rate,
            ),
            stream=True,
        )

        try:
            async for event in self.tts.synthesize_stream(
                text=text,
                config=tts_config,
            ):
                if self._interrupt_event.is_set():
                    break

                if isinstance(event, AudioChunkEvent):
                    chunk = AudioChunk(
                        data=event.chunk.data,
                        chunk_index=event.chunk.chunk_index,
                        is_final=event.chunk.is_final,
                        sample_rate=self.config.tts_sample_rate,
                    )
                    await self._audio_queue.put(chunk)
                    await self._emit(PipelineAudioChunkEvent(
                        chunk=chunk,
                        timestamp_ms=int(time.time() * 1000),
                    ))

                elif isinstance(event, SynthesisCompletedEvent):
                    # Send final chunk
                    await self._audio_queue.put(AudioChunk(
                        data=b"",
                        is_final=True,
                    ))
                    break

                elif isinstance(event, TTSErrorEvent):
                    await self._emit(PipelineErrorEvent(
                        error=event.error,
                        stage="tts",
                    ))
                    break

        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"TTS error: {e}")
            await self._emit(PipelineErrorEvent(
                error=str(e),
                stage="tts",
            ))

        self._is_speaking = False
        await self._emit(SpeakingCompletedEvent())

        # Return to listening
        if not self._interrupt_event.is_set():
            self._change_state(PipelineState.LISTENING)
            await self._emit(ListeningStartedEvent())

    # -----------------------------------------------------------------------
    # Internal: Helpers
    # -----------------------------------------------------------------------

    def _change_state(self, new_state: PipelineState) -> None:
        """Change pipeline state and emit event."""
        old_state = self._state
        self._state = new_state
        if old_state != new_state:
            asyncio.create_task(self._emit(StateChangedEvent(
                old_state=old_state.value,
                new_state=new_state.value,
            )))

    async def _emit(self, event: PipelineEvent) -> None:
        """Emit a pipeline event."""
        await self._event_queue.put(event)

    def _trim_context(self) -> None:
        """Trim context to max turns."""
        if self.config.max_context_turns <= 0:
            return

        # Keep system message + last N turns
        system_msgs = [m for m in self._messages if isinstance(m, SystemMessage)]
        non_system = [m for m in self._messages if not isinstance(m, SystemMessage)]

        max_messages = self.config.max_context_turns * 2  # user + assistant pairs
        if len(non_system) > max_messages:
            non_system = non_system[-max_messages:]

        self._messages = system_msgs + non_system
