"""Speech Chunker for DhvaniOS Agent Pipeline.

Splits LLM response text into optimal chunks for TTS streaming.
Handles sentence boundaries, punctuation, and natural speech pauses.
"""

import re
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class SpeechChunk:
    """A chunk of text ready for TTS synthesis."""

    text: str
    index: int = 0
    is_final: bool = False
    pause_after_ms: int = 0
    sentence_end: bool = False


class SpeechChunker:
    """Splits text into chunks optimized for TTS streaming.

    The chunker ensures natural speech flow by:
    - Splitting at sentence boundaries
    - Respecting punctuation pauses
    - Handling markdown/formatting cleanup
    - Managing incomplete sentences during streaming
    """

    def __init__(
        self,
        max_chunk_length: int = 200,
        min_chunk_length: int = 20,
        sentence_pause_ms: int = 300,
        comma_pause_ms: int = 150,
    ):
        self.max_chunk_length = max_chunk_length
        self.min_chunk_length = min_chunk_length
        self.sentence_pause_ms = sentence_pause_ms
        self.comma_pause_ms = comma_pause_ms

        self._buffer: str = ""
        self._chunk_index: int = 0
        self._sentence_end_pattern = re.compile(r'[.!?。！？]\s*')
        self._clause_end_pattern = re.compile(r'[,;:，；：]\s*')
        self._word_boundary_pattern = re.compile(r'\s+')

    def reset(self) -> None:
        """Reset the chunker state."""
        self._buffer = ""
        self._chunk_index = 0

    def feed(self, text: str) -> list[SpeechChunk]:
        """Feed text and return complete chunks.

        Args:
            text: New text to process (delta from LLM stream).

        Returns:
            List of SpeechChunks ready for TTS.
        """
        self._buffer += text
        chunks: list[SpeechChunk] = []

        while True:
            chunk = self._extract_chunk()
            if chunk is None:
                break
            chunks.append(chunk)

        return chunks

    def flush(self) -> Optional[SpeechChunk]:
        """Flush any remaining text in the buffer.

        Called when the LLM stream ends to emit the final chunk.

        Returns:
            Final SpeechChunk or None if buffer is empty.
        """
        if not self._buffer.strip():
            return None

        text = self._clean_text(self._buffer)
        self._buffer = ""

        if not text:
            return None

        chunk = SpeechChunk(
            text=text,
            index=self._chunk_index,
            is_final=True,
            pause_after_ms=0,
            sentence_end=True,
        )
        self._chunk_index += 1
        return chunk

    def _extract_chunk(self) -> Optional[SpeechChunk]:
        """Extract a complete chunk from the buffer."""
        if len(self._buffer) < self.min_chunk_length:
            return None

        # Try to find sentence boundary
        sentence_match = self._sentence_end_pattern.search(self._buffer)
        if sentence_match:
            end_pos = sentence_match.end()
            if end_pos >= self.min_chunk_length:
                text = self._clean_text(self._buffer[:end_pos])
                self._buffer = self._buffer[end_pos:]

                chunk = SpeechChunk(
                    text=text,
                    index=self._chunk_index,
                    is_final=False,
                    pause_after_ms=self.sentence_pause_ms,
                    sentence_end=True,
                )
                self._chunk_index += 1
                return chunk

        # Try to find clause boundary (comma, semicolon)
        if len(self._buffer) >= self.max_chunk_length:
            clause_match = self._clause_end_pattern.search(self._buffer)
            if clause_match and clause_match.end() >= self.min_chunk_length:
                end_pos = clause_match.end()
                text = self._clean_text(self._buffer[:end_pos])
                self._buffer = self._buffer[end_pos:]

                chunk = SpeechChunk(
                    text=text,
                    index=self._chunk_index,
                    is_final=False,
                    pause_after_ms=self.comma_pause_ms,
                    sentence_end=False,
                )
                self._chunk_index += 1
                return chunk

        # Force split at max length
        if len(self._buffer) >= self.max_chunk_length:
            split_pos = self._find_word_boundary(self._buffer, self.max_chunk_length)
            text = self._clean_text(self._buffer[:split_pos])
            self._buffer = self._buffer[split_pos:]

            chunk = SpeechChunk(
                text=text,
                index=self._chunk_index,
                is_final=False,
                pause_after_ms=50,
                sentence_end=False,
            )
            self._chunk_index += 1
            return chunk

        return None

    def _find_word_boundary(self, text: str, max_pos: int) -> int:
        """Find the nearest word boundary before max_pos."""
        # Look for space before max_pos
        last_space = text.rfind(' ', 0, max_pos)
        if last_space > self.min_chunk_length:
            return last_space + 1

        # Look for any punctuation
        for i in range(min(max_pos, len(text)) - 1, self.min_chunk_length, -1):
            if text[i] in '.,;:!?。，；：！？':
                return i + 1

        return max_pos

    def _clean_text(self, text: str) -> str:
        """Clean text for TTS synthesis.

        Removes markdown, extra whitespace, and other formatting
        that doesn't translate well to speech.
        """
        # Remove markdown formatting
        text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)  # Bold
        text = re.sub(r'\*([^*]+)\*', r'\1', text)      # Italic
        text = re.sub(r'__([^_]+)__', r'\1', text)       # Bold
        text = re.sub(r'_([^_]+)_', r'\1', text)         # Italic
        text = re.sub(r'~~([^~]+)~~', r'\1', text)       # Strikethrough
        text = re.sub(r'`([^`]+)`', r'\1', text)         # Code
        text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)  # Links

        # Remove headers
        text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)

        # Remove list markers
        text = re.sub(r'^[\s]*[-*+]\s+', '', text, flags=re.MULTILINE)
        text = re.sub(r'^[\s]*\d+\.\s+', '', text, flags=re.MULTILINE)

        # Clean up whitespace
        text = re.sub(r'\n+', ' ', text)
        text = re.sub(r'\s+', ' ', text)
        text = text.strip()

        return text

    @property
    def buffer_length(self) -> int:
        """Current buffer length."""
        return len(self._buffer)

    @property
    def chunk_count(self) -> int:
        """Number of chunks emitted."""
        return self._chunk_index
