# agent/deepgram_ws.py
"""
Streaming WebSocket client for Deepgram ASR with Hindi support.
Drop-in replacement for FennecWSClient with the same callback interface.
"""

import asyncio
import json
import logging
from typing import Awaitable, Callable, Optional
from urllib.parse import urlencode

from websockets.asyncio.client import connect as ws_connect
from websockets.exceptions import ConnectionClosed

logger = logging.getLogger("hindi_agent.deepgram")

# Deepgram streaming endpoint
DEEPGRAM_WS_URL = "wss://api.deepgram.com/v1/listen"


class DeepgramWSClient:
    """
    Minimal WebSocket client for Deepgram streaming ASR.

    Auth: API key sent as Authorization header on WebSocket connect.
    Protocol:
      1) Connect to wss://api.deepgram.com/v1/listen?params with auth header
      2) Send raw PCM16 LE audio
      3) Receive JSON results (transcripts, SpeechStarted, UtteranceEnd)
      4) Close with {"type": "CloseStream"}

    Public API: start(), send_pcm(), stop(), close()
    """

    def __init__(
        self,
        api_key: str,
        sample_rate: int = 16000,
        channels: int = 1,
        language: str = "hi",
        model: str = "nova-2",
        *,
        endpointing_ms: int = 300,
        utterance_end_ms: int = 1200,
        ping_interval: float = 5.0,
    ) -> None:
        self._api_key = api_key
        self._sr = sample_rate
        self._ch = channels
        self._language = language
        self._model = model
        self._endpointing_ms = endpointing_ms
        self._utterance_end_ms = utterance_end_ms
        self._ping_interval = ping_interval

        self._ws = None
        self._recv_task: Optional[asyncio.Task] = None
        self._on_final: Optional[Callable[[str], Awaitable[None]]] = None
        self._on_vad: Optional[Callable[[dict], Awaitable[None]]] = None
        self._ready = asyncio.Event()
        self._closed = False

    def _build_url(self) -> str:
        params = {
            "language": self._language,
            "model": self._model,
            "encoding": "linear16",
            "sample_rate": self._sr,
            "channels": self._ch,
            "smart_format": "true",
            "interim_results": "true",
            "utterance_end_ms": self._utterance_end_ms,
            "endpointing": self._endpointing_ms,
            "vad_events": "true",
        }
        return f"{DEEPGRAM_WS_URL}?{urlencode(params)}"

    async def start(
        self,
        on_final: Callable[[str], Awaitable[None]],
        on_partial: Optional[Callable[[str], Awaitable[None]]] = None,
        on_vad: Optional[Callable[[dict], Awaitable[None]]] = None,
    ):
        if self._ws is not None:
            return

        self._on_final = on_final
        self._on_vad = on_vad

        ws_url = self._build_url()
        logger.info("[deepgram] connecting to %s", ws_url.split("?")[0])

        self._ws = await ws_connect(
            ws_url,
            additional_headers={"Authorization": f"Token {self._api_key}"},
            compression=None,
            max_size=None,
            ping_interval=self._ping_interval,
            open_timeout=15,
        )

        self._recv_task = asyncio.create_task(self._recv_loop(), name="deepgram_recv")

        # Deepgram is ready to receive audio immediately after connection
        self._ready.set()
        logger.info("[deepgram] connected and ready (lang=%s, model=%s)", self._language, self._model)

    async def send_pcm(self, pcm_le16: bytes) -> None:
        await self._ready.wait()
        if not self._ws or self._closed:
            return
        try:
            await self._ws.send(pcm_le16)
        except Exception as e:
            logger.warning("[deepgram] send error: %s", e)

    async def _recv_loop(self):
        assert self._ws is not None
        try:
            async for msg in self._ws:
                if isinstance(msg, (bytes, bytearray)):
                    continue

                try:
                    data = json.loads(msg)
                except Exception:
                    continue

                msg_type = data.get("type", "")

                # Speech started event → send VAD for UI only (no barge-in)
                if msg_type == "SpeechStarted":
                    logger.debug("[deepgram] SpeechStarted")
                    if self._on_vad:
                        try:
                            await self._on_vad({"type": "vad", "state": "speech"})
                        except Exception:
                            logger.exception("[deepgram] on_vad raised")
                    continue

                # Utterance end event → map to utterance end
                if msg_type == "UtteranceEnd":
                    logger.debug("[deepgram] UtteranceEnd")
                    if self._on_vad:
                        try:
                            await self._on_vad({"type": "utterance", "phase": "end"})
                            await self._on_vad({"type": "vad", "state": "silence"})
                        except Exception:
                            logger.exception("[deepgram] on_vad raised")
                    continue

                # Transcript results
                if msg_type == "Results":
                    is_final = data.get("is_final", False)
                    channel = data.get("channel", {})
                    alternatives = channel.get("alternatives", [])
                    if alternatives:
                        text = (alternatives[0].get("transcript") or "").strip()
                        if text and is_final:
                            logger.info("[deepgram] final: %s", text[:80])
                            if self._on_final:
                                try:
                                    await self._on_final(text)
                                except Exception:
                                    logger.exception("[deepgram] on_final raised")
                    continue

                # Metadata (connection info) - just log
                if msg_type == "Metadata":
                    logger.debug("[deepgram] metadata received")
                    continue

                # Error handling
                if data.get("error"):
                    logger.error("[deepgram] error: %s", data["error"])

        except ConnectionClosed as e:
            logger.info("[deepgram] connection closed (code=%s)", getattr(e, "code", "?"))
        except Exception as e:
            logger.warning("[deepgram] recv error: %s", e)

    async def stop(self):
        if self._closed:
            return
        self._closed = True
        try:
            if self._ws:
                try:
                    await self._ws.send(json.dumps({"type": "CloseStream"}))
                except Exception:
                    pass
                await self._ws.close()
        except Exception:
            pass

        if self._recv_task:
            try:
                await asyncio.wait_for(self._recv_task, timeout=1.5)
            except Exception:
                self._recv_task.cancel()

        self._ws = None
        self._recv_task = None
        self._on_final = None
        self._on_vad = None
        self._ready = asyncio.Event()
        logger.info("[deepgram] stopped")

    async def close(self):
        await self.stop()
