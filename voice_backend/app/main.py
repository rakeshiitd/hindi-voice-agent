import contextlib
import json
import logging
import os
from typing import Optional

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent.deepgram_ws import DeepgramWSClient
from .agent.edge_tts_client import EdgeTTSClient
from .agent.llm_client import BasetenChat
from .agent.protocol import (
    AsrFinalEvent,
    AudioStartEvent,
    DoneEvent,
    LlmTokenEvent,
    SegmentDoneEvent,
    StatusEvent,
    TurnDoneEvent,
)
from .agent.session import AgentSession
from .agent_store import create_agent, delete_agent, get_agent, list_agents
from .config import settings

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("hindi_agent.app")

app = FastAPI(title="Hindi Voice Agent")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

static_files_path = os.path.join(os.path.dirname(__file__), "static")


# ── Agent CRUD endpoints ─────────────────────────────────────────────


class AgentCreateRequest(BaseModel):
    name: str
    system_prompt: str
    voice: str


@app.get("/api/agents")
async def api_list_agents():
    return await list_agents()


@app.get("/api/agents/{agent_id}")
async def api_get_agent(agent_id: str):
    agent = await get_agent(agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
    return agent


@app.post("/api/agents", status_code=201)
async def api_create_agent(req: AgentCreateRequest):
    return await create_agent(req.name, req.system_prompt, req.voice)


@app.delete("/api/agents/{agent_id}")
async def api_delete_agent(agent_id: str):
    if not await delete_agent(agent_id):
        raise HTTPException(status_code=404, detail="Agent not found")
    return {"ok": True}


@app.get("/api/voices")
async def api_list_voices():
    return [
        {"id": "hi-IN-SwaraNeural", "shorthand": "swara", "label": "Swara (Female)"},
        {"id": "hi-IN-MadhurNeural", "shorthand": "madhur", "label": "Madhur (Male)"},
    ]


@app.get("/health")
async def health():
    return {"ok": True}


# ── WebSocket voice endpoint ─────────────────────────────────────────


@app.websocket("/ws/agent")
async def ws_agent(ws: WebSocket):
    await ws.accept()
    await ws.send_text(StatusEvent(message="connected").model_dump_json())

    agent: Optional[AgentSession] = None
    session_started = False

    async def on_asr_final(text: str):
        await ws.send_text(AsrFinalEvent(text=text).model_dump_json())

    async def on_llm_token(tok: str):
        await ws.send_text(LlmTokenEvent(text=tok).model_dump_json())

    async def on_tts_chunk(b: bytes):
        await ws.send_bytes(b)

    async def on_segment_done():
        await ws.send_text(SegmentDoneEvent().model_dump_json())

    async def on_audio_start():
        await ws.send_text(AudioStartEvent().model_dump_json())

    async def on_turn_done():
        await ws.send_text(TurnDoneEvent().model_dump_json())

    async def on_vad(evt: dict):
        await ws.send_text(json.dumps(evt))

    try:
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.receive":
                if "bytes" in msg and msg["bytes"] is not None:
                    if session_started and agent:
                        await agent.feed_pcm(msg["bytes"])
                elif "text" in msg and msg["text"]:
                    try:
                        payload = json.loads(msg["text"])
                        if payload.get("type") == "start":
                            if session_started:
                                continue

                            # Load agent config if agent_id provided
                            agent_id = payload.get("agent_id")
                            agent_config = None
                            if agent_id:
                                agent_config = await get_agent(agent_id)

                            system_prompt = agent_config["system_prompt"] if agent_config else None
                            tts_voice = agent_config["voice"] if agent_config else settings.tts_voice

                            # Construct components with agent-specific config
                            asr = DeepgramWSClient(
                                api_key=settings.deepgram_api_key,
                                sample_rate=settings.deepgram_sample_rate,
                                channels=settings.deepgram_channels,
                                language=settings.deepgram_language,
                                model=settings.deepgram_model,
                            )
                            llm = BasetenChat(
                                api_key=settings.llm_api_key,
                                base_url=settings.llm_base_url,
                                model=settings.llm_model,
                                system_prompt=system_prompt,
                            )
                            tts = EdgeTTSClient(
                                voice=tts_voice,
                                sample_rate_hz=settings.tts_sample_rate,
                            )
                            agent = AgentSession(asr, llm, tts)

                            await ws.send_text(StatusEvent(message="initializing").model_dump_json())
                            await agent.start(
                                on_asr_final=on_asr_final,
                                on_token=on_llm_token,
                                on_audio_chunk=on_tts_chunk,
                                on_segment_done=on_segment_done,
                                on_audio_start=on_audio_start,
                                on_turn_done=on_turn_done,
                                on_vad=on_vad,
                            )
                            session_started = True
                            await ws.send_text(StatusEvent(message="ready").model_dump_json())

                        elif payload.get("type") == "stop":
                            if session_started and agent:
                                await agent.stop()
                            await ws.send_text(DoneEvent().model_dump_json())
                            break
                    except Exception as e:
                        log.exception("Error processing client message")
                        await ws.send_text(StatusEvent(message=f"error: {e}").model_dump_json())
                        if payload.get("type") == "start" and not session_started:
                            break
            elif msg["type"] == "websocket.disconnect":
                break
    except WebSocketDisconnect:
        pass
    finally:
        if agent:
            with contextlib.suppress(Exception):
                await agent.close()
        with contextlib.suppress(Exception):
            await ws.close()


app.mount("/", StaticFiles(directory=os.path.join(os.path.dirname(__file__), "static"), html=True), name="static")
