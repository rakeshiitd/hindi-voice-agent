# agent/edge_tts_client.py
"""
Free Hindi TTS using Microsoft Edge TTS.
Drop-in replacement for InworldTTS with the same async iterator interface.

Voices for Hindi:
  - hi-IN-SwaraNeural  (female, natural)
  - hi-IN-MadhurNeural  (male, natural)

Cost: $0.00 — completely free!
"""

import asyncio
import io
import logging
from typing import AsyncIterator, Optional

import edge_tts

logger = logging.getLogger("hindi_agent.edge_tts")

# Hindi voices
HINDI_VOICES = {
    "swara": "hi-IN-SwaraNeural",    # Female
    "madhur": "hi-IN-MadhurNeural",  # Male
}


class EdgeTTSClient:
    def __init__(
        self,
        voice: str = "hi-IN-SwaraNeural",
        sample_rate_hz: int = 48000,
    ) -> None:
        # Allow shorthand names
        self._voice = HINDI_VOICES.get(voice.lower(), voice)
        self._sr = sample_rate_hz
        self._stop_evt = asyncio.Event()

    async def close(self) -> None:
        pass

    async def stop(self) -> None:
        """Cooperatively stop the current synthesis."""
        self._stop_evt.set()

    async def synthesize(self, text: str) -> AsyncIterator[bytes]:
        """
        Synthesize text to PCM16 audio using Edge TTS.

        Edge TTS outputs MP3. We convert to PCM16 LE mono at the target
        sample rate using ffmpeg (must be installed on the system).

        Yields PCM16 byte chunks suitable for the frontend AudioWorklet.
        """
        if not text or not text.strip():
            return

        self._stop_evt.clear()

        # Collect MP3 data from Edge TTS
        mp3_chunks: list[bytes] = []
        try:
            communicate = edge_tts.Communicate(text, self._voice)
            async for chunk in communicate.stream():
                if self._stop_evt.is_set():
                    return
                if chunk["type"] == "audio":
                    mp3_chunks.append(chunk["data"])
        except Exception as e:
            logger.error("[edge-tts] synthesis error: %s", e)
            return

        if not mp3_chunks or self._stop_evt.is_set():
            return

        mp3_data = b"".join(mp3_chunks)

        # Convert MP3 → PCM16 LE mono using ffmpeg
        try:
            process = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-i", "pipe:0",
                "-f", "s16le",
                "-ar", str(self._sr),
                "-ac", "1",
                "-loglevel", "error",
                "pipe:1",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            pcm_data, stderr = await process.communicate(input=mp3_data)

            if process.returncode != 0:
                logger.error("[edge-tts] ffmpeg error: %s", stderr.decode(errors="replace")[:200])
                return

        except FileNotFoundError:
            logger.error(
                "[edge-tts] ffmpeg not found! Install it: brew install ffmpeg (mac) "
                "or apt-get install ffmpeg (linux)"
            )
            return
        except Exception as e:
            logger.error("[edge-tts] conversion error: %s", e)
            return

        if not pcm_data:
            return

        # Yield PCM in chunks (~0.5 seconds each for smooth streaming)
        # PCM16 mono: 2 bytes per sample
        chunk_size = self._sr  # 0.5 sec = sr * 2 bytes / 2 = sr bytes... actually sr*2/2=sr
        # 1 second of PCM16 mono = sample_rate * 2 bytes
        chunk_size = self._sr * 2  # 1 second chunks
        half_sec = chunk_size // 2  # 0.5 second chunks

        for i in range(0, len(pcm_data), half_sec):
            if self._stop_evt.is_set():
                return
            yield pcm_data[i : i + half_sec]
